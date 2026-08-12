import pytest

from csearch.model.plan import Fusion, Hit, ResultSet
from csearch.query.fusion import fuse


def _rs(*pairs) -> ResultSet:
    return ResultSet(hits=[Hit(doc_id=d, score=s) for d, s in pairs], total=len(pairs))


def test_rrf_ranks_a_document_found_by_both_branches_first():
    """RRF's whole point: agreement beats a single strong score."""
    lexical = _rs(("A", 10.0), ("B", 9.0))
    vector = _rs(("B", 0.9), ("C", 0.8))
    fused = fuse(lexical, vector, Fusion(mode="rrf"))
    assert fused.hits[0].doc_id == "B"


def test_rrf_ignores_raw_score_scale():
    """Lexical scores are unbounded, cosine is 0-1. RRF uses ranks, so a
    1000x difference in scale must not change the outcome."""
    small = _rs(("A", 0.001), ("B", 0.0005))
    large = _rs(("A", 1000.0), ("B", 500.0))
    a = fuse(small, _rs(("B", 0.9)), Fusion(mode="rrf"))
    b = fuse(large, _rs(("B", 0.9)), Fusion(mode="rrf"))
    assert [h.doc_id for h in a.hits] == [h.doc_id for h in b.hits]


def test_weighted_respects_the_configured_weights():
    fused = fuse(_rs(("A", 1.0)), _rs(("B", 1.0)),
                 Fusion(mode="weighted", lexical=1.0, vector=0.1))
    assert fused.hits[0].doc_id == "A"


def test_weighted_flips_when_the_vector_is_weighted_higher():
    fused = fuse(_rs(("A", 1.0)), _rs(("B", 1.0)),
                 Fusion(mode="weighted", lexical=0.1, vector=1.0))
    assert fused.hits[0].doc_id == "B"


def test_total_is_the_union_not_the_sum():
    """B appears in both branches. Adding totals would double-count it and
    report 4 results for a 3-document union."""
    fused = fuse(_rs(("A", 1.0), ("B", 1.0)), _rs(("B", 1.0), ("C", 1.0)), Fusion())
    assert fused.total == 3


def test_an_empty_branch_degrades_to_the_other():
    fused = fuse(_rs(("A", 1.0)), ResultSet(), Fusion(mode="rrf"))
    assert [h.doc_id for h in fused.hits] == ["A"]


def test_facets_come_from_the_lexical_branch_only():
    """Spec 3.5: the lexical query owns the match domain, so its facet counts
    are the correct ones. Merging vector-branch facets would report counts for
    a set the user never asked for."""
    lexical = _rs(("A", 1.0))
    lexical.facets = {"brand_exact": {"Nike": 1}}
    vector = _rs(("B", 1.0))
    vector.facets = {"brand_exact": {"Asics": 99}}
    assert fuse(lexical, vector, Fusion()).facets == {"brand_exact": {"Nike": 1}}


def test_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        fuse(_rs(("A", 1.0)), _rs(("B", 1.0)), Fusion.model_construct(mode="vibes"))
