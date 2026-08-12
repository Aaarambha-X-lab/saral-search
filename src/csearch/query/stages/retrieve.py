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
                    fields={title_field: 3.0, "brand_text": 1.5},
                    query=ctx.derived.corrected or ctx.input.raw,
                )
            ],
            filters=[
                # tenant and site are injected server-side, never client-supplied
                Filter(field="site_id", eq=ctx.input.site_id),
                Filter(field="entitlement_tokens", any=ctx.input.entitlement_tokens),
            ],
            match_mode=first_pass,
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

        results = self._adapter.query(plan, self._collection)

        if requested == "all_partial" and results.total == 0:
            plan = plan.model_copy(update={"match_mode": "any"})
            results = self._adapter.query(plan, self._collection)
            ctx.diag.notes["match_fallback"] = True

        ctx.plan = plan
        ctx.output.results = results
        return ctx
