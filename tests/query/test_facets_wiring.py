"""Facets must actually be REQUESTED, not merely supported.

Found 2026-08-12 by asking the running service for guided navigation on 4,998
real products: `refinements` came back empty. The adapter facets correctly, the
NavigationEngine is fully tested, and PresentStage renders a refinements slot --
but RetrieveStage never put a single Facet on the plan, so NavigateStage was
handed an empty dict every time and dutifully produced nothing.

Every layer worked. The feature did not.
"""

from csearch.model.context import QueryContext
from csearch.model.plan import Hit, ResultSet
from csearch.query.stages.retrieve import RetrieveStage


class _Recorder:
    def __init__(self) -> None:
        self.plans = []

    def query(self, plan, collection):
        self.plans.append(plan)
        return ResultSet(hits=[Hit(doc_id="A", score=1.0)], total=1,
                         facets={"brand_exact": {"Nike": 1}})


def _ctx(**kw) -> QueryContext:
    ctx = QueryContext.new(raw="fan", tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = "fan"
    for k, v in kw.items():
        setattr(ctx.input, k, v)
    return ctx


def test_the_plan_carries_facets_by_default():
    """Without this the refinement panel is empty on every search."""
    rec = _Recorder()
    RetrieveStage(rec, "c").run(_ctx())
    assert [f.field for f in rec.plans[0].facets], "no facets requested"


def test_the_caller_can_choose_which_dimensions_to_facet():
    rec = _Recorder()
    RetrieveStage(rec, "c").run(_ctx(facet_fields=["attr_s_color"]))
    assert [f.field for f in rec.plans[0].facets] == ["attr_s_color"]


def test_faceting_can_be_turned_off_for_a_cheap_query():
    """Faceting is not free. An autocomplete call should be able to skip it."""
    rec = _Recorder()
    RetrieveStage(rec, "c").run(_ctx(facet_fields=[]))
    assert rec.plans[0].facets == []


def test_paging_reaches_the_plan():
    """`rows` was accepted by the API and silently ignored: every search
    returned the default 24 however few the caller asked for."""
    rec = _Recorder()
    RetrieveStage(rec, "c").run(_ctx(rows=3, start=10))
    assert rec.plans[0].rows == 3 and rec.plans[0].start == 10


def test_the_vector_branch_does_not_double_count_facets():
    """Facets come from the lexical branch only (spec 3.5). Asking the vector
    branch for them too would waste the work and risk the wrong counts winning."""
    rec = _Recorder()
    RetrieveStage(rec, "c").run(_ctx(query_vector=[0.1] * 384))
    lexical, vector = rec.plans
    assert lexical.facets and vector.facets == []
