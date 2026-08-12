from csearch.model.context import QueryContext
from csearch.model.plan import Hit, ResultSet
from csearch.query.spell import Vocabulary
from csearch.query.stages.spell import SpellStage


class _Adapter:
    def __init__(self, total: int) -> None:
        self._total = total
        self.queries: list[str] = []

    def query(self, plan, collection):
        self.queries.append(plan.strategies[0].query)
        return ResultSet(hits=[Hit(doc_id="A", score=1.0)] * self._total, total=self._total)

    def terms(self, field: str, collection: str) -> dict[str, int]:
        return {"running": 40, "shoe": 35, "asics": 5}


def _ctx(raw: str) -> QueryContext:
    ctx = QueryContext.new(raw=raw, tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = raw
    ctx.output.results = ResultSet(total=0)
    return ctx


def test_a_zero_result_query_gets_a_suggestion():
    ctx = SpellStage(Vocabulary.from_terms({"running": 40, "shoe": 35})).run(_ctx("runing shoe"))
    assert ctx.output.did_you_mean == "running shoe"


def test_a_query_with_results_is_left_alone():
    """Suggesting a correction for a query that WORKED tells the shopper their
    successful search was wrong. Zero results is the trigger, not spelling."""
    ctx = _ctx("runing shoe")
    ctx.output.results = ResultSet(total=12)
    assert SpellStage(Vocabulary.from_terms({"running": 40})).run(ctx).output.did_you_mean is None


def test_no_suggestion_when_nothing_is_close():
    ctx = SpellStage(Vocabulary.from_terms({"running": 40})).run(_ctx("xylophone"))
    assert ctx.output.did_you_mean is None


def test_the_suggestion_is_recorded_in_diag():
    ctx = SpellStage(Vocabulary.from_terms({"running": 40})).run(_ctx("runing"))
    assert ctx.diag.notes.get("did_you_mean") == "running"


def test_the_stage_never_rewrites_the_query_itself():
    """Auto-correcting silently is how a shopper ends up unable to search for
    what they actually typed. Suggest; let them choose."""
    ctx = SpellStage(Vocabulary.from_terms({"running": 40})).run(_ctx("runing"))
    assert ctx.derived.corrected == "runing"
