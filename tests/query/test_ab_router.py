from csearch.model.context import QueryContext
from csearch.query.ab_router import Experiment, ExperimentRouter, Variant, hash_bucket
from csearch.query.runner import PipelineRunner


class StubStage:
    def __init__(self, tag: str) -> None:
        self.name = tag
        self.tag = tag

    def run(self, ctx: QueryContext) -> QueryContext:
        ctx.diag.notes["stage_executed"] = self.tag
        return ctx


def test_hash_bucket_is_deterministic():
    b1 = hash_bucket("user_12345", salt="exp_test")
    b2 = hash_bucket("user_12345", salt="exp_test")
    assert b1 == b2
    assert 0 <= b1 < 100


def test_hash_bucket_distribution_is_balanced():
    counts = {0: 0, 1: 0}
    # 50/50 split across 10,000 users
    for i in range(10_000):
        b = hash_bucket(f"user_{i}", salt="exp_split")
        variant_idx = 0 if b < 50 else 1
        counts[variant_idx] += 1

    # Ratio should be within 48% to 52%
    assert 4800 <= counts[0] <= 5200
    assert 4800 <= counts[1] <= 5200


def test_router_selects_and_executes_variant():
    control_pipe = PipelineRunner([StubStage("control_stage")])
    treatment_pipe = PipelineRunner([StubStage("treatment_stage")])

    exp = Experiment(
        experiment_id="exp_relevance_v1",
        salt="salt_abc",
        variants=[
            Variant(name="control", pipeline=control_pipe, traffic_pct=50),
            Variant(name="treatment", pipeline=treatment_pipe, traffic_pct=50),
        ],
    )
    router = ExperimentRouter(experiment=exp)

    ctx_a = QueryContext.new("shoes", "acme", "US", "en-US")
    ctx_out_a = router.run(ctx_a, session_id="sess_treatment_user_9999")

    assert "experiment_id" in ctx_out_a.diag.notes
    assert ctx_out_a.diag.notes["experiment_id"] == "exp_relevance_v1"
    variant_name = ctx_out_a.diag.notes["experiment_variant"]
    assert variant_name in ["control", "treatment"]
    assert ctx_out_a.diag.notes["stage_executed"] == f"{variant_name}_stage"


def test_router_falls_back_when_experiment_inactive():
    default_pipe = PipelineRunner([StubStage("default_stage")])
    treatment_pipe = PipelineRunner([StubStage("treatment_stage")])

    exp = Experiment(
        experiment_id="exp_relevance_v1",
        active=False,
        variants=[Variant(name="treatment", pipeline=treatment_pipe, traffic_pct=100)],
    )
    router = ExperimentRouter(experiment=exp, default_pipeline=default_pipe)

    ctx = QueryContext.new("shoes", "acme", "US", "en-US")
    ctx_out = router.run(ctx, session_id="sess_123")

    assert "experiment_id" not in ctx_out.diag.notes
    assert ctx_out.diag.notes["stage_executed"] == "default_stage"
