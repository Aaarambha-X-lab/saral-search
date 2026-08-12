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


# --- zones reach the layout ---

def test_zone_content_is_rendered_into_the_layout():
    from csearch.model.plan import ResultSet
    from csearch.query.stages.present import PresentStage

    ctx = QueryContext.new(raw="x", tenant_id="acme", site_id="US", locale="en-US")
    ctx.output.results = ResultSet(total=0)
    ctx.output.zones = {"top": [{"rule_id": "r", "style": "banner", "payload": {"t": 1}}]}
    out = PresentStage().run(ctx)
    banner = [s for s in out.output.layout if s["slot"] == "top"]
    assert banner and banner[0]["type"] == "banner" and banner[0]["rule_id"] == "r"


def test_zones_render_in_a_fixed_order_not_dict_order():
    """Two identical requests must produce the same page."""
    from csearch.model.plan import ResultSet
    from csearch.query.stages.present import PresentStage

    ctx = QueryContext.new(raw="x", tenant_id="acme", site_id="US", locale="en-US")
    ctx.output.results = ResultSet(total=0)
    ctx.output.zones = {
        "bottom": [{"rule_id": "b", "style": "banner", "payload": {}}],
        "top": [{"rule_id": "t", "style": "banner", "payload": {}}],
    }
    slots = [s["slot"] for s in PresentStage().run(ctx).output.layout if s["slot"] != "main"]
    assert slots == ["top", "bottom"]


def test_an_unknown_zone_still_renders_rather_than_vanishing():
    from csearch.model.plan import ResultSet
    from csearch.query.stages.present import PresentStage

    ctx = QueryContext.new(raw="x", tenant_id="acme", site_id="US", locale="en-US")
    ctx.output.results = ResultSet(total=0)
    ctx.output.zones = {"invented": [{"rule_id": "r", "style": "banner", "payload": {}}]}
    assert any(s["slot"] == "invented" for s in PresentStage().run(ctx).output.layout)
