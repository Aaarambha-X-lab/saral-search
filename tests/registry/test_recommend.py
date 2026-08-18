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
    counts = {f"v{i}": 50 for i in range(8)}
    out = {s.field: s for s in recommend_facets(
        {"attr_s_brand": counts, "brand_exact": dict(counts)}, total=100)}
    assert out["brand_exact"].recommended
    assert not out["attr_s_brand"].recommended


def test_which_twin_survives_does_not_depend_on_input_order():
    """Two `attr_*` mirrors with no declared field between them still have to
    resolve the same way every time, or the screen changes its advice on
    refresh."""
    counts = {f"v{i}": 50 for i in range(8)}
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
    counts = {f"v{i}": 50 for i in range(8)}
    out = {s.field: s for s in recommend_facets(
        {"brand_exact": counts, "attr_s_brand": dict(counts)}, total=100)}
    sentence = explain(out["attr_s_brand"], 100)
    assert "brand_exact" in sentence


def test_the_duplicate_verdict_and_its_sentence_agree():
    """The same invariant as every other gate: a rejected field must read as
    rejected. A new gate whose sentence sounds like a recommendation is exactly
    the black box this module exists to avoid."""
    counts = {f"v{i}": 50 for i in range(8)}
    for s in recommend_facets({"brand_exact": counts,
                               "attr_s_brand": dict(counts)}, total=100):
        rejected = "same distinction as" in explain(s, 100)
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


# ---------- coverage must not be derived from TRUNCATED facet counts ----------

def test_coverage_comes_from_the_document_count_not_the_facet_sum():
    """🔴 Measured on 400,000 real products: `brand_exact` is on 96% of the
    catalogue and the recommender read it as 25%, because it summed the top
    1,000 facet values and divided by the corpus.

    Coverage is the PRIMARY gate, so understating it by seventy points rejects
    the best facets a catalogue has -- with a confident sentence attached
    saying too few products carry them.
    """
    # 1,000 values returned out of a field that is really on 96,000 of 100,000.
    truncated = [(f"brand{i}", 25) for i in range(1000)]      # sums to 25,000

    naive = score_facet("brand_exact", truncated, total=100_000)
    assert naive.coverage == pytest.approx(0.25)              # the bug

    corrected = score_facet("brand_exact", truncated, total=100_000,
                            doc_count=96_000)
    assert corrected.coverage == pytest.approx(0.96)
    assert corrected.score > naive.score, "the better facet must score higher"


def test_a_truncated_field_is_not_rejected_for_coverage_it_actually_has():
    """The consequence, stated as a behaviour: a field on 96% of products is
    recommended, not rejected as sparse."""
    truncated = [(f"v{i}", 5) for i in range(1000)]           # sums to 5%
    s = score_facet("attr_s_brand", truncated, total=100_000, doc_count=96_000)
    assert s.rejected_because != "coverage"


def test_balance_still_uses_the_DISTRIBUTION_in_hand():
    """Coverage and balance answer different questions, so they take different
    denominators. Balance describes the values actually observed; feeding it the
    field's document count would make every truncated field look lopsided."""
    even = [("a", 50), ("b", 50)]
    with_docs = score_facet("f", even, total=1000, doc_count=900)
    without = score_facet("f", even, total=1000)
    assert with_docs.balance == without.balance == pytest.approx(1.0)
    assert with_docs.coverage != without.coverage


def test_doc_counts_flow_through_recommend_facets():
    """The entry point both callers use has to carry it, or the fix exists and
    nothing reaches it."""
    counts = {"brand_exact": {f"b{i}": 25 for i in range(1000)}}
    out = {s.field: s for s in recommend_facets(counts, total=100_000,
                                                docs_by_field={"brand_exact": 96_000})}
    assert out["brand_exact"].coverage == pytest.approx(0.96)


