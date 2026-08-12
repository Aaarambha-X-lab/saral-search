from csearch.model.context import QueryContext
from csearch.query.runner import PipelineRunner, Stage


class AppendStage:
    def __init__(self, name: str) -> None:
        self.name = name

    def run(self, ctx: QueryContext) -> QueryContext:
        ctx.derived.corrected = (ctx.derived.corrected or "") + self.name
        return ctx


class BoomStage:
    name = "boom"

    def run(self, ctx: QueryContext) -> QueryContext:
        raise RuntimeError("stage exploded")


def _ctx() -> QueryContext:
    return QueryContext.new(raw="shoes", tenant_id="acme", site_id="US", locale="en-US")


def test_stages_run_in_order():
    runner = PipelineRunner([AppendStage("a"), AppendStage("b"), AppendStage("c")])
    assert runner.run(_ctx()).derived.corrected == "abc"


def test_pipeline_is_configuration_not_code():
    """Reordering stages requires no code change — this enables degraded mode."""
    runner = PipelineRunner([AppendStage("c"), AppendStage("a")])
    assert runner.run(_ctx()).derived.corrected == "ca"


def test_diagnostics_record_every_stage():
    runner = PipelineRunner([AppendStage("a"), AppendStage("b")])
    ctx = runner.run(_ctx())
    assert [s["name"] for s in ctx.diag.stages] == ["a", "b"]
    assert all("ms" in s for s in ctx.diag.stages)


def test_a_failing_stage_is_recorded_and_does_not_abort_the_pipeline():
    runner = PipelineRunner([AppendStage("a"), BoomStage(), AppendStage("b")])
    ctx = runner.run(_ctx())
    assert ctx.derived.corrected == "ab"
    boom = next(s for s in ctx.diag.stages if s["name"] == "boom")
    assert "stage exploded" in boom["error"]


def test_stage_protocol_is_satisfied_by_duck_typing():
    stage: Stage = AppendStage("a")
    assert stage.name == "a"
