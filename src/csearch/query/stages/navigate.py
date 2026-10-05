from __future__ import annotations

from csearch.model.context import QueryContext
from csearch.nav.dne import DNEEngine
from csearch.nav.engine import NavigationEngine
from csearch.nav.model import PrecedenceRule


class NavigateStage:
    """Turns facet counts into refinements. Runs AFTER retrieve, BEFORE present.

    Navigation state is read from the plan's FILTERS rather than from a separate
    'selected dimensions' field. One source of truth means a merchandiser rule
    using  and a precedence rule can never disagree about what
    the shopper has selected.

    Uses DNEEngine to prioritize dimensions by information gain (entropy) and
    empirical query-click affinity while respecting precedence gates.
    """

    name = "navigate"

    def __init__(
        self,
        precedence: list[PrecedenceRule] | None = None,
        dne: DNEEngine | None = None,
    ) -> None:
        self._engine = NavigationEngine(precedence=precedence, dne=dne)

    def run(self, ctx: QueryContext) -> QueryContext:
        results = ctx.output.results
        if results is None:
            # Retrieve failed or has not run. Returning quietly leaves the real
            # error visible in diag.stages instead of burying it under a
            # secondary AttributeError from this stage.
            return ctx
        selected = [f.field for f in ctx.plan.filters] if ctx.plan else []
        query = ctx.input.raw if ctx.input else ""
        ctx.output.refinements = self._engine.refine(
            results.facets,
            total=results.total,
            selected=selected,
            query=query,
        )
        return ctx
