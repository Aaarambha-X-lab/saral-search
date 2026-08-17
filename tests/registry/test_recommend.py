"""The facet recommender, and the sentence that has to agree with it.

Auto-faceting exists elsewhere as a black box: a merchandiser asking "why is
Material showing and Finish not?" gets no answer. The score is the easy half;
the explanation agreeing with the score is the differentiator.

Pure computation, so these are exact rather than approximate — the maths is the
thing being tested, not Solr.
"""

import pytest

from csearch.registry.recommend import (
    MAX_VALUES,
    explain,
    recommend_facets,
    score_facet,
)


def even(field: str, buckets: int, each: int) -> tuple:
    counts = [(f"v{i}", each) for i in range(buckets)]
    return score_facet(field, counts, buckets * each), buckets * each


# ---------- coverage ----------

def test_an_attribute_almost_nothing_carries_is_not_recommended():
    """A facet that applies to 4% of the set is noise in a panel slot."""
    s = score_facet("attr_s_rare", [("a", 20), ("b", 20)], total=1000)
    assert not s.recommended
    assert "too few" in explain(s, 1000)


def test_coverage_is_measured_against_the_WHOLE_set_not_the_covered_part():
    s = score_facet("attr_s_x", [("a", 250), ("b", 250)], total=1000)
    assert s.coverage == pytest.approx(0.5)


# ---------- cardinality ----------

def test_one_value_separates_nothing():
    s = score_facet("attr_s_same", [("only", 1000)], total=1000)
    assert not s.recommended
    assert "separates nothing" in explain(s, 1000)


def test_high_cardinality_picks_the_TYPE_and_does_not_disqualify():
    """🔴 The bug the original docstring records: an earlier version called a
    105-value brand facet "unusable" while the score still recommended it, so
    the number and the sentence disagreed -- the exact black-box failure this
    design exists to prevent."""
    counts = [(f"brand{i}", 20) for i in range(MAX_VALUES + 60)]
    s = score_facet("brand_exact", counts, total=sum(c for _, c in counts))
    assert s.recommended, "a large brand facet is normal in commerce"
    assert s.facet_kind == "searchable"
    assert "SEARCHABLE" in explain(s, 1000)


def test_the_explanation_never_contradicts_the_verdict():
    """The property that makes this not a black box. Every shape, checked."""
    cases = [
        ("tiny", [("a", 20), ("b", 20)], 1000),
        ("single", [("only", 1000)], 1000),
        ("lopsided", [("a", 950), ("b", 50)], 1000),
        ("even", [("a", 250), ("b", 250), ("c", 250), ("d", 250)], 1000),
        ("huge", [(f"v{i}", 20) for i in range(200)], 4000),
    ]
    for field, counts, total in cases:
        s = score_facet(field, counts, total)
        sentence = explain(s, total)
        rejecting = ("too few" in sentence or "separates nothing" in sentence
                     or "barely narrows" in sentence)
        assert rejecting is (not s.recommended), (
            f"{field}: score says recommended={s.recommended} and the sentence "
            f"says {sentence!r}"
        )


# ---------- redundancy, which is a CROSS-field property ----------

def test_two_fields_carrying_identical_data_are_not_both_recommended():
    """🔴 Measured on the real corpus: `brand_exact` and `attr_s_brand` are the
    same 2,000 brands on 100% of products, the feed having projected brand
    twice. Both scored well, so the screen recommended both -- advice that
    ships a panel with one refinement in it twice.

    Per-field scoring cannot see this by construction, which is why it is a
    gate here and not inside score_facet.
    """
    counts = {f"b{i}": 5 for i in range(20)}
    out = {s.field: s for s in recommend_facets(
        {"brand_exact": counts, "attr_s_brand": dict(counts)}, total=100)}

    assert out["brand_exact"].recommended
    assert not out["attr_s_brand"].recommended
    assert out["attr_s_brand"].duplicate_of == "brand_exact"


