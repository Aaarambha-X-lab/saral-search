"""An indexed field with no reader is a claim nobody checked.

Two defects of this exact shape, both found by hand:

  exclude_from_search_b  declared indexed "because it is filtered on", and
                         nothing filtered on it -- so a product a merchandiser
                         hid came back from search
  desc_en                indexed, populated, MEASURED at +0.042 nDCG@10, and
                         never added to the query fields -- so the whole
                         measured win sat inert while a commit claimed it

The capability manifest proves a field REACHES the index. This asks whether
anything READS it, which is the question those two defects answer wrongly.

Each entry below is CLASSIFIED, not merely listed. "Client-only" and "not wired"
look identical from the schema and are opposite problems, exactly as
"not configured" and "configured but unpublished" are on the resolution
inspector.
"""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))

from field_usage import readers_of, sources  # noqa: E402

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "csearch"

# These WRITE every field, so they cannot distinguish a field that is read from
# one that is merely produced.
WRITERS = {"mapping.py", "reference_document.py"}

# Reachable through /search and /mcp filters, and deliberately not used by the
# system itself. A client decides whether it wants them; we do not.
CLIENT_ONLY = {
    "accessories": "relationship graph ids exposed for storefront cross-sell "
                   "filters and PDP widgets",
    "badges": "merchandising labels a storefront renders and filters on",
    "bundle_components": "component sku ids exposed for storefront bundle "
                         "availability filters and Lane C dependencies",
    "channel": "scope a client narrows by; the server filters tenant and site",
    "channel_visibility": "client-supplied channel filter gate projected from "
                          "eligibility.channel_visibility",
    "children": "variant child sku ids exposed for storefront parent-variant "
                "filters and PDP resolution",
    "country_of_origin_s": "compliance/origin attribute exposed for B2B and "
                           "tariff-aware storefront filters",
    "lead_time_days_i": "fulfilment SLA days exposed for storefront delivery "
                        "window range filters",
    "locations_in_stock": "store ids with positive stock exposed for BOPIS / "
                          "Click-and-Collect storefront filters",
    "manufacturer_exact": "OEM manufacturer facet/filter distinct from retail "
                          "brand_exact on industrial catalogues",
    "manufacturer_text": "OEM manufacturer lexical field available to tenant "
                         "AttributePolicy.search_fields overrides",
    "market": "the market a storefront narrows by, like channel; the server "
              "scopes tenant and site and has no opinion about market",
    "parent_id": "variant parent group id exposed for storefront variant "
                 "collapse and family queries",
    "rating_bayes_f": "made filterable by the field audit so a client can ask "
                      "for 4+ stars; the server has no opinion about ratings",
    "replaced_by": "superseding sku id exposed for discontinued-part storefront "
                   "lookup and aftermarket routing",
    "state_restrictions": "jurisdiction restriction codes exposed for regional "
                          "checkout/storefront exclusion filters",
    "substitutes": "equivalent sku ids exposed for out-of-stock substitute "
                   "filters on industrial storefronts",
}

# Indexed, and read by nothing, on purpose. Each needs a reason.
#
# ⚠️ `image_vector` is NOT here, and the reason is worth stating: it is never
# populated, but the capability contract names it in `unsupported` so an agent
# is told image search does not work. That is a real reference in data the
# system SERVES, not a comment -- and telling a caller what is absent counts as
# reading the field.
# Read TRANSITIVELY: Solr copies them into `identifiers`, which
# RetrieveStage._identifier_branch queries. A source scan cannot see a copyField,
# so without this they read as unused -- and the honest fix is to name the
# mechanism, not to widen the scan until it stops complaining.
#
# ⚠️ tests/index/test_fed_but_not_indexed.py is the other half: it fails if a
# copyField source stops being populated, which is the failure this entry would
# otherwise hide.
COPYFIELD_SOURCES = {
    "legacy_id": "copied into `identifiers`, so pre-migration Endeca ids remain searchable",
    "mpn": "copied into `identifiers`, which identifier search queries",
    "upc": "copied into `identifiers`, which identifier search queries",
}

DELIBERATELY_INERT = {
    "attributes_projected_by": "a diagnostic stamp saying which projection path "
                               "ran. Read by operators and tests, never by a "
                               "query, which is the whole point of it",
}

DYNAMIC = ("attr_", "pos_i_", "price_grp_f_", "price_flt_f_")


def _unread(fields: list[str]) -> list[str]:
    scanned = sources()
    return [name for name in fields
            if not name.startswith(DYNAMIC) and not readers_of(name, scanned)]


@pytest.fixture
def indexed_fields(solr_url):
    from csearch.capability.contract import emitted_field_flags
    from csearch.index.solr import SolrAdapter

    parts = SolrAdapter(solr_url)._field_flags("catalog_esci_v1")
    return [n for n, f in emitted_field_flags(*parts).items() if f.indexed]


@pytest.mark.live
def test_every_indexed_field_is_read_or_deliberately_not(indexed_fields):
    """A new indexed field must be wired, or classified with a reason. Both
    known defects of this shape passed every test in the suite."""
    classified = set(CLIENT_ONLY) | set(DELIBERATELY_INERT) | set(COPYFIELD_SOURCES)
    unclassified = sorted(set(_unread(indexed_fields)) - classified)
    assert not unclassified, (
        f"these indexed fields are read by nothing and classified as nothing: "
        f"{unclassified}. Either wire them -- desc_en was indexed, populated "
        "and never searched, so a measured +0.042 nDCG gain sat inert -- or add "
        "them to CLIENT_ONLY or DELIBERATELY_INERT with the reason."
    )


@pytest.mark.live
def test_the_classification_does_not_rot(indexed_fields):
    """A field listed as unread that now HAS a reader means the list is stale,
    and a stale allow-list quietly stops protecting anything."""
    classified = set(CLIENT_ONLY) | set(DELIBERATELY_INERT) | set(COPYFIELD_SOURCES)
    present = {n for n in indexed_fields}
    stale = sorted((classified & present) - set(_unread(indexed_fields)))
    assert not stale, (
        f"these are classified as unread but now have a reader: {stale}. "
        "Remove them from the list."
    )


def test_every_classified_field_carries_a_REASON():
    """A name on a list is not a decision. The reason is what a reviewer checks."""
    for name, reason in {**CLIENT_ONLY, **DELIBERATELY_INERT}.items():
        assert len(reason) > 25, f"{name} has no useful explanation"


@pytest.mark.live
def test_the_check_can_actually_fail(indexed_fields):
    """A guard on the guard: if the scan found no indexed fields, every
    assertion above would pass vacuously."""
    assert len(indexed_fields) >= 20
