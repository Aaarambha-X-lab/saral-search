from typing import Any

import httpx

from csearch.index.adapter import Hit, ResultSet
from csearch.index.mapping import cpd_to_solr_doc
from csearch.index.schema_flags import FieldFlags, resolve_flags, resolve_spec
from csearch.model.document import CPD
from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan, VectorStrategy
from csearch.registry.model import AttributePolicy


class SortRerankConflictError(ValueError):
    """A plan asked for both a sort stack and a kNN rerank.

    Solr resolves this by letting the rerank win and DISCARDING the sort --
    silently, with a 200 and a plausible-looking result set. Measured in spec
    3.5: `sort=views asc` alone gave A,C,B; the same sort with a rerank gave
    B,C,A, identical to having no sort at all.

    Refusing is the only honest option until application-layer fusion lands
    (Phase 2), because the alternative is a caller believing their ranking
    applied when it did not.
    """


class NotInPlaceUpdatableError(RuntimeError):
    """A fast-lane patch named a field Solr cannot update in place.

    Solr only performs an in-place update when EVERY target field is
    docValues-only. Given anything else it reconstructs the document from the
    index, and any field that is indexed with neither stored nor docValues is
    silently dropped in the process -- here that is `title_es`, `brand_text`,
    `attr_t_*` and `exclude_from_search_b`.

    Refusing is the only safe answer, because the damage lands on fields the
    caller never mentioned and so cannot be noticed at the call site. Losing
    `exclude_from_search_b` un-hides a product a merchandiser deliberately
    excluded, with a 200 and no log line.
    """


# The uniqueKey, appended LAST to every sort. `id` is unique and stable across a
# rebuild, so it is the only field that makes ranking reproducible on every node.
# Appended alone rather than with `score desc`, because a sort stack usually ends
# with score already and duplicating it produces "score desc,score desc,id asc".
_TIE_BREAK = "id asc"


# Named in the error message. These are the fields that a document
# reconstruction destroys, which is what makes a refused patch worth refusing.
_DESTROYED_BY_RECONSTRUCTION = (
    "title_es", "brand_text", "attr_t_*", "exclude_from_search_b",
)


