"""Reranking reorders the pool, and must not overrule a merchandiser."""


from csearch.model.context import QueryContext
from csearch.model.plan import Hit, ResultSet, RetrievalPlan
from csearch.query.stages.rerank import RerankStage


class FakeReranker:
    """Scores by a lookup, so a test states the intended ORDER directly.

    Not a mock of the ONNX session: the real model's scores are not something a
    test can assert on, and what matters here is what the stage DOES with
    scores, not what the model produces.
    """

    def __init__(self, scores: dict[str, float]) -> None:
        self._scores = scores
        self.calls: list[list[str]] = []

    def score(self, query: str, documents: list[str]) -> list[float]:
        self.calls.append(documents)
        return [self._scores.get(d, 0.0) for d in documents]


def _ctx(hits, rerank=True, elevate=None):
    ctx = QueryContext.new(raw="fan", tenant_id="acme", site_id="US", locale="en-US")
    ctx.input.rerank = rerank
    ctx.plan = RetrievalPlan()
    if elevate:
        ctx.plan.elevate_ids.extend(elevate)
    ctx.output.results = ResultSet(
        hits=[Hit(doc_id=d, score=1.0, fields={"title_en": d}) for d in hits],
        total=len(hits) + 500,  # a real pool is a page of a larger match set
    )
    return ctx


def _order(ctx):
    return [h.doc_id for h in ctx.output.results.hits]


def test_the_pool_is_reordered_by_score():
    ctx = _ctx(["a", "b", "c"])
    RerankStage(FakeReranker({"a": 0.1, "b": 0.9, "c": 0.5})).run(ctx)
    assert _order(ctx) == ["b", "c", "a"]


def test_reranking_NEVER_changes_the_match_count():
    """It reorders what was found; it does not change what was found. `total`
    drives pagination and the result count a shopper reads."""
    ctx = _ctx(["a", "b", "c"])
    before = ctx.output.results.total
    RerankStage(FakeReranker({"a": 0.1, "b": 0.9, "c": 0.5})).run(ctx)
    assert ctx.output.results.total == before
    assert len(ctx.output.results.hits) == 3


def test_a_PINNED_document_is_not_moved():
    """A pin is a merchandiser's explicit instruction. A model that reordered it
    would silently overrule a human, and the merchandiser would see their pin
    "not working" with nothing in any log to explain it.
    """
    ctx = _ctx(["a", "b", "c"], elevate=["c"])
    # The model would rank c LAST if it were allowed to.
    RerankStage(FakeReranker({"a": 0.5, "b": 0.9, "c": 0.01})).run(ctx)
    assert _order(ctx)[0] == "c", "the reranker moved a pinned document"
    assert _order(ctx) == ["c", "b", "a"]


def test_a_pinned_document_is_not_even_SCORED():
    """Scoring it would cost inference for a result that cannot change."""
    reranker = FakeReranker({"a": 0.5, "b": 0.9})
    RerankStage(reranker).run(_ctx(["a", "b", "c"], elevate=["c"]))
    assert "c" not in reranker.calls[0]


def test_only_the_top_DEPTH_is_scored():
    """Cost is linear in pool depth, so depth is a latency dial."""
    reranker = FakeReranker({})
    RerankStage(reranker, depth=2).run(_ctx(["a", "b", "c", "d"]))
    assert reranker.calls[0] == ["a", "b"]


def test_documents_below_the_depth_keep_their_fusion_order():
    ctx = _ctx(["a", "b", "c", "d"])
    RerankStage(FakeReranker({"a": 0.1, "b": 0.9}), depth=2).run(ctx)
    assert _order(ctx) == ["b", "a", "c", "d"]


def test_it_does_nothing_when_the_request_did_not_ASK_for_it():
    """Off by default: +0.035 nDCG for ~9x the latency is a deployment's choice
    to make, not ours."""
    reranker = FakeReranker({"a": 0.1, "b": 0.9})
    ctx = _ctx(["a", "b"], rerank=False)
    RerankStage(reranker).run(ctx)
    assert _order(ctx) == ["a", "b"]
    assert reranker.calls == []


def test_it_does_nothing_without_a_model():
    ctx = _ctx(["a", "b"])
    RerankStage(None).run(ctx)
    assert _order(ctx) == ["a", "b"]


def test_a_single_hit_is_not_scored():
    reranker = FakeReranker({})
    RerankStage(reranker).run(_ctx(["only"]))
    assert reranker.calls == []


def test_a_MODEL_FAILURE_degrades_to_the_fusion_order_and_SAYS_SO():
    """A model that cannot load is a capability problem, not a reason for a
    shopper to see an error -- but it must not degrade silently either."""

    class Broken:
        def score(self, query, documents):
            raise RuntimeError("onnx session is dead")

    ctx = _ctx(["a", "b", "c"])
    RerankStage(Broken()).run(ctx)
    assert _order(ctx) == ["a", "b", "c"]
    assert "onnx session is dead" in ctx.diag.notes["rerank_error"]


def test_diag_records_what_was_done():
    """Depth 2 against a 3-document pool, so the pool is NOT shallow and the
    note carries exactly these keys -- an exact assertion stays meaningful."""
    ctx = _ctx(["a", "b", "c"], elevate=["a"])
    RerankStage(FakeReranker({"b": 0.9, "c": 0.1}), depth=2).run(ctx)
    assert ctx.diag.notes["rerank"] == {"depth": 2, "scored": 2, "pinned_preserved": 1}


def test_a_hit_with_NO_TITLE_does_not_silently_become_an_empty_string():
    """A pool whose titles are missing would rerank empty strings, producing an
    arbitrary order that looks like a working reranker."""
    ctx = _ctx(["a", "b"])
    ctx.output.results.hits[0].fields = {}
    ctx.output.results.hits[0].fields["display_min_s"] = '{"title": "recovered"}'
    reranker = FakeReranker({"recovered": 0.9, "b": 0.1})
    RerankStage(reranker).run(ctx)
    assert "recovered" in reranker.calls[0]
    assert _order(ctx) == ["a", "b"]


def test_a_pool_SHALLOWER_than_the_depth_says_so_in_diag():
    """The pool IS `rows` -- this stage reorders what retrieval returned and
    cannot fetch more. Asking for 10 rows with depth 25 quietly buys less than
    the +0.035 the measurement promised, because reranking 10 documents cannot
    pull a better one up from rank 18.

    Under-delivering a ranking feature while reporting success is the failure
    this codebase keeps paying for, so it is stated rather than left implied.
    """
    ctx = _ctx(["a", "b", "c"])
    RerankStage(FakeReranker({}), depth=25).run(ctx)
    assert "shallow_pool" in ctx.diag.notes["rerank"]
    assert "more rows" in ctx.diag.notes["rerank"]["shallow_pool"]


def test_a_pool_AT_the_depth_does_not_warn():
    ctx = _ctx([str(i) for i in range(30)])
    RerankStage(FakeReranker({}), depth=25).run(ctx)
    assert "shallow_pool" not in ctx.diag.notes["rerank"]
