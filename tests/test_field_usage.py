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
import re

import pytest

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "csearch"

# These WRITE every field, so they cannot distinguish a field that is read from
# one that is merely produced.
WRITERS = {"mapping.py", "reference_document.py"}

# Reachable through /search and /mcp filters, and deliberately not used by the
# system itself. A client decides whether it wants them; we do not.
CLIENT_ONLY = {
    "badges": "merchandising labels a storefront renders and filters on",
    "channel": "scope a client narrows by; the server filters tenant and site",
    "market": "the market a storefront narrows by, like channel; the server "
              "scopes tenant and site and has no opinion about market",
    "currency": "a multi-currency storefront filters by it; we never assume one",
    "rating_bayes_f": "made filterable by the field audit so a client can ask "
                      "for 4+ stars; the server has no opinion about ratings",
}

# Indexed, and read by nothing, on purpose. Each needs a reason.
DELIBERATELY_INERT = {
    "image_vector": "declared for image search, never populated -- e5 is "
                    "text-only and a CLIP-class model produces a different "
                    "vector space. Roadmap, and the manifest says so",
    "attributes_projected_by": "a diagnostic stamp saying which projection path "
                               "ran. Read by operators and tests, never by a "
                               "query, which is the whole point of it",
    "effective_from": "🔴 NOT ENFORCED. Populated by the 2026-08-16 rebuild "
                      "and read by no query, so a product outside its "
                      "effectivity window is still returned. Product-level "
                      "scheduling is declared at every layer and enforced at "
                      "none -- the same shape as exclude_from_search_b before "
                      "it was fixed. Tracked, not accepted",
    "effective_to": "as effective_from -- populated by the rebuild and read by "
                    "no query, so an EXPIRED product is still returned",
}

DYNAMIC = ("attr_", "pos_i_", "price_grp_f_", "price_flt_f_")


def _sources() -> dict[str, str]:
    # Keyed by RELATIVE PATH, not by name. There are several schema.py files and
    # keying by name collapsed them into one, so a field read only in
    # fragments/schema.py looked unread. Caught by this file's own guard.
    return {p.relative_to(SRC).as_posix(): p.read_text()
            for p in SRC.rglob("*.py") if p.name not in WRITERS}


def _unread(fields: list[str]) -> list[str]:
    sources = _sources()
    out = []
    for name in fields:
        if name.startswith(DYNAMIC):
            continue
        pattern = re.compile(rf'["\']{re.escape(name)}["\']')
        if not any(pattern.search(text) for text in sources.values()):
            out.append(name)
    return out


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
    classified = set(CLIENT_ONLY) | set(DELIBERATELY_INERT)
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
    classified = set(CLIENT_ONLY) | set(DELIBERATELY_INERT)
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