def test_NEAR_duplicates_are_caught_not_just_exact_ones():
    """🔴 The gate existed, was tested, and did nothing on the only case it was
    written for.

    Requiring exact distribution equality passed on a fixture built identical
    and could never fire on real data. Measured on 400,000 products:
    `brand_exact` and `attr_s_brand` differ by 188 documents in 383,000 (0.05%)
    and agree on 987 of 999 shared counts. 99.8% the same; 0% detected.

    Reproduced here: same vocabulary bar two values, counts off by one.
    """
    a = {f"b{i}": 25 for i in range(1000)}
    b = {f"b{i}": 25 for i in range(1000)}
    b["b0"] = 26                      # a count that drifted
    del b["b999"]                     # a value one field has and the other lacks
    b["b1000"] = 25

    out = {s.field: s for s in recommend_facets(
        {"brand_exact": a, "attr_s_brand": b}, total=100_000,
        docs_by_field={"brand_exact": 25_000, "attr_s_brand": 25_010})}

    assert out["brand_exact"].recommended
    assert not out["attr_s_brand"].recommended
    assert out["attr_s_brand"].duplicate_of == "brand_exact"


def test_fields_on_similar_numbers_of_products_are_NOT_merged_by_size_alone():
    """Both conditions are required. Two fields of similar popularity with
    different vocabularies are two real distinctions -- merging them would
    delete a facet a merchandiser needs."""
    colour = {f"colour{i}": 25 for i in range(1000)}
    size_ = {f"size{i}": 25 for i in range(1000)}
    out = {s.field: s for s in recommend_facets(
        {"attr_s_colour": colour, "attr_s_size": size_}, total=100_000,
        docs_by_field={"attr_s_colour": 25_000, "attr_s_size": 25_000})}
    assert out["attr_s_colour"].recommended
    assert out["attr_s_size"].recommended


def test_fields_sharing_a_vocabulary_but_not_the_CATALOGUE_are_not_merged():
    """The other half. `colour` on 95% of products and `accent_colour` on 3%
    draw from the same vocabulary and are not the same facet."""
    vocab = {f"c{i}": 25 for i in range(1000)}
    out = {s.field: s for s in recommend_facets(
        {"attr_s_colour": dict(vocab), "attr_s_accent_colour": dict(vocab)},
        total=100_000,
        docs_by_field={"attr_s_colour": 95_000, "attr_s_accent_colour": 3_000})}
    assert out["attr_s_colour"].recommended
    assert out["attr_s_accent_colour"].duplicate_of is None


def test_two_yes_no_attributes_are_not_the_same_distinction():
    """🔴 A false positive seen on the real corpus: `dual-sided_printing` and
    `batteries_required` were grouped as one facet because each holds the single
    value "No" on a similar number of products.

    Below a handful of distinct values, agreement is coincidence -- real
    catalogues are full of yes/no attributes -- and telling a merchandiser two
    unrelated attributes are the same thing is worse than saying nothing.
    """
    out = {s.field: s for s in recommend_facets(
        {"attr_s_dual_sided": {"No": 500},
         "attr_s_batteries_required": {"No": 500}}, total=100_000,
        docs_by_field={"attr_s_dual_sided": 500,
                       "attr_s_batteries_required": 500})}
    assert out["attr_s_dual_sided"].duplicate_of is None
    assert out["attr_s_batteries_required"].duplicate_of is None


def test_the_duplicate_sentence_does_not_claim_more_than_was_measured():
    """Detection is a 95% similarity, so the sentence must not say "identical".
    A gate whose wording overstates its own evidence is the black box wearing
    better manners."""
    a = {f"v{i}": 10 for i in range(50)}
    b = dict(a)
    b["v0"] = 11
    out = {s.field: s for s in recommend_facets(
        {"brand_exact": a, "attr_s_brand": b}, total=1000,
        docs_by_field={"brand_exact": 500, "attr_s_brand": 501})}
    sentence = explain(out["attr_s_brand"], 1000)
    assert "identical" not in sentence
    assert "brand_exact" in sentence