def test_the_surviving_twin_is_the_DECLARED_field_not_the_mirror():
    """The declared field is what the query layer already searches and boosts.
    Keeping the `attr_*` mirror instead would point a merchandiser at the copy."""
    counts = {"a": 50, "b": 50}
    out = {s.field: s for s in recommend_facets(
        {"attr_s_brand": counts, "brand_exact": dict(counts)}, total=100)}
    assert out["brand_exact"].recommended
    assert not out["attr_s_brand"].recommended


def test_which_twin_survives_does_not_depend_on_input_order():
    """Two `attr_*` mirrors with no declared field between them still have to
    resolve the same way every time, or the screen changes its advice on
    refresh."""
    counts = {"a": 50, "b": 50}
    forward = recommend_facets({"attr_s_x": counts, "attr_s_y": dict(counts)}, 100)
    reverse = recommend_facets({"attr_s_y": counts, "attr_s_x": dict(counts)}, 100)
    kept = lambda rs: {s.field for s in rs if s.recommended}  # noqa: E731
    assert kept(forward) == kept(reverse) == {"attr_s_x"}


def test_fields_that_merely_share_a_SHAPE_are_both_kept():
    """Redundancy is identical VALUES, not an identical histogram. Two 50/50
    splits over different vocabularies are two real distinctions."""
    out = {s.field: s for s in recommend_facets(
        {"attr_s_colour": {"red": 50, "blue": 50},
         "attr_s_size": {"S": 50, "M": 50}}, total=100)}
    assert out["attr_s_colour"].recommended
    assert out["attr_s_size"].recommended


def test_the_duplicate_sentence_NAMES_the_twin():
    """"This is redundant" is not actionable without saying redundant with
    what."""
    counts = {"a": 50, "b": 50}
    out = {s.field: s for s in recommend_facets(
        {"brand_exact": counts, "attr_s_brand": dict(counts)}, total=100)}
    sentence = explain(out["attr_s_brand"], 100)
    assert "brand_exact" in sentence


def test_the_duplicate_verdict_and_its_sentence_agree():
    """The same invariant as every other gate: a rejected field must read as
    rejected. A new gate whose sentence sounds like a recommendation is exactly
    the black box this module exists to avoid."""
    counts = {"a": 50, "b": 50}
    for s in recommend_facets({"brand_exact": counts,
                               "attr_s_brand": dict(counts)}, total=100):
        rejected = "identical to" in explain(s, 100)
        assert rejected is (not s.recommended)


# ---------- balance ----------

def test_a_lopsided_attribute_is_not_recommended():
    """One value holding 95% is nearly useless: refining barely narrows."""
    s = score_facet("attr_s_lop", [("common", 950), ("rare", 50)], total=1000)
    assert "barely narrows" in explain(s, 1000)


def test_an_even_split_beats_a_lopsided_one_at_the_same_coverage():
    balanced, _ = even("attr_s_even", 4, 250)
    lop = score_facet("attr_s_lop", [("a", 970), ("b", 10), ("c", 10), ("d", 10)],
                      total=1000)
    assert balanced.score > lop.score


# ---------- selectivity ----------

def test_selectivity_measures_what_the_median_refinement_removes():
    s, total = even("attr_s_four", 4, 250)
    assert s.selectivity == pytest.approx(0.75)


def test_a_more_selective_attribute_scores_higher():
    few, _ = even("attr_s_two", 2, 500)
    many, _ = even("attr_s_ten", 10, 100)
    assert many.score > few.score


# ---------- the explanation itself ----------

def test_a_recommendation_states_its_numbers():
    """"Recommended" with no figures is the black box with better manners."""
    s, total = even("attr_s_material", 6, 100)
    sentence = explain(s, total)
    assert "%" in sentence and "6 values" in sentence


def test_an_empty_attribute_scores_zero_rather_than_raising():
    s = score_facet("attr_s_none", [], total=1000)
    assert s.score == 0.0
    assert not s.recommended
