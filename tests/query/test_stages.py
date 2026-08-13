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


class MixedAdapter:
    def query(self, plan, collection):
        return ResultSet(
            hits=[
                Hit(doc_id="acme!US!GOOD", score=2.0,
                    fields={"display_min_s": json.dumps({"title": "Good", "price": 10.0})}),
                Hit(doc_id="acme!US!BROKEN", score=1.0,
                    fields={"display_min_s": "{not valid json"}),
                Hit(doc_id="acme!US!NOTOBJ", score=0.5,
                    fields={"display_min_s": "42"}),
            ],
            total=3,
        )


def test_one_corrupt_document_does_not_blank_the_page():
    """A single bad display payload must degrade that row, not the whole layout."""
    ctx = ParseStage().run(_ctx())
    ctx = RetrieveStage(MixedAdapter(), collection="catalog").run(ctx)
    ctx = PresentStage().run(ctx)
    grid = ctx.output.layout[0]
    assert len(grid["results"]) == 3
    assert grid["results"][0]["title"] == "Good"
    assert "title" not in grid["results"][1]        # degraded, not dropped
    assert grid["results"][1]["doc_id"] == "acme!US!BROKEN"
    assert "title" not in grid["results"][2]        # valid JSON, wrong shape


class _RecordingAdapter:
    """Records the match_mode of every pass. Strict pass returns `strict_total`."""

    def __init__(self, strict_total: int) -> None:
        self.modes: list[str] = []
        self._strict_total = strict_total

    def query(self, plan, collection):
        self.modes.append(plan.match_mode)
        if plan.match_mode == "all":
            return ResultSet(hits=[], total=self._strict_total)
        return ResultSet(hits=[], total=7)


def _fallback_ctx() -> QueryContext:
    return QueryContext.new(
        raw="red running shoe", tenant_id="acme", site_id="US", locale="en-US"
    )


def test_all_partial_falls_back_when_the_strict_pass_is_empty():
    adapter = _RecordingAdapter(strict_total=0)
    ctx = _fallback_ctx()
    ctx.input.match_mode = "all_partial"
    out = RetrieveStage(adapter, "catalog_test_v1").run(ctx)
    assert adapter.modes == ["all", "any"]
    assert out.output.results.total == 7
    assert out.diag.notes.get("match_fallback") is True


def test_all_partial_does_not_fall_back_when_the_strict_pass_hit():
    adapter = _RecordingAdapter(strict_total=3)
    ctx = _fallback_ctx()
    ctx.input.match_mode = "all_partial"
    out = RetrieveStage(adapter, "catalog_test_v1").run(ctx)
    assert adapter.modes == ["all"], "a hit on the strict pass must not trigger a retry"
    assert out.diag.notes.get("match_fallback") is None


def test_plain_all_never_falls_back():
    adapter = _RecordingAdapter(strict_total=0)
    ctx = _fallback_ctx()
    # Set EXPLICITLY. This test is about `all`, not about whatever the default
    # happens to be -- and the default moved to `all_partial` on 2026-08-12
    # after `all` was measured returning zero for 133 of 191 real queries.
    # Relying on the default made this test silently change meaning.
    ctx.input.match_mode = "all"
    out = RetrieveStage(adapter, "catalog_test_v1").run(ctx)
    assert adapter.modes == ["all"]
    assert out.output.results.total == 0
