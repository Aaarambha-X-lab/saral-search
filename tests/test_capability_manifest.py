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
    _survives,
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
    "prices[].list_price", "prices[].price_group",
    "relationships.bundle_components", "relationships.parent_id",
    "relationships.children", "relationships.accessories",
    "relationships.substitutes", "relationships.replaced_by",
    "eligibility.state_restrictions", "scope.locale",
    # -- an artefact of value-matching: the attribute KEY becomes part of the
    #    field NAME (attr_s_colour), so it can never appear as a value.
    "attributes[].key",
}


def _dropped() -> set[str]:
    doc = fully_populated_cpd()
    emitted = cpd_to_solr_doc(doc)
    values: set[str] = set()

    def collect(v):
        if isinstance(v, dict):
            [collect(x) for x in v.values()]
        elif isinstance(v, list):
            [collect(x) for x in v]
        else:
            values.add(str(v))

    collect(emitted)
    out = set()
    for path in leaf_paths(doc):
        if path.split(".")[-1].replace("[]", "") in ("text_vector", "image_vector"):
            continue
        value = value_at(doc, path)
        if value in (None, [], {}, "") or _survives(value, values):
            continue
        out.add(path)
    return out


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
