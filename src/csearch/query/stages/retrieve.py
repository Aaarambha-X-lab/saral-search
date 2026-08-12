from csearch.model.context import QueryContext
from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan

_TITLE_FIELD = {"en": "title_en", "es": "title_es"}


class RetrieveStage:
    """Builds a RetrievalPlan and hands it to whichever engine is configured."""

    name = "retrieve"

    def __init__(self, adapter, collection: str) -> None:
        self._adapter = adapter
        self._collection = collection

    def run(self, ctx: QueryContext) -> QueryContext:
        lang = ctx.derived.language or "en"
        title_field = _TITLE_FIELD.get(lang, "title_en")

        plan = RetrievalPlan(
            strategies=[
                LexicalStrategy(
                    fields={title_field: 3.0, "brand_text": 1.5},
                    query=ctx.derived.corrected or ctx.input.raw,
                )
            ],
            filters=[
                # tenant and site are injected server-side, never client-supplied
                Filter(field="site_id", eq=ctx.input.site_id),
                Filter(field="entitlement_tokens", any=ctx.input.entitlement_tokens),
            ],
        )
        ctx.plan = plan
        ctx.output.results = self._adapter.query(plan, self._collection)
        return ctx
