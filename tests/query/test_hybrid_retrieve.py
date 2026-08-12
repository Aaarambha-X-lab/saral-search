"""The sort stack and semantic ranking must be usable TOGETHER.

Spec 3.5 measured that Solr resolves rq={!rerank} + sort by keeping the rerank
and silently discarding the sort. Phase 1b turned that into a hard refusal;
this is the path that makes the refusal unnecessary: run the two branches
separately and fuse in the application layer.
"""

import pytest

from csearch.model.context import QueryContext
from csearch.model.plan import (
    Filter,
    Fusion,
    Hit,
    LexicalStrategy,
    ResultSet,
    RetrievalPlan,
    SortClause,
    VectorStrategy,
)
from csearch.query.stages.retrieve import RetrieveStage


class _TwoBranchAdapter:
    """Records every plan it is handed so the test can prove BOTH branches ran."""

    def __init__(self) -> None:
        self.plans: list[RetrievalPlan] = []

    def query(self, plan, collection):
        self.plans.append(plan)
        has_vector = any(isinstance(s, VectorStrategy) for s in plan.strategies)
        if has_vector:
            return ResultSet(hits=[Hit(doc_id="V", score=0.9)], total=1)
        return ResultSet(
            hits=[Hit(doc_id="L", score=5.0)], total=1, facets={"brand_exact": {"Nike": 1}}
        )


def _ctx(vector: list[float] | None = None, sort_stack=None) -> QueryContext:
    ctx = QueryContext.new(raw="running", tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = "running"
    ctx.input.query_vector = vector or []
    ctx.input.sort_stack = sort_stack or []
    return ctx


def test_a_vector_alone_still_runs_one_branch():
    adapter = _TwoBranchAdapter()
    RetrieveStage(adapter, "c").run(_ctx())
    assert len(adapter.plans) == 1, "no vector supplied, so there is nothing to fuse"


def test_a_vector_triggers_two_branches_and_fuses_them():
    adapter = _TwoBranchAdapter()
    ctx = RetrieveStage(adapter, "c").run(_ctx(vector=[0.1] * 384))
    assert len(adapter.plans) == 2, "expected a lexical branch and a vector branch"
    assert {h.doc_id for h in ctx.output.results.hits} == {"L", "V"}
    assert ctx.diag.notes.get("fusion") == "rrf"


def test_neither_branch_carries_both_a_vector_and_a_sort_stack():
    """The whole point: each branch is individually legal for Solr."""
    adapter = _TwoBranchAdapter()
    RetrieveStage(adapter, "c").run(
        _ctx(vector=[0.1] * 384, sort_stack=[SortClause(module="static", field="rating_bayes_f")])
    )
    for plan in adapter.plans:
        has_vector = any(isinstance(s, VectorStrategy) for s in plan.strategies)
        assert not (has_vector and plan.sort_stack), (
            "a branch was built that Solr would answer by discarding the sort"
        )


def test_the_sort_stack_rides_the_lexical_branch():
    """Spec 3.5: the lexical query carries the Endeca sort stack and owns facets."""
    adapter = _TwoBranchAdapter()
    stack = [SortClause(module="static", field="rating_bayes_f")]
    RetrieveStage(adapter, "c").run(_ctx(vector=[0.1] * 384, sort_stack=stack))
    lexical = [
        p
        for p in adapter.plans
        if any(isinstance(s, LexicalStrategy) for s in p.strategies)
    ]
    assert len(lexical) == 1 and lexical[0].sort_stack == stack


def test_facets_survive_fusion_from_the_lexical_branch():
    adapter = _TwoBranchAdapter()
    ctx = RetrieveStage(adapter, "c").run(_ctx(vector=[0.1] * 384))
    assert ctx.output.results.facets == {"brand_exact": {"Nike": 1}}


def test_merchandising_intent_reaches_both_branches():
    """A pin must not be silently dropped by whichever branch wins fusion."""
    adapter = _TwoBranchAdapter()
    ctx = _ctx(vector=[0.1] * 384)
    ctx.plan = RetrievalPlan(elevate_ids=["PIN"], filters=[Filter(field="brand_exact", eq="Nike")])
    RetrieveStage(adapter, "c").run(ctx)
    for plan in adapter.plans:
        assert plan.elevate_ids == ["PIN"]
        assert any(f.field == "brand_exact" for f in plan.filters)


def test_fusion_mode_is_configurable_per_request():
    adapter = _TwoBranchAdapter()
    ctx = _ctx(vector=[0.1] * 384)
    ctx.input.fusion = Fusion(mode="weighted")
    out = RetrieveStage(adapter, "c").run(ctx)
    assert out.diag.notes.get("fusion") == "weighted"


@pytest.mark.live
def test_sort_stack_and_vector_together_no_longer_raise(solr_url):
    """The refusal existed because the two could not coexist. Now they can."""
    from csearch.index.solr import SolrAdapter

    adapter = SolrAdapter(solr_url)
    ctx = _ctx(
        vector=[0.1] * 384,
        sort_stack=[SortClause(module="static", field="rating_bayes_f")],
    )
    # Must not raise SortRerankConflictError -- the branches are built separately.
    RetrieveStage(adapter, "catalog_test_v1").run(ctx)
