import json

from csearch.index.adapter import Hit, ResultSet
from csearch.model.context import QueryContext
from csearch.query.stages.parse import ParseStage
from csearch.query.stages.present import PresentStage
from csearch.query.stages.retrieve import RetrieveStage


class FakeAdapter:
    def __init__(self) -> None:
        self.last_plan = None

    def query(self, plan, collection):
        self.last_plan = plan
        return ResultSet(
            hits=[Hit(doc_id="acme!US!S1", score=1.0,
                      fields={"display_min_s": json.dumps({"title": "Shoe", "price": 99.0})})],
            total=1,
        )


def _ctx(raw: str = "  Running   SHOES  ") -> QueryContext:
    return QueryContext.new(raw=raw, tenant_id="acme", site_id="US", locale="en-US")


def test_parse_normalises_whitespace_and_case():
    ctx = ParseStage().run(_ctx())
    assert ctx.derived.corrected == "running shoes"


def test_parse_strips_accents_via_nfkd():
    ctx = ParseStage().run(_ctx("audífonos"))
    assert ctx.derived.corrected == "audifonos"


def test_parse_sets_language_from_locale():
    ctx = ParseStage().run(_ctx())
    assert ctx.derived.language == "en"


def test_retrieve_builds_a_plan_with_scope_filters():
    ctx = ParseStage().run(_ctx())
    adapter = FakeAdapter()
    ctx = RetrieveStage(adapter, collection="catalog").run(ctx)
    fields = {f.field for f in adapter.last_plan.filters}
    assert {"site_id", "entitlement_tokens"} <= fields


def test_retrieve_targets_the_locale_specific_title_field():
    ctx = ParseStage().run(_ctx())
    adapter = FakeAdapter()
    RetrieveStage(adapter, collection="catalog").run(ctx)
    assert "title_en" in adapter.last_plan.strategies[0].fields


def test_present_hydrates_from_display_min_fallback():
    ctx = ParseStage().run(_ctx())
    ctx = RetrieveStage(FakeAdapter(), collection="catalog").run(ctx)
    ctx = PresentStage().run(ctx)
    grid = next(s for s in ctx.output.layout if s["slot"] == "main")
    assert grid["results"][0]["title"] == "Shoe"


def test_present_emits_a_layout_not_a_bare_list():
    """The response is a composed page — the Experience Manager equivalent."""
    ctx = ParseStage().run(_ctx())
    ctx = RetrieveStage(FakeAdapter(), collection="catalog").run(ctx)
    ctx = PresentStage().run(ctx)
    assert [s["slot"] for s in ctx.output.layout] == ["main"]
    assert ctx.output.layout[0]["type"] == "product_grid"
