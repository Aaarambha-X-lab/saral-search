from csearch.model.context import QueryContext
from csearch.model.plan import Filter, ResultSet, RetrievalPlan
from csearch.nav.model import PrecedenceRule
from csearch.query.stages.navigate import NavigateStage


def _ctx(facets: dict, total: int, filters: list[Filter] | None = None) -> QueryContext:
    ctx = QueryContext.new(raw="shoes", tenant_id="acme", site_id="US", locale="en-US")
    ctx.plan = RetrievalPlan(filters=filters or [])
    ctx.output.results = ResultSet(hits=[], total=total, facets=facets)
    return ctx


def test_stage_writes_refinements_onto_the_context():
    ctx = NavigateStage().run(_ctx({"brand_exact": {"Nike": 3, "Asics": 1}}, total=4))
    assert [r.dimension for r in ctx.output.refinements] == ["brand_exact"]


def test_stage_marks_an_implicit_dimension():
    ctx = NavigateStage().run(_ctx({"brand_exact": {"Nike": 4}}, total=4))
    assert ctx.output.refinements[0].implicitly_selected is True


def test_active_filters_count_as_selected_for_precedence():
    """Navigation state IS the filter list. There is no second mechanism."""
    stage = NavigateStage(
        precedence=[PrecedenceRule(when_selected="primary_category", reveal="size_exact")]
    )
    facets = {"size_exact": {"9": 2}}
    hidden = stage.run(_ctx(facets, total=2)).output.refinements
    assert [r.dimension for r in hidden] == []

    shown = stage.run(
        _ctx(facets, total=2, filters=[Filter(field="primary_category", eq="shoes")])
    ).output.refinements
    assert [r.dimension for r in shown] == ["size_exact"]


def test_stage_is_a_no_op_without_results():
    """A failed retrieve must not make this stage explode and hide the error."""
    ctx = QueryContext.new(raw="x", tenant_id="acme", site_id="US", locale="en-US")
    assert NavigateStage().run(ctx).output.refinements == []
