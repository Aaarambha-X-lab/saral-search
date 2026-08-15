"""The vector branch must be tried BEFORE the lexical match is loosened.

Measured 2026-08-15 on the real index. `ventilador de techo` against the English
catalogue:

    loosen first (what the code did)   first ventilation fan at rank 26
    vector first  (what it does now)   first ventilation fan at rank 6

Loosening sends match_mode to `any`, which matches the Spanish preposition "de".
That word is in nearly every Spanish title in the corpus, so the loosened pass
returned 38 arbitrary products -- zipper kits, baking mats, a VR headset -- and
those carry fusion weight 1.0 against the vector branch's 0.4. They won.

So the ORDER of these two steps is the whole of cross-lingual retrieval working
or not working, and nothing about the code shape makes that obvious. Someone
tidying this method would naturally group the two lexical passes together and
silently undo it -- with every other test still green, because no other test has
both an empty strict pass AND a query vector.
"""

from csearch.index.adapter import ResultSet
from csearch.model.context import QueryContext
from csearch.model.plan import VectorStrategy
from csearch.query.stages.retrieve import RetrieveStage


class _Adapter:
    """Records each pass as ('vector', ...) or ('lexical', match_mode)."""

    def __init__(self, strict_total: int, vector_total: int) -> None:
        self.passes: list[tuple[str, str]] = []
        self._strict = strict_total
        self._vector = vector_total

    def query(self, plan, collection):
        if any(isinstance(s, VectorStrategy) for s in plan.strategies):
            self.passes.append(("vector", plan.match_mode))
            return ResultSet(hits=[], total=self._vector)
        self.passes.append(("lexical", plan.match_mode))
        return ResultSet(
            hits=[], total=self._strict if plan.match_mode == "all" else 38
        )


def _ctx(with_vector: bool) -> QueryContext:
    ctx = QueryContext.new(
        raw="ventilador de techo", tenant_id="acme", site_id="US", locale="en-US"
    )
    ctx.input.match_mode = "all_partial"
    if with_vector:
        # Full precision and roughly half negative, per trap #4 -- a toy vector
        # is not a vector.
        ctx.input.query_vector = [((i % 7) - 3) / 3.0 for i in range(384)]
    return ctx


def test_the_vector_branch_runs_before_the_lexical_match_is_loosened():
    adapter = _Adapter(strict_total=0, vector_total=50)
    out = RetrieveStage(adapter, "catalog_test_v1").run(_ctx(with_vector=True))

    kinds = [k for k, _ in adapter.passes]
    assert kinds[:2] == ["lexical", "vector"], (
        f"expected the strict lexical pass then the vector branch, got {adapter.passes}. "
        "If a loosened lexical pass runs before the vector branch, its weak matches "
        "outrank the vector results and cross-lingual retrieval stops working."
    )
    assert ("lexical", "any") not in adapter.passes, (
        "the match was loosened even though the vector branch had already found "
        "documents -- this is the exact regression that buried the fans at rank 26"
    )
    assert out.diag.notes.get("match_fallback") is None


def test_the_fallback_still_protects_against_a_genuinely_empty_result():
    """Trying the vector branch first must not cost us the zero-result guard.

    If BOTH branches come back empty there is nothing to show, and loosening is
    still the right move.
    """
    adapter = _Adapter(strict_total=0, vector_total=0)
    out = RetrieveStage(adapter, "catalog_test_v1").run(_ctx(with_vector=True))

    assert ("lexical", "any") in adapter.passes, (
        "both branches were empty, so the loosened pass must still run -- "
        "otherwise this change trades a ranking bug for a blank results page"
    )
    assert out.diag.notes.get("match_fallback") is True
    assert out.output.results.total > 0


def test_a_non_semantic_request_is_completely_unchanged():
    """Most deployments do not send a vector at all. Their behaviour must be
    exactly what it was before this reordering."""
    adapter = _Adapter(strict_total=0, vector_total=50)
    out = RetrieveStage(adapter, "catalog_test_v1").run(_ctx(with_vector=False))

    assert adapter.passes == [("lexical", "all"), ("lexical", "any")]
    assert out.diag.notes.get("match_fallback") is True
