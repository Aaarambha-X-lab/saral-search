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
            row = {"doc_id": hit.doc_id, "score": hit.score}
            raw = hit.fields.get("display_min_s")
            if raw:
                try:
                    display = json.loads(raw)
                except (ValueError, TypeError):
                    display = None
                # A corrupt or non-object payload on ONE document must not blank the
                # whole results page. Degrade that row to id+score and keep going.
                if isinstance(display, dict):
                    row.update(display)
            rows.append(row)

        ctx.output.layout = [
            {
                "slot": "main",
                "type": "product_grid",
                "results": rows,
                "total": results.total,
                "facets": results.facets,
            }
        ]

        if ctx.output.refinements:
            ctx.output.layout.append(
                {
                    "slot": "refinements",
                    "type": "guided_navigation",
                    # Implicit dimensions are RETURNED but flagged, not dropped.
                    # The client can render them as breadcrumbs; filtering them
                    # out here would make them impossible to explain.
                    "refinements": [r.model_dump() for r in ctx.output.refinements],
                }
            )
        return ctx
