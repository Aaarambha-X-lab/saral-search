from csearch.model.context import QueryContext
from csearch.model.plan import (
    Facet,
    Filter,
    LexicalStrategy,
    ResultSet,
    RetrievalPlan,
    VectorStrategy,
)
from csearch.query.art import ARTEngine
from csearch.query.fusion import fuse
from csearch.query.personalize import PersonalizationEngine

_TITLE_FIELD = {"en": "title_en", "es": "title_es"}


# Injected from the credential, never from the request. Named here so the list
# is in one place and a new one cannot be forgotten.
_SERVER_CONTROLLED = frozenset({"tenant_id", "site_id", "entitlement_tokens"})


class RetrieveStage:
    """Builds a RetrievalPlan and hands it to whichever engine is configured.

    When the request carries a query vector this runs TWO branches and fuses
    them in the application layer. That is not an optimisation -- it is the only
    arrangement in which the Endeca sort stack and semantic ranking can both
    apply. Solr answers `rq={!rerank}` plus `sort` by keeping the rerank and
    silently discarding the sort (spec 3.5), so a single combined query would
    quietly drop one of the two features the caller asked for.
    """

    name = "retrieve"

    def __init__(
        self,
        adapter,
        collection: str,
        art: ARTEngine | None = None,
        personalize: PersonalizationEngine | None = None,
    ) -> None:
        self._adapter = adapter
        self._collection = collection
        self._art = art or ARTEngine()
        self._personalize = personalize or PersonalizationEngine()

    def run(self, ctx: QueryContext) -> QueryContext:
        lang = ctx.derived.language or "en"
        title_field = _TITLE_FIELD.get(lang, "title_en")
        requested = ctx.input.match_mode

        # MatchAllPartial is two passes, not a mode Solr understands: require
        # every term, and only if that finds nothing, loosen. This lives in the
        # pipeline rather than the adapter because "retry with a looser rule" is
        # a policy decision -- and because burying a second network round trip
        # inside something that looks like one query is how latency mysteries start.
        first_pass = "all" if requested == "all_partial" else requested

        plan = RetrievalPlan(
            strategies=[
                LexicalStrategy(
                    # desc_en at 0.5. MEASURED 2026-08-16 on 5,482 human
                    # judgements: title-only 0.1801, +descriptions 0.2218, a
                    # +0.042 gain -- larger than the cross-encoder reranker
                    # earns for ~150ms of latency, for one field and no
                    # query-time cost.
                    #
                    # 🔴 It was indexed, populated and NOT SEARCHED for a day.
                    # The measurement was taken with a hand-built plan, the
                    # field shipped, and nothing added it here -- so the whole
                    # measured win sat inert. Found by the unused-field audit.
                    fields=self._search_fields(ctx, title_field),
                    query=ctx.derived.expanded or ctx.derived.corrected or ctx.input.raw,
                )
            ],
            filters=[
                # tenant and site are injected server-side, never client-supplied.
                #
                # 🔴 The tenant filter is a SECURITY boundary, not tidiness. It
                # was missing until 2026-08-12: doc_ids are namespaced
                # (tenant!site!sku) but the QUERY was not, so two tenants sharing
                # a site_id saw each other's products. Caught only when a feed
                # test wrote a rival tenant's catalogue and searched as acme.
                Filter(field="tenant_id", eq=ctx.input.tenant_id),
                Filter(field="site_id", eq=ctx.input.site_id),
                Filter(field="entitlement_tokens", any=ctx.input.entitlement_tokens),
                # Client refinements, appended AFTER the server's. A client
                # filter naming tenant_id, site_id or entitlement_tokens is
                # DROPPED rather than AND-ed: AND-ing happens to be safe today
                # because it can only narrow, and relying on that is one
                # refactor away from a client widening its own scope.
                *[f for f in ctx.input.filters
                  if f.field not in _SERVER_CONTROLLED],
            ],
            match_mode=first_pass,
            # REQUESTED, not merely supported. Until 2026-08-12 no Facet was
            # ever put on the plan, so NavigateStage received an empty dict and
            # the refinement panel was empty on every search -- while the
            # adapter, the NavigationEngine and PresentStage all worked.
            facets=[Facet(field=f) for f in ctx.input.facet_fields],
            rows=ctx.input.rows,
            start=ctx.input.start,
            # The sort stack rides the LEXICAL branch only. It owns the match
            # domain and therefore the facet counts.
            sort_stack=list(ctx.input.sort_stack),
        )

        # RulesStage ran first and may have put pins, buries, boosts and injected
        # filters on ctx.plan. Building a fresh plan here would throw all of that
        # away -- silently, because the query would still succeed and simply
        # return unpinned results.
        if ctx.plan is not None:
            plan.elevate_ids = list(ctx.plan.elevate_ids)
            plan.exclude_ids = list(ctx.plan.exclude_ids)
            plan.boosts = list(ctx.plan.boosts)
            plan.filters.extend(ctx.plan.filters)

        # ART (Automatic Relevance Tuning) and In-Journey Personalization boosts
        query_text = ctx.derived.expanded or ctx.derived.corrected or ctx.input.raw
        pinned_ids = set(plan.elevate_ids)
        art_boosts = self._art.get_boosts(query_text, exclude_doc_ids=pinned_ids)
        if art_boosts:
            plan.boosts.extend(art_boosts)
            ctx.diag.notes["art_applied"] = [b.value for b in art_boosts]

        session_boosts = self._personalize.get_session_boosts(getattr(ctx.input, "context", None))
        if session_boosts:
            plan.boosts.extend(session_boosts)
            ctx.diag.notes["personalized"] = True

        results = self._adapter.query(plan, self._collection)

        # The vector branch is ITSELF a fallback: it finds documents the strict
        # lexical pass missed, including ones in another language. So try it
        # before loosening the lexical match.
        #
        # MEASURED 2026-08-15, `ventilador de techo` against the English
        # catalogue. Loosening first sends match_mode to `any`, which matches
        # the Spanish preposition "de" -- present in nearly every Spanish title
        # in the corpus -- pulling in 38 arbitrary products. They carry fusion
        # weight 1.0 against the vector branch's 0.4, so they win: the first
        # real ventilation fan fell from rank 6 to rank 26, and the top ten held
        # zipper kits, baking mats and a VR headset. Trying the vector branch
        # first is what makes cross-lingual retrieval work at all.
        if ctx.input.query_vector:
            results = self._fuse_with_vector_branch(ctx, plan, results)

        # 🔴 IDENTIFIERS. `sku`, `product_id`, `mpn` and `gtin` are all indexed
        # and populated, and until 2026-08-23 none of them was ever SEARCHED --
        # so a shopper or a call-centre agent pasting a part number got nothing.
        # Proven on the ESCI collection: `q=sku:1441316698` returned 1 hit, the
        # same string through the production field list returned 0.
        #
        # ⚠️ A SEPARATE branch, deliberately NOT extra entries in `qf` above.
        # That was tried first and it is wrong: edismax computes `mm` across the
        # dismax clauses, so adding four fields changes matching for queries
        # that have nothing to do with identifiers. MEASURED -- the query
        # "- it's not you (sara eckel)" went from 153 hits to ZERO on the same
        # mm, with only the field COUNT changed, and nDCG@10 over 400 judged
        # queries fell 0.1421 -> 0.1386. Every regression was a query containing
        # numbers.
        #
        # Runs ONLY when the strict pass found nothing, and BEFORE loosening:
        #   * a query that already works is never touched, so this cannot
        #     regress ranking at all -- which is the property the `qf` version
        #     could not have;
        #   * it costs one extra Solr call on zero-result queries only;
        #   * loosening a pasted SKU to `any` would return arbitrary products,
        #     which is worse than the empty page it replaces.
        if results.total == 0:
            identified = self._identifier_branch(ctx, plan)
            if identified is not None and identified.total:
                ctx.diag.notes["matched_identifier"] = True
                results = identified
                ctx.output.results = results

        # Only now, if there is still nothing to show, loosen the lexical match
        # -- the zero-result page this protects against is still worth avoiding.
        if requested == "all_partial" and results.total == 0:
            plan = plan.model_copy(update={"match_mode": "any"})
            results = self._adapter.query(plan, self._collection)
            ctx.diag.notes["match_fallback"] = True
            if ctx.input.query_vector:
                results = self._fuse_with_vector_branch(ctx, plan, results)

        # On the LEXICAL-ONLY path fuse() never runs, so nothing has stamped the
        # branch provenance -- and `score` IS the lexical score there. Recording
        # it as such matters: without this, every non-semantic deployment logs
        # impressions whose lexical feature column is empty, and the gap is
        # invisible until a model trains on it months later.
        #
        # Guarded on lexical_rank being unset so a fused result set (where the
        # real per-branch values are already correct) is never overwritten.
        for rank, hit in enumerate(results.hits, start=1):
            if hit.lexical_rank is None and hit.lexical_score is None:
                hit.lexical_score = hit.score
                hit.lexical_rank = rank

        # A pin that comes back with nothing is otherwise SILENT. The indexed id
        # is `{tenant}!{site}!{variant_id or product_id}`, so as soon as a
        # product has variants the id in the index is the VARIANT's -- and a
        # merchandiser who pins the PRODUCT pins something that exists nowhere.
        # QueryElevationComponent does not complain; the page simply renders
        # unpinned. Typos and delisted SKUs look identical.
        #
        # Only the pins that could have fitted on this page are considered:
        # elevated documents come first, so with fewer rows than pins the
        # remainder are legitimately absent and reporting them would be noise.
        if plan.elevate_ids:
            returned = {h.doc_id for h in results.hits}
            expected = plan.elevate_ids[: plan.rows] if plan.rows else plan.elevate_ids
            missing = [d for d in expected if d not in returned]
            if missing:
                # Deliberately "not returned", never "not found": a tenant filter
                # or an entitlement token is a legitimate reason for a pinned
                # document to be absent, and "not found" would send someone
                # hunting for the wrong thing.
                ctx.diag.notes["pins_not_returned"] = missing

        ctx.plan = plan
        ctx.output.results = results
        return ctx

    # The MEASURED core. desc_en at 0.5 was worth +0.042 nDCG@10 on 5,482 human
    # judgements; title 3.0 and brand 1.5 come from the same study. A tenant who
    # has configured nothing must keep exactly this.
    CORE_WEIGHTS = {"brand_text": 1.5, "desc_en": 0.5}

    def _search_fields(self, ctx, title_field: str) -> dict[str, float]:
        """Core defaults, with the tenant's registry merged OVER them.

        🔴 This exists because hardcoding the field list is what caused both
        search bugs found on 2026-08-23. `desc_en` was indexed, populated and
        not searched for a day; `sku`, `mpn`, `gtin` and `product_id` were never
        searched at all. And the case no audit would catch: a merchandiser marks
        a custom attribute `searchable` in the registry and nothing happens.
        `AttributePolicy.search_fields` already returned exactly what is needed
        and nothing called it -- while its sibling `facet_fields` was wired.

        MERGED, never replacing. Replacing would drop the title from the query
        the first time a tenant declared one searchable attribute: catastrophic
        and completely silent.

        The registry WINS on a conflict, so a tenant whose brand matters more
        than ours does can say so. Merging that only ever added fields would be
        half a feature.

        ⚠️ None means "declared nothing". An empty dict means the same here and
        deliberately so -- reading it as "search no fields" would make every
        query return nothing for a tenant who created a registry and populated
        it later.
        """
        core = {title_field: 3.0, **self.CORE_WEIGHTS}
        declared = ctx.input.search_fields
        if not declared:
            ctx.diag.notes["search_fields_source"] = "core"
            return core
        # 🔴 Adding fields changes edismax `mm` for every query -- measured the
        # same day, when four identifier fields in `qf` took one query from 153
        # hits to zero. That is why identifiers are a separate branch. Here the
        # effect is confined to a tenant who DECLARED these attributes, and the
        # diag note makes it attributable rather than mysterious.
        ctx.diag.notes["search_fields_source"] = "registry"
        return {**core, **declared}

    # ONE field, because it is a copyField fed by sku, product_id, mpn, gtin
    # and upc. The first version of this queried each source field in turn,
    # which is FOUR Solr round trips on every zero-result query -- measured 20%
    # slower on a search-heavy test file, and far worse on a collection where
    # most queries return nothing. `identifiers` collapses it to one.
    IDENTIFIER_FIELD = "identifiers"

    def _identifier_branch(self, ctx, plan):
        """Treat the raw query as an identifier. None if it cannot be one.

        Expressed as a FILTER on a plan with no lexical strategy, so the adapter
        issues `q=*:*` with `fq=identifiers:"<value>"`. That keeps the match
        exact and keeps edismax -- and therefore `mm` -- out of it entirely,
        which is the whole reason this is not extra entries in `qf`. MEASURED
        2026-08-23: four identifier fields in `qf` took the query
        "- it's not you (sara eckel)" from 153 hits to ZERO, and nDCG@10 over
        400 judged queries from 0.1421 to 0.1386.

        ⚠️ `identifiers` is a copyField, so it is populated AT INDEX TIME. A
        collection indexed before 2026-08-23 has the field in its schema and no
        values in it, and this branch will find nothing -- silently, because an
        empty result is indistinguishable from "no such identifier". A reindex
        is required, and `tests/query/test_identifier_search.py` cannot catch
        its absence because it drives a fake adapter.
        """
        raw = (ctx.input.raw or "").strip()
        # Whitespace means prose. A `string` field cannot match a multi-word
        # value anyway, so this skips a pointless round trip rather than
        # changing what can be found. It is NOT a "looks like a SKU" heuristic:
        # such a regex is wrong for somebody's catalogue, because part numbers
        # are words and words are part numbers.
        if not raw or " " in raw:
            return None

        # The SAME filters as the main plan, plus this one. An identifier lookup
        # that dropped them would surface a product the tenant filter, the
        # entitlement tokens or a merchandiser exclusion had removed -- and
        # search itself was found not honouring an exclusion on 2026-08-16.
        id_plan = plan.model_copy(
            update={
                "strategies": [],
                "filters": [*plan.filters, Filter(field=self.IDENTIFIER_FIELD, eq=raw)],
            }
        )
        try:
            found = self._adapter.query(id_plan, self._collection)
        except Exception as exc:  # noqa: BLE001
            # A malformed identifier must not fail the search; the shopper still
            # gets the loosened pass.
            ctx.diag.notes["identifier_branch_error"] = str(exc)
            return None
        if found.total:
            ctx.diag.notes["identifier_field"] = self.IDENTIFIER_FIELD
            return found
        return None

    def _fuse_with_vector_branch(
        self, ctx: QueryContext, lexical_plan: RetrievalPlan, lexical: "ResultSet"
    ) -> "ResultSet":
        """Run the vector branch separately and merge.

        The vector plan deliberately carries NO sort_stack and NO lexical
        strategy: each branch must be individually legal for Solr, or we are
        back to the silent-discard behaviour this whole design exists to avoid.

        Merchandising intent is copied onto both branches. A pin applied to only
        one branch would survive or vanish depending on which branch won fusion
        -- a bug that would look like flaky ranking.
        """
        vector_plan = RetrievalPlan(
            strategies=[
                VectorStrategy(
                    field="text_vector",
                    topk=max(lexical_plan.rows, 50),
                    vector=list(ctx.input.query_vector),
                )
            ],
            filters=list(lexical_plan.filters),
            # No facets on the vector branch: they come from the lexical branch
            # only (spec 3.5), so asking twice wastes the work and risks the
            # wrong counts winning the merge.
            elevate_ids=list(lexical_plan.elevate_ids),
            exclude_ids=list(lexical_plan.exclude_ids),
            boosts=list(lexical_plan.boosts),
            rows=lexical_plan.rows,
        )
        vector = self._adapter.query(vector_plan, self._collection)
        ctx.diag.notes["fusion"] = ctx.input.fusion.mode
        return fuse(lexical, vector, ctx.input.fusion)
