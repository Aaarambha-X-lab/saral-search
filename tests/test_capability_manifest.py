"""A field that stops reaching the index must fail the build, not go unnoticed.

Every hard-won finding in the 2026-08-15 review was the same defect: something
in the canonical document never reached Solr, so the feature could not be
searched, filtered or faceted -- and nothing anywhere said so. `collapse`,
`image_vector`, `is_variant_axis` and `bundle_components` were each found by
hand, one at a time, weeks apart.

This pins the list. Adding a field to the CPD and forgetting to map it fails
here. Deliberately dropping one means editing this list, which is a decision
someone has to make on purpose.

The check runs against the mapping only -- no Solr, no network -- so it is fast
and cannot skip.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from gen_capability_manifest import (  # noqa: E402
    _is_boolean,
    dropped_paths,
    fully_populated_cpd,
    leaf_paths,
    value_at,
)

from csearch.index.mapping import cpd_to_solr_doc  # noqa: E402

# Fields that are in the canonical document and deliberately do NOT reach Solr.
# Most are display-only or provenance. The interesting ones carry a reason.
KNOWN_UNINDEXED = {
    # -- display only, carried in display_min_s or fetched from Postgres -------
    "content.long_desc", "content.short_desc", "content.features",
    "content.manufacturer", "images[].url", "images[].role", "images[].alt_text",
    "prices[].currency", "meta.media_hash", "derived.completeness_score",
    "derived.auto_tags", "availability.lead_time_days",
    # -- alternate identifiers nobody searches by yet -------------------------
    "identity.upc", "identity.mpn", "identity.legacy_id",
    # -- superseded by the rules engine ---------------------------------------
    "merchandising.pinned_for_queries", "merchandising.buried_for_queries",
    # -- signals kept for future ranking work ---------------------------------
    "signals.purchases_30d", "signals.rating_avg",
    # -- see the notes below: each of these is a REAL capability gap ----------
    "prices[].list_price",
    "relationships.bundle_components", "relationships.parent_id",
    "relationships.children", "relationships.accessories",
    "relationships.substitutes", "relationships.replaced_by",
    "eligibility.state_restrictions", "scope.locale",
    # -- found 2026-08-15, when the fixture stopped reusing values. Every one
    #    of these was reported as reaching the index because some OTHER field
    #    carried the same value: "US" for country_of_origin (site_id), ["web"]
    #    for channel_visibility (scope.channel), 5 for inventory_by_location
    #    (inventory_total), 10 for rating_count (attr_i_size) and "Red" for the
    #    swatch (attr_s_colour). All five are real gaps.
    "availability.inventory_by_location",
    "eligibility.channel_visibility",
    "eligibility.country_of_origin",
    "signals.rating_count",
    "images[].variant_axis_value",
    # -- also found 2026-08-15: booleans were undecidable by value. The emitted
    #    document contains True (attr_b_boxed) AND False (exclude_from_search_b),
    #    so every boolean leaf matched one of them and looked indexed. These
    #    three are the attribute POLICY a merchandiser authors, and the mapper
    #    drops all of it -- the gap the attribute registry exists to close.
    #    Removing them from this list means the registry has landed.
    "attributes[].is_variant_axis",
    "attributes[].facetable",
    "attributes[].searchable",
    # -- and five more, invisible for a different reason: the fixture never set
    #    them, and dropped_paths() skips an unset value ("nothing was supplied,
    #    so nothing can be said"). Unmeasured is not the same as absent, and it
    #    reads the same in every report.
    "meta.enrichment", "meta.provenance",  # provenance, never searched
    "eligibility.embargo_until",           # a scheduling gate, unenforced
    # 🔴 These two are DECLARED IN THE SOLR SCHEMA (managed-schema.xml:64-65)
    #    and populated by NOTHING. Product-level scheduling looks supported at
    #    the model, the mapper and the schema, and does nothing at any of them.
    #    Same defect as nterms_i, which the schema comment already admits to.
    "scope.effective_from", "scope.effective_to",
}


def _dropped() -> set[str]:
    """Delegates to the generator's own function. This used to keep a second
    copy of the logic, which is a guard that can drift from the thing it
    guards."""
    doc = fully_populated_cpd()
    return dropped_paths(doc, cpd_to_solr_doc(doc))


def test_no_new_field_silently_stops_reaching_the_index():
    new = _dropped() - KNOWN_UNINDEXED
    assert not new, (
        f"these canonical-document fields no longer reach Solr: {sorted(new)}. "
        "A field that is in the model and not in the index cannot be searched, "
        "filtered or faceted, and nothing else in the codebase says so. Either "
        "map it, or add it to KNOWN_UNINDEXED with a reason."
    )


def test_the_known_list_does_not_rot():
    """A path listed as unindexed that now IS indexed means the list is stale,
    and a stale allow-list quietly stops protecting anything."""
    stale = KNOWN_UNINDEXED - _dropped()
    assert not stale, (
        f"these are listed as unindexed but now reach Solr: {sorted(stale)}. "
        "Remove them from KNOWN_UNINDEXED."
    )


def test_the_fields_search_actually_depends_on_are_all_emitted():
    """A guard on the guard. If the fixture or the mapping broke, the two tests
    above would pass with an empty diff and prove nothing."""
    emitted = cpd_to_solr_doc(fully_populated_cpd())
    for field in ("id", "tenant_id", "site_id", "entitlement_tokens", "title_en",
                  "rollup_key", "variant_id", "availability_s", "record_type"):
        assert field in emitted, f"{field} is required for search to work at all"


def test_the_fixture_gives_every_field_a_distinct_value():
    """Survival is decided by matching values, so two fields sharing a value
    make one of them undetectable.

    Five real drops hid this way. `eligibility.country_of_origin` was "US" and
    so was `scope.site_id`; `signals.rating_count` was 10 and so was the size
    attribute; `images[].variant_axis_value` was "Red" and so was the colour
    attribute. Each looked like it reached the index. None of them did.
    """
    doc = fully_populated_cpd()
    seen: dict[str, str] = {}
    clashes = []
    for path in leaf_paths(doc):
        value = value_at(doc, path)
        if value in (None, [], {}, ""):
            continue
        if path.split(".")[-1].replace("[]", "") in ("text_vector", "image_vector"):
            continue
        if _is_boolean(value):
            continue  # booleans cannot be unique -- decided by NAME instead
        for item in (value.values() if isinstance(value, dict)
                     else value if isinstance(value, list) else [value]):
            key = str(item)
            if key in seen and seen[key] != path:
                clashes.append(f"{seen[key]} and {path} both carry {key!r}")
            seen.setdefault(key, path)
    assert not clashes, (
        f"the fixture cannot discriminate between these fields: {sorted(clashes)}"
    )


def test_boolean_fields_are_decided_by_name_because_value_cannot_decide_them():
    """A bool carries no identifying information. This document emits both of
    them -- attr_b_boxed is True, exclude_from_search_b is False -- so under
    value-matching EVERY boolean leaf matched something and was reported as
    reaching the index.

    Three of them do not reach it. `is_variant_axis`, `facetable` and
    `searchable` are authored on an Attribute and dropped by the mapper, which
    is the precise defect this file exists to catch. It hid them from the day
    it was written.
    """
    doc = fully_populated_cpd()
    dropped = dropped_paths(doc, cpd_to_solr_doc(doc))

    for path in ("attributes[].is_variant_axis", "attributes[].facetable",
                 "attributes[].searchable"):
        assert path in dropped, f"{path} does not reach Solr and must be reported"

    # The control. A boolean that IS mapped must not be swept up by the rule.
    assert "merchandising.exclude_from_search" not in dropped


def test_a_field_encoded_in_a_field_NAME_counts_as_surviving():
    """`attributes[].key` becomes part of `attr_s_colour` and
    `prices[].price_group` becomes part of `price_grp_f_default`. Both reach the
    index; neither can ever appear as a value. Reporting them as dropped is the
    same class of false claim this tool exists to prevent."""
    doc = fully_populated_cpd()
    dropped = dropped_paths(doc, cpd_to_solr_doc(doc))
    assert "attributes[].key" not in dropped
    assert "prices[].price_group" not in dropped
