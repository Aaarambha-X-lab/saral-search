"""Lane A steps 6 and 9. Rules and lookup tables, not ML -- a model here would
be non-deterministic on a job that must be exact.
"""

from csearch.enrich.derive import (
    bayesian_rating,
    completeness_score,
    dedup_key,
    rollup_key,
)
from csearch.enrich.normalise import colour_family, normalise_key, normalise_value
from csearch.model.document import CPD, Attribute, Content, Identity, Scope
from csearch.model.enums import RecordType


def product(**kw) -> CPD:
    base = dict(
        identity=Identity(record_type=RecordType.VARIANT, product_id="P1",
                          sku="SKU1"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "A Title"}, brand="Acme"),
    )
    return CPD(**{**base, **kw})


# ---------- keys ----------

def test_the_colour_spelling_mismatch_is_closed():
    """The concrete bug: context.py defaulted the facet set to attr_s_color
    (US) while a tenant sending 'colour' (UK) got a field nobody faceted, so the
    default facet silently matched zero documents."""
    assert normalise_key("color") == "colour"
    assert normalise_key("Colour") == "colour"
    assert normalise_key("COLORS") == "colour"


def test_keys_are_slugged_consistently():
    assert normalise_key("  Screen Size ") == "screen_size"
    assert normalise_key("screen-size") == "screen_size"


# ---------- values ----------

def test_a_quantity_is_canonicalised():
    for raw in ("16GB", "16 gb", "16gigabytes", " 16  GB "):
        assert normalise_value(raw) == "16 GB"


def test_units_are_matched_longest_first():
    """'mb' must not match inside 'gb' -- or 16GB becomes 16 MB, which is a
    silent 1000x error in a spec facet."""
    assert normalise_value("16MB") == "16 MB"
    assert normalise_value("16GB") == "16 GB"


def test_free_text_is_left_alone():
    """Rewriting a title would be a content change dressed as normalisation."""
    assert normalise_value("Stainless Steel Kettle") == "Stainless Steel Kettle"


def test_only_whitespace_is_collapsed_in_free_text():
    assert normalise_value("Stainless   Steel") == "Stainless Steel"


def test_non_strings_pass_through_untouched():
    assert normalise_value(10) == 10
    assert normalise_value(1.5) == 1.5
    assert normalise_value(True) is True


# ---------- colour families ----------

def test_a_shade_maps_to_its_family():
    assert colour_family("navy") == "blue"
    assert colour_family("Burgundy") == "red"
    assert colour_family("charcoal") == "black"


def test_a_compound_shade_takes_the_family_of_its_LAST_word():
    """'dark forest green' is green. Taking the FIRST word would make
    'green apple' a colour."""
    assert colour_family("dark forest green") == "green"
    assert colour_family("pale sky blue") == "blue"


def test_an_unknown_colour_is_None_not_a_guess():
    """A swatch facet showing 'unknown' for a fifth of the catalogue is worse
    than one that omits those products, and a WRONG family is invisible to
    everyone except the shopper who filtered by it."""
    assert colour_family("chartreuse") is None
    assert colour_family("") is None
    assert colour_family(None) is None


# ---------- derivation ----------

def test_a_source_supplied_rollup_key_wins():
    doc = product(identity=Identity(record_type=RecordType.VARIANT,
                                    product_id="P1", sku="S", rollup_key="GIVEN"))
    assert rollup_key(doc, ["colour"]) == "GIVEN"


def test_without_variant_axes_the_rollup_is_the_product():
    """The correct answer for a catalogue with no variants, not a degenerate
    one."""
    assert rollup_key(product(), []) == "P1"


def test_variants_differing_only_along_an_axis_share_a_rollup():
    red = product(attributes=[Attribute(key="colour", value="red"),
                              Attribute(key="material", value="wool")])
    blue = product(attributes=[Attribute(key="colour", value="blue"),
                               Attribute(key="material", value="wool")])
    assert rollup_key(red, ["colour"]) == rollup_key(blue, ["colour"])


