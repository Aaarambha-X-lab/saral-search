from csearch.model.context import QueryContext
from csearch.nav.engine import NavigationEngine
from csearch.nav.model import PrecedenceRule


class NavigateStage:
    """Turns facet counts into refinements. Runs AFTER retrieve, BEFORE present.

    Navigation state is read from the plan's FILTERS rather than from a separate
    "selected dimensions" field. One source of truth means a merchandiser rule
    using `filter_active` and a precedence rule can never disagree about what
    the shopper has selected -- which is exactly the kind of disagreement nobody
    would notice until a refinement appeared for a state it should not have.
    """

    name = "navigate"

    def __init__(self, precedence: list[PrecedenceRule] | None = None) -> None:
        self._engine = NavigationEngine(precedence)

    def run(self, ctx: QueryContext) -> QueryContext:
        results = ctx.output.results
        if results is None:
            # Retrieve failed or has not run. Returning quietly leaves the real
            # error visible in diag.stages instead of burying it under a
            # secondary AttributeError from this stage.
            return ctx
        selected = [f.field for f in ctx.plan.filters] if ctx.plan else []
        ctx.output.refinements = self._engine.refine(
            results.facets, total=results.total, selected=selected
        )
        return ctx
