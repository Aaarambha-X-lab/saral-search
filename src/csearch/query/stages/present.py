import json

from csearch.model.context import QueryContext


class PresentStage:
    """Hydrates display data and emits layout slots rather than a bare result list."""

    name = "present"

    def run(self, ctx: QueryContext) -> QueryContext:
        results = ctx.output.results
        if results is None:
            return ctx

        rows = []
        for hit in results.hits:
            raw = hit.fields.get("display_min_s")
            display = json.loads(raw) if raw else {}
            rows.append({"doc_id": hit.doc_id, "score": hit.score, **display})

        ctx.output.layout = [
            {
                "slot": "main",
                "type": "product_grid",
                "results": rows,
                "total": results.total,
                "facets": results.facets,
            }
        ]
        return ctx
