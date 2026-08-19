from csearch.model.context import QueryContext
from csearch.model.plan import RetrievalPlan
from csearch.rules.engine import RuleEngine


class RulesStage:
    """Applies merchandiser rules to the plan, BEFORE retrieval.

    Ordering matters and is not arbitrary: this stage shapes the plan that
    RetrieveStage executes. Run it afterwards and a pin arrives too late to
    change anything -- and would fail silently, because the query still succeeds.
    """

    name = "rules"

    def __init__(self, store) -> None:
        self._store = store

    def run(self, ctx: QueryContext) -> QueryContext:
        # RulesStage runs before RetrieveStage, so there is usually no plan yet.
        # Conditions like `filter_active` still need something to inspect.
        if ctx.plan is None:
            ctx.plan = RetrievalPlan()
        engine = RuleEngine(self._store.list_active(ctx.input.tenant_id))
        return engine.apply(ctx, engine.match(ctx))
