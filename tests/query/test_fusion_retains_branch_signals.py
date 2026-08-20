"""Fusion must keep WHERE each document came from, not just where it landed.

Found while implementing Phase 0 of the behavioural tier: `fuse()` collapses the
lexical and vector branches into a single `score`, and the per-branch rank and
score are discarded. Nothing was wrong with that -- until LTR, whose entire
feature vector is those per-branch signals.

They cannot be recovered later. Re-running the search against a moved catalogue
gives different numbers, and re-embedding history is out of reach at 29.4
docs/s. So a document's branch provenance has to survive fusion from the day the
first impression is logged, or the first months of training data are unusable.

⚠️ This is a CORE change made for an OPTIONAL capability, which normally the
layering forbids. It is allowed because `Hit` is pure data in `model/` and the
fields are simply MORE TRUTH about the fusion that already happened -- `query/`
gains no knowledge of `events/`. If this ever grows into "fusion knows what LTR
wants", it has gone wrong.
"""

from csearch.model.plan import Fusion, Hit, ResultSet
from csearch.query.fusion import fuse


def _lexical() -> ResultSet:
    return ResultSet(
        hits=[
            Hit(doc_id="a", score=14.2, fields={"title": "A"}),
            Hit(doc_id="b", score=11.1, fields={"title": "B"}),
        ],
        total=2,
        facets={"brand": {"acme": 2}},
    )


def _vector() -> ResultSet:
    return ResultSet(
        hits=[
            Hit(doc_id="b", score=0.835, fields={"title": "B"}),
            Hit(doc_id="c", score=0.812, fields={"title": "C"}),
        ],
        total=2,
    )


def test_a_document_in_both_branches_keeps_both_scores_and_both_ranks():
    fused = fuse(_lexical(), _vector(), Fusion(mode="rrf"))
    b = next(h for h in fused.hits if h.doc_id == "b")

    assert b.lexical_score == 11.1
    assert b.lexical_rank == 2
    assert b.vector_score == 0.835
    assert b.vector_rank == 1


def test_a_document_from_only_one_branch_reports_None_for_the_other():
    """None, not 0.0. Zero is a real score and a real rank -- a document the
    vector branch scored 0.0 and one it never returned are different facts, and
    an LTR feature that conflates them teaches the model something false."""
    fused = fuse(_lexical(), _vector(), Fusion(mode="rrf"))

    a = next(h for h in fused.hits if h.doc_id == "a")
    assert a.lexical_score == 14.2
    assert a.lexical_rank == 1
    assert a.vector_score is None
    assert a.vector_rank is None

    c = next(h for h in fused.hits if h.doc_id == "c")
    assert c.lexical_score is None
    assert c.lexical_rank is None
    assert c.vector_score == 0.812
    assert c.vector_rank == 2


def test_the_fused_score_and_order_are_UNCHANGED_by_carrying_the_signals():
    """The regression that would matter most. Adding provenance must not move a
    single result -- if it does, every measured nDCG number is invalidated."""
    fused = fuse(_lexical(), _vector(), Fusion(mode="rrf"))

    # RRF is weight/(60 + rank), and the DEFAULT weights are lexical 1.0 and
    # vector 0.4 -- the vector branch is deliberately the junior partner. So:
    #   a  lexical rank 1            -> 1.0/61
    #   b  lexical rank 2, vec rank 1 -> 1.0/62 + 0.4/61
    #   c  vector rank 2              -> 0.4/62
    assert [h.doc_id for h in fused.hits] == ["b", "a", "c"]
    assert fused.hits[0].score == 1.0 / 62 + 0.4 / 61

    # `total` is a documented LOWER BOUND -- max(lexical.total, vector.total,
    # len(scores)) -- because the true union of two overlapping branches is
    # unknowable without a third query. Two branches of 2 that overlap on one
    # document give 3 distinct docs, so 3.
    assert fused.total == 3
    assert fused.facets == {"brand": {"acme": 2}}


def test_weighted_fusion_carries_the_signals_too():
    """The other fusion mode must not silently lack the features. A deployment
    on `weighted` would otherwise log impressions with half the vector empty and
    nobody would notice until training."""
    fused = fuse(_lexical(), _vector(), Fusion(mode="weighted"))
    b = next(h for h in fused.hits if h.doc_id == "b")
    assert b.lexical_score == 11.1
    assert b.vector_score == 0.835


def test_a_hit_that_never_went_through_fusion_has_no_branch_signals():
    """Lexical-only search does not call fuse() at all. Those hits must report
    None rather than inventing a rank, so an impression logged from a
    non-semantic deployment is honest about what it does not know."""
    plain = Hit(doc_id="x", score=1.0)
    assert plain.lexical_score is None
    assert plain.lexical_rank is None
    assert plain.vector_score is None
    assert plain.vector_rank is None



# ⚠️ The lexical-only path -- where fuse() never runs and RetrieveStage stamps
# `score` as the lexical score -- is NOT unit-tested here on purpose. A unit test
# would have to re-implement that loop to exercise it, and a test that
# re-implements its subject passes even when the subject is deleted. It is
# covered end to end, against real Solr, by
# tests/api/test_impression_capture.py::test_the_stored_impression_carries_the_LEXICAL_feature