class SolrAdapter:
    """The only module that knows Solr syntax exists."""

    def __init__(
        self,
        base_url: str,
        timeout: float = 30.0,
        user: str | None = None,
        password: str | None = None,
    ) -> None:
        """Optional HTTP basic auth for Solr.

        Optional rather than required, because a dev machine runs Solr with no
        auth at all and forcing credentials there would mean every contributor
        configures a password to run the tests. Absent credentials therefore
        behave exactly as before.

        ⚠️ That default is safe for DEV and dangerous for a deployment: Solr with
        no auth means anything reaching :8983 can delete every collection. The
        hardening guide says so and `ops/bin/enable-solr-auth.sh` closes it.
        """
        self._base = base_url.rstrip("/")
        auth = (user, password) if user and password else None
        self._client = httpx.Client(timeout=timeout, auth=auth)
        # Recorded so /health and a test can assert credentials are in use
        # without reading them back out of the client.
        self.authenticated = auth is not None
        # Filled on the first patch(). None rather than {} so an empty schema
        # cannot be mistaken for a cached one.
        self._flags: tuple[dict, dict, dict] | None = None

    # ---------- write ----------

    def upsert(self, docs: list[CPD], collection: str,
               policies: dict[str, AttributePolicy] | None = None,
               known_types: dict[str, str] | None = None) -> None:
        """`policies` is Lane A step 11: the registry's answer per document.

        Keyed by doc_id rather than passed alongside, because a list-position
        pairing silently mis-assigns policies the moment a caller filters the
        batch. A document missing from the map projects by value type -- the
        pre-registry path -- rather than projecting nothing.
        """
        policies = policies or {}
        # `known_types` is the tenant's FIRST-SEEN attribute type ledger. Without
        # it `size = 10` and `size = "10.5"` land in attr_i_size and attr_s_size --
        # one attribute in two fields, and nothing errors.
        payload = [
            cpd_to_solr_doc(d, policies.get(d.doc_id), known_types) for d in docs
        ]
        r = self._client.post(f"{self._base}/{collection}/update", json=payload)
        r.raise_for_status()

    def patch(self, doc_id: str, fields: dict[str, Any], collection: str) -> None:
        """Fast lane. In-place atomic 'set' on docValues-only fields.

        This docstring used to promise the constraint and enforce nothing. See
        NotInPlaceUpdatableError for what a non-in-place update destroys.
        """
        concrete, dynamic, types = self._field_flags(collection)
        # An unknown field fails CLOSED: assume the worst shape rather than let
        # a typo'd name reconstruct the document.
        unknown = FieldFlags(indexed=True, stored=True, doc_values=False)

        def flags_for(name: str) -> FieldFlags:
            spec = resolve_spec(name, concrete, dynamic)
            return resolve_flags(spec, types) if spec else unknown

        refused = [name for name in fields if not flags_for(name).in_place_updatable]
        if refused:
            raise NotInPlaceUpdatableError(
                f"cannot patch {sorted(refused)} in place on {collection}: a "
                "field that is indexed, stored, or absent from the schema forces "
                "Solr to reconstruct the whole document, which silently drops "
                "every field it cannot read back "
                f"({', '.join(_DESTROYED_BY_RECONSTRUCTION)}). Write these "
                "through the catalogue lane instead."
            )

        atomic = {"id": doc_id, **{k: {"set": v} for k, v in fields.items()}}
        r = self._client.post(f"{self._base}/{collection}/update", json=[atomic])
        r.raise_for_status()

    def atomic_update(self, doc_id: str, fields: dict[str, Any],
                      collection: str) -> None:
        """Lane C. A FULL atomic update: Solr reconstructs the document.

        Distinct from patch() on purpose. patch() is the fast lane and refuses
        anything that would trigger a reconstruction; this one triggers it
        deliberately, because a relation field such as availability_s is indexed
        and cannot be written any other way.

        The guard here is different too: not "is this field in-place updatable"
        but "would this reconstruction destroy anything". Every field in the
        schema must be readable back -- stored or docValues -- or the update
        silently drops it. Before 2026-08-16 four fields failed that test, which
        is why this method did not exist.
        """
        concrete, dynamic, types = self._field_flags(collection)
        casualties = sorted(
            name for name, spec in concrete.items()
            if not resolve_flags(spec, types).survives_reconstruction
        )
        if casualties:
            raise NotInPlaceUpdatableError(
                f"refusing an atomic update on {collection}: {casualties} are "
                "indexed with neither stored nor docValues, so Solr cannot read "
                "them back and would silently drop them from every document "
                "this touches. Make them stored first."
            )

        atomic = {"id": doc_id, **{k: {"set": v} for k, v in fields.items()}}
        r = self._client.post(f"{self._base}/{collection}/update", json=[atomic])
        r.raise_for_status()

    def _field_flags(self, collection: str):
        """(concrete fields, dynamic patterns, field types), fetched once.

        Cached because the fast lane is the hot path -- a schema round trip per
        inventory tick would be its own outage. The schema only changes through
        push-solr-config.sh, which is followed by a restart.

        Dynamic patterns are fetched separately and kept separate: price_grp_f_*
        and every attr_* exist only as patterns, so a guard that consults
        concrete fields alone refuses the whole fast lane.
        """
        if self._flags is None:
            base = f"{self._base}/{collection}/schema"
            concrete = {
                f["name"]: f
                for f in self._client.get(f"{base}/fields?wt=json").json()["fields"]
            }
            dynamic = {
                f["name"]: f
                for f in self._client.get(
                    f"{base}/dynamicfields?wt=json").json()["dynamicFields"]
            }
            types = {
                ft["name"]: ft
                for ft in self._client.get(
                    f"{base}/fieldtypes?wt=json").json()["fieldTypes"]
            }
            self._flags = (concrete, dynamic, types)
        return self._flags

    def delete(self, doc_ids: list[str], collection: str) -> None:
        r = self._client.post(
            f"{self._base}/{collection}/update", json={"delete": doc_ids}
        )
        r.raise_for_status()

    def delete_by_query(self, collection: str, query: str) -> None:
        r = self._client.post(
            f"{self._base}/{collection}/update?commit=true",
            json={"delete": {"query": query}},
        )
        r.raise_for_status()

    def commit(self, collection: str) -> None:
        r = self._client.get(f"{self._base}/{collection}/update?commit=true")
        r.raise_for_status()

    # ---------- lifecycle ----------

    def build_projection(self, collection: str, configset: str) -> None:
        r = self._client.get(
            f"{self._base}/admin/collections",
            params={
                "action": "CREATE", "name": collection, "numShards": 1,
                "replicationFactor": 1, "collection.configName": configset,
            },
        )
        r.raise_for_status()

    def swap_alias(self, alias: str, target_collection: str) -> None:
        r = self._client.get(
            f"{self._base}/admin/collections",
            params={"action": "CREATEALIAS", "name": alias, "collections": target_collection},
        )
        r.raise_for_status()

    def delete_alias(self, alias: str) -> None:
        """Remove an alias. Required before dropping a collection it points at —
        Solr refuses DELETE on a collection still referenced by an alias."""
        r = self._client.get(
            f"{self._base}/admin/collections",
            params={"action": "DELETEALIAS", "name": alias},
        )
        r.raise_for_status()

    def aliases(self) -> dict[str, str]:
        """alias -> the collection it currently points at.

        Lets a caller tell an ALIAS from a collection before writing to it. The
        two are indistinguishable at the query API, which is the point of an
        alias and also the reason a destructive tool cannot tell it is about to
        empty the one clients are reading.
        """
        r = self._client.get(
            f"{self._base}/admin/collections",
            params={"action": "LISTALIASES", "wt": "json"},
        )
        r.raise_for_status()
        return r.json().get("aliases", {})

    def drop_collection(self, collection: str) -> None:
        r = self._client.get(
            f"{self._base}/admin/collections",
            params={"action": "DELETE", "name": collection},
        )
        r.raise_for_status()

    # ---------- read ----------

    @staticmethod
    def _filter_to_fq(f: Filter) -> str:
        if f.eq is not None:
            return f'{f.field}:"{f.eq}"'
        if f.any:
            joined = " OR ".join(f'"{v}"' for v in f.any)
            return f"{f.field}:({joined})"
        lo = f.gte if f.gte is not None else "*"
        hi = f.lte if f.lte is not None else "*"
        return f"{f.field}:[{lo} TO {hi}]"

    # Endeca match modes as edismax `mm`. "partial" is Endeca MatchPartial:
    # 2<-1 means "with 2 or more clauses, all but one must match".
    # "all_partial" is the FIRST pass of a two-pass fallback, and the first pass
    # of MatchAllPartial is exactly MatchAll -- the retry is a pipeline policy
    # (RetrieveStage), deliberately not hidden inside the adapter.
    _MM = {"all": "100%", "any": "1", "partial": "2<-1", "all_partial": "100%"}

    # Endeca ranking modules -> sortable Solr fields. `static` carries its own
    # field, so it is absent here on purpose.
    _SORT_FIELD = {
        "nterms": "nterms_i",
        "exact": "exact_match_i",
        "score": "score",
    }

    def _params_for(self, plan: RetrievalPlan) -> dict[str, Any]:
        params: dict[str, Any] = {
            "wt": "json",
            "start": plan.start,
            "rows": plan.rows,
            # availability_s added 2026-08-16: an agent recommending an
            # unbuyable product is worse than one recommending nothing, and
            # until now the adapter never returned it, so no caller COULD know.
            "fl": "id,score,display_min_s,sku,brand_exact,availability_s,title_en,desc_en",
        }

        lexical = next(
            (s for s in plan.strategies if isinstance(s, LexicalStrategy)), None
        )
        if lexical:
            params["defType"] = "edismax"
            params["qf"] = " ".join(f"{k}^{v}" for k, v in lexical.fields.items())
            params["q"] = lexical.query
            # mm is meaningless outside edismax; only set it when there is a
            # lexical query for it to constrain. Solr's default is OR, so
            # omitting mm silently gives MatchAny for every mode.
            params["mm"] = self._MM[plan.match_mode]
        else:
            params["q"] = "*:*"

        # WITH a lexical query, kNN runs as a RERANKER so the lexical query keeps
        # defining the facet domain -- a should-clause would truncate the match
        # set via topK and corrupt facet counts on category pages.
        #
        # WITHOUT one, it must be the MAIN query. A reranker only reorders the
        # first reRankDocs of whatever `q` returned, and with no lexical query
        # that `q` is `*:*` -- an arbitrary slice of the index in index order.
        # Measured on 4,998 products, "bathroom fan" as a reranker returned
        # "The Skyrim Library" and a pocket knife; vector-only nDCG@10 was 0.009.
        # It was invisible on a 40-product corpus because 40 < reRankDocs.
        vector = next((s for s in plan.strategies if isinstance(s, VectorStrategy)), None)
        if vector and vector.vector:
            literal = "[" + ",".join(str(x) for x in vector.vector) + "]"
            knn = f"{{!knn f={vector.field} topK={vector.topk}}}{literal}"
            if lexical:
                params["rq"] = (
                    f"{{!rerank reRankQuery=$rqq reRankDocs={vector.topk} "
                    f"reRankWeight={vector.weight}}}"
                )
                params["rqq"] = knn
            else:
                params["q"] = knn

        if plan.sort_stack:
            if vector and vector.vector:
                raise SortRerankConflictError(
                    "sort_stack and a kNN rerank cannot both apply: Solr keeps the "
                    "rerank and drops the sort without error. Use one, or wait for "
                    "application-layer fusion (Phase 2)."
                )
            params["sort"] = ",".join(
                [f"{self._SORT_FIELD.get(c.module) or c.field} {c.direction}"
                 for c in plan.sort_stack] + [_TIE_BREAK]
            )
        elif not (vector and vector.vector):
            # 🔴 A DETERMINISTIC tie-break, so two nodes rank identically.
            #
            # Without it Lucene orders equal-scoring documents by internal
            # docid, which depends on the order they were INDEXED. Two nodes
            # each rebuilt from Postgres hold the same documents with the same
            # scores and still disagree -- MEASURED 2026-08-16 across two live
            # nodes: identical hits at ranks 1-3 for "bathroom fan" and ranks
            # 4 and 5 swapped.
            #
            # Behind a load balancer that is a shopper seeing a product twice on
            # page 2 and never on page 3, and it cannot reproduce on one node.
            #
            # Skipped when a kNN rerank is active: Solr keeps the rerank and
            # silently DISCARDS the sort, so adding one there would buy nothing
            # and hide the conflict SortRerankConflictError exists to surface.
            params["sort"] = f"score desc,{_TIE_BREAK}"

        # QueryElevationComponent. solrconfig records the trap: elevateIds and
        # forceElevation do NOTHING unless the component is declared AND listed
        # in the handler's last-components. forceElevation is required here --
        # without it a pin only holds while sorting by relevance, so adding a
        # sort stack would silently unpin everything.
        if plan.elevate_ids:
            params["elevateIds"] = ",".join(plan.elevate_ids)
            params["forceElevation"] = "true"
        if plan.exclude_ids:
            params["excludeIds"] = ",".join(plan.exclude_ids)

        if plan.boosts:
            # Multiplicative, applied to the whole query. edismax `boost` takes a
            # function; if(query(...),factor,1) leaves non-matching documents
            # untouched instead of zeroing them.
            params["boost"] = " ".join(
                f'if(query({{!v="{("id" if b.field == "doc_id" else b.field)}:{b.value}"}}),'
                f"{b.factor},1)"
                for b in plan.boosts
            )

        fqs = [self._filter_to_fq(f) for f in plan.filters]
        if not plan.include_excluded:
            # MEASURED 2026-08-16: this filter did not exist. exclude_from_search_b
            # was mapped, indexed "because it is filtered on", and given docValues
            # so an atomic update could not destroy it -- and nothing filtered on
            # it, so a product the merchandiser hid was returned by search. The
            # schema comment names that exact symptom as the reason the field
            # exists; the mapping half was fixed and the query half was not.
            #
            # NEGATIVE, not `:false`. A document written before the field existed
            # has no value, and `exclude_from_search_b:false` would drop it --
            # treating "unmarked" as "excluded" and emptying an older index.
            fqs.append("-exclude_from_search_b:true")
        if not plan.include_out_of_window:
            # NEGATIVE ranges, for the same reason the exclusion filter is
            # negative: a document with no effective_from matches no range, so a
            # negated range KEEPS it. `effective_from:[* TO NOW]` would drop
            # every product that never set a window -- treating "unmarked" as
            # "expired" and emptying a catalogue where nobody uses scheduling,
            # which is most of them.
            #
            #   -effective_from:[NOW TO *]  drops what has not opened yet
            #   -effective_to:[* TO NOW]    drops what has closed
            fqs.append("-effective_from:[NOW TO *]")
            fqs.append("-effective_to:[* TO NOW]")
        if plan.collapse:
            fqs.append(f"{{!collapse field={plan.collapse} nullPolicy=expand}}")
        if fqs:
            params["fq"] = fqs

        if plan.facets:
            params["facet"] = "true"
            params["facet.field"] = [f.field for f in plan.facets]
            params["facet.mincount"] = 1

        return params

    def query(self, plan: RetrievalPlan, collection: str) -> ResultSet:
        params = self._params_for(plan)

        # POST, always -- never GET. A kNN vector travels in `rqq`, and a real
        # 384-dim embedding serialises to a ~8,950 char URL against Jetty's
        # 8192-byte requestHeaderSize, which Solr answers with 414 URI Too Long.
        # One transport for every query, so the path under test is the path
        # production runs; branching on "is there a vector" would leave the
        # lexical route untested against the limit it will eventually hit.
        r = self._client.post(f"{self._base}/{collection}/select", data=params)
        r.raise_for_status()
        data = r.json()

        hits = [
            Hit(
                doc_id=d["id"],
                score=d.get("score", 0.0),
                fields={k: v for k, v in d.items() if k not in ("id", "score")},
            )
            for d in data["response"]["docs"]
        ]

        facets: dict[str, Any] = {}
        raw = data.get("facet_counts", {}).get("facet_fields", {})
        for field, flat in raw.items():
            facets[field] = dict(zip(flat[::2], flat[1::2], strict=False))

        return ResultSet(hits=hits, total=data["response"]["numFound"], facets=facets)

    def terms(self, field: str, collection: str, limit: int = 10000) -> dict[str, int]:
        """Indexed vocabulary for a field, as term -> document frequency.

        Feeds the Did-You-Mean speller. Taking the vocabulary from the index
        rather than a dictionary is the whole point: brand names, model codes
        and material names are spelled correctly and appear in no dictionary,
        so a dictionary-based speller "corrects" them into nonsense.
        """
        r = self._client.post(
            f"{self._base}/{collection}/terms",
            data={
                "terms": "true",
                "terms.fl": field,
                "terms.limit": limit,
                "terms.sort": "count",
                "wt": "json",
            },
        )
        r.raise_for_status()
        flat = r.json().get("terms", {}).get(field, [])
        return dict(zip(flat[::2], flat[1::2], strict=False))

    def suggest_terms(self, field: str, prefix: str, collection: str,
                      limit: int = 10) -> list[str]:
        """Prefix terms for autocomplete, most frequent first.

        Shares the terms component with `terms()` rather than adding Solr's
        suggester: the suggester builds its OWN dictionary, which knows nothing
        about tenants, entitlements or exclude_from_search_b -- so every
        suggestion it produced would be a hole through three boundaries the rest
        of the system checks.

        POST, matching terms(): a prefix is short, but the habit of putting
        query state in a URL is what produced HTTP 414 on every semantic query.
        """
        r = self._client.post(
            f"{self._base}/{collection}/terms",
            data={
                "terms": "true",
                "terms.fl": field,
                "terms.prefix": prefix,
                "terms.limit": limit,
                "terms.sort": "count",
                "wt": "json",
            },
        )
        r.raise_for_status()
        flat = r.json().get("terms", {}).get(field, [])
        return list(flat[::2])

    def field_names_in_index(self, collection: str) -> list[str]:
        """Field names documents ACTUALLY carry, dynamic instances included.

        The schema cannot answer this. `attr_s_*` is a pattern, so a schema read
        returns the pattern and never `attr_s_material` -- and the whole point of
        a dynamic field is that the interesting names are the ones nobody
        declared. Luke reports what is really in the index.

        🔴 This exists because the facet recommender's workbench screen filtered
        SCHEMA fields by an `attr_s_` prefix, which matched nothing, ever. The
        screen therefore scored only the three statically-declared candidates and
        could not see a single product attribute -- in a feature whose entire
        purpose is deciding which product attributes deserve to be facets. The
        CLI had it right and asked Luke directly, so the two callers of one
        recommender silently disagreed.
        """
        return sorted(self.field_doc_counts(collection))

    def field_doc_counts(self, collection: str) -> dict[str, int]:
        """Field name -> how many documents actually carry it.

        🔴 The only correct source for facet COVERAGE. The recommender derived
        coverage by summing facet counts, which is right only while no field
        exceeds `facet.limit`. At 400,000 real products every interesting field
        does, so the sum covers the top N values and nothing else:
        `brand_exact` read as 25% when it is on 96% of the catalogue, and
        `primary_category` as 53% against a true 87%. Coverage is the primary
        gate, so understating it by seventy points rejects the best facets in
        the catalogue -- silently, with a confident sentence attached.
        """
        r = self._client.get(
            f"{self._base}/{collection}/admin/luke",
            params={"numTerms": 0, "wt": "json"},
        )
        r.raise_for_status()
        return {name: spec.get("docs", 0)
                for name, spec in r.json().get("fields", {}).items()}

    def facet_values_many(self, fields: list[str], collection: str,
                          min_count: int = 1,
                          limit: int = 300) -> dict[str, dict[str, int]]:
        """Facet counts for many fields in ONE request.

        Solr accepts repeated `facet.field` and counts them in a single pass
        over the result set, so this is one round trip and one scan rather than
        N of each.

        🔴 Not a micro-optimisation. The workbench facet screen called
        `facet_values` in a loop, which is fine at the 5 candidates the ESCI
        corpus used to yield and unusable at the 333 it yields once real product
        attributes are loaded -- 333 sequential queries over 400,000 documents.
        The screen would simply have appeared to hang.

        POSTed, because 333 field names in a query string is exactly the shape
        that produced the 414 outage this repo already paid for once.
        """
        if not fields:
            return {}
        # A LIST under one key is how httpx encodes a repeated form field --
        # `facet.field=a&facet.field=b`, which is what Solr expects.
        data = {"q": "*:*", "rows": "0", "facet": "true",
                "facet.mincount": str(min_count), "facet.limit": str(limit),
                "wt": "json", "facet.field": list(fields)}
        r = self._client.post(f"{self._base}/{collection}/select", data=data)
        r.raise_for_status()
        raw = r.json().get("facet_counts", {}).get("facet_fields", {})
        return {
            field: dict(zip(flat[::2], flat[1::2], strict=False))
            for field, flat in raw.items()
            if flat
        }

    def facet_values(self, field: str, collection: str, min_count: int = 1,
                     limit: int = 300) -> dict[str, int]:
        """Distinct values of one field, with counts. The vocabulary a
        catalogue actually holds, as opposed to one somebody wrote down."""
        r = self._client.post(
            f"{self._base}/{collection}/select",
            data={"q": "*:*", "rows": 0, "facet": "true", "facet.field": field,
                  "facet.mincount": min_count, "facet.limit": limit, "wt": "json"},
        )
        r.raise_for_status()
        flat = r.json().get("facet_counts", {}).get("facet_fields", {}).get(field, [])
        return dict(zip(flat[::2], flat[1::2], strict=False))
