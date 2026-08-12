from csearch.model.context import QueryContext
from csearch.model.plan import (
    Facet,
    Filter,
    LexicalStrategy,
    ResultSet,
    RetrievalPlan,
    VectorStrategy,
)
from csearch.query.fusion import fuse

_TITLE_FIELD = {"en": "title_en", "es": "title_es"}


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

        results = self._adapter.query(plan, self._collection)

        if requested == "all_partial" and results.total == 0:
            plan = plan.model_copy(update={"match_mode": "any"})
            results = self._adapter.query(plan, self._collection)
            ctx.diag.notes["match_fallback"] = True

        if ctx.input.query_vector:
            results = self._fuse_with_vector_branch(ctx, plan, results)

        ctx.plan = plan
        ctx.output.results = results
        return ctx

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
