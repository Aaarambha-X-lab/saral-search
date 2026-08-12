from typing import Any

import httpx

from csearch.index.adapter import Hit, ResultSet
from csearch.index.mapping import cpd_to_solr_doc
from csearch.model.document import CPD
from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan, VectorStrategy


class SolrAdapter:
    """The only module that knows Solr syntax exists."""

    def __init__(self, base_url: str, timeout: float = 30.0) -> None:
        self._base = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout)

    # ---------- write ----------

    def upsert(self, docs: list[CPD], collection: str) -> None:
        payload = [cpd_to_solr_doc(d) for d in docs]
        r = self._client.post(f"{self._base}/{collection}/update", json=payload)
        r.raise_for_status()

    def patch(self, doc_id: str, fields: dict[str, Any], collection: str) -> None:
        """Fast lane. Uses Solr atomic 'set' on docValues-only fields."""
        atomic = {"id": doc_id, **{k: {"set": v} for k, v in fields.items()}}
        r = self._client.post(f"{self._base}/{collection}/update", json=[atomic])
        r.raise_for_status()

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

    def query(self, plan: RetrievalPlan, collection: str) -> ResultSet:
        params: dict[str, Any] = {
            "wt": "json",
            "start": plan.start,
            "rows": plan.rows,
            "fl": "id,score,display_min_s,sku,brand_exact",
        }

        lexical = next(
            (s for s in plan.strategies if isinstance(s, LexicalStrategy)), None
        )
        if lexical:
            params["defType"] = "edismax"
            params["qf"] = " ".join(f"{k}^{v}" for k, v in lexical.fields.items())
            params["q"] = lexical.query
        else:
            params["q"] = "*:*"

        # kNN runs as a RERANKER so the lexical query defines the facet domain.
        # Using it as a should-clause would truncate the match set via topK and
        # corrupt facet counts on category pages.
        vector = next((s for s in plan.strategies if isinstance(s, VectorStrategy)), None)
        if vector and vector.vector:
            literal = "[" + ",".join(str(x) for x in vector.vector) + "]"
            params["rq"] = (
                f"{{!rerank reRankQuery=$rqq reRankDocs={vector.topk} "
                f"reRankWeight={vector.weight}}}"
            )
            params["rqq"] = f"{{!knn f={vector.field} topK={vector.topk}}}{literal}"

        fqs = [self._filter_to_fq(f) for f in plan.filters]
        if plan.collapse:
            fqs.append(f"{{!collapse field={plan.collapse} nullPolicy=expand}}")
        if fqs:
            params["fq"] = fqs

        if plan.facets:
            params["facet"] = "true"
            params["facet.field"] = [f.field for f in plan.facets]
            params["facet.mincount"] = 1

        r = self._client.get(f"{self._base}/{collection}/select", params=params)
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