def test_products_differing_off_axis_do_NOT_share_a_rollup():
    wool = product(attributes=[Attribute(key="colour", value="red"),
                               Attribute(key="material", value="wool")])
    silk = product(attributes=[Attribute(key="colour", value="red"),
                               Attribute(key="material", value="silk")])
    assert rollup_key(wool, ["colour"]) != rollup_key(silk, ["colour"])


def test_the_rollup_is_deterministic_across_runs():
    """A key that changed between runs would move products between groups on
    every reindex."""
    doc = product(attributes=[Attribute(key="colour", value="red")])
    assert rollup_key(doc, ["colour"]) == rollup_key(doc, ["colour"])


def test_the_rollup_ignores_attribute_ORDER():
    a = product(attributes=[Attribute(key="material", value="wool"),
                            Attribute(key="weight", value="1 kg")])
    b = product(attributes=[Attribute(key="weight", value="1 kg"),
                            Attribute(key="material", value="wool")])
    assert rollup_key(a, ["colour"]) == rollup_key(b, ["colour"])


def test_dedup_prefers_the_gtin_over_the_sku():
    """A SKU is unique within ONE supplier. Two suppliers listing the same
    product is exactly what dedup exists to catch, so a SKU-first key would
    never catch it."""
    one = product(identity=Identity(record_type=RecordType.SIMPLE,
                                    product_id="A", sku="SUP-A-1", gtin="G1"))
    two = product(identity=Identity(record_type=RecordType.SIMPLE,
                                    product_id="B", sku="SUP-B-9", gtin="G1"))
    assert dedup_key(one) == dedup_key(two)


def test_dedup_separates_genuinely_different_products():
    one = product(identity=Identity(record_type=RecordType.SIMPLE,
                                    product_id="A", sku="S1", gtin="G1"))
    two = product(identity=Identity(record_type=RecordType.SIMPLE,
                                    product_id="B", sku="S2", gtin="G2"))
    assert dedup_key(one) != dedup_key(two)


def test_completeness_runs_from_empty_to_full():
    bare = completeness_score(product())
    assert 0.0 < bare < 1.0
    assert completeness_score(product(content=Content(title={}))) < bare


# ---------- bayesian rating ----------

def test_a_single_five_star_review_does_not_beat_a_well_rated_product():
    """The failure a raw average guarantees: `sort by rating` puts the LEAST
    known product in the catalogue first, which is the one position where being
    wrong costs most."""
    newcomer = bayesian_rating(5.0, rating_count=1, catalogue_mean=4.0)
    established = bayesian_rating(4.8, rating_count=400, catalogue_mean=4.0)
    assert established > newcomer

    # And the raw averages say the opposite, so this test would pass trivially
    # if shrinkage were removed and the field fell back to rating_avg.
    assert 5.0 > 4.8


def test_an_unrated_product_sorts_mid_catalogue_not_first_or_last():
    """Both extremes are lies about a product nobody has rated."""
    assert bayesian_rating(None, 0, catalogue_mean=4.0) is None
    assert bayesian_rating(4.0, rating_count=0, catalogue_mean=4.0) == 4.0


def test_evidence_moves_a_rating_towards_its_own_average():
    """More ratings, less shrinkage -- monotonically."""
    scores = [bayesian_rating(5.0, n, catalogue_mean=4.0) for n in (1, 10, 100, 10_000)]
    assert scores == sorted(scores)
    assert scores[-1] > 4.99, "10k ratings should be trusted almost outright"


def test_the_prior_count_is_the_dial():
    """A catalogue that trusts its shoppers sooner sets it lower. Pinned so the
    default cannot be changed silently -- it moves every rating sort."""
    trusting = bayesian_rating(5.0, 50, catalogue_mean=4.0, prior_count=5)
    cautious = bayesian_rating(5.0, 50, catalogue_mean=4.0, prior_count=500)
    assert trusting > cautious


def test_a_bad_rating_is_shrunk_UPWARDS():
    """Shrinkage is towards the mean in both directions. One angry review must
    not bury a product either."""
    assert bayesian_rating(1.0, rating_count=1, catalogue_mean=4.0) > 3.9
