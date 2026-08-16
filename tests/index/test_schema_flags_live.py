"""The merge rule must agree with Solr, not just with itself.

Luke is the arbiter because it reports the flags Lucene actually ended up with.
Its `flags` string is positional -- one letter per property, `-` when absent --
so `"D" in flags` is a safe test: each letter appears only in its own slot.

    I indexed · T tokenized · S stored · D docValues · M multiValued
"""

import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from gen_capability_manifest import SOLR, solr_fields, solr_fieldtypes  # noqa: E402

from csearch.index.schema_flags import effective, resolve_flags  # noqa: E402

pytestmark = pytest.mark.live

_LETTER = {"indexed": "I", "stored": "S", "docValues": "D"}


def _luke_flags() -> dict[str, str]:
    r = httpx.get(
        f"{SOLR}/admin/luke",
        params={"show": "schema", "numTerms": 0},
        timeout=30.0,
    )
    r.raise_for_status()
    return {
        name: spec.get("flags", "")
        for name, spec in r.json()["schema"]["fields"].items()
    }


def test_effective_flags_agree_with_luke(solr_url):
    """solr_url is taken only as an availability gate -- it skips the test when
    Solr is down. The collection under test is the tool's own SOLR constant, so
    the manifest and this check can never diverge."""
    schema, types = solr_fields(), solr_fieldtypes()
    mismatches = []

    for name, flags in _luke_flags().items():
        spec = schema.get(name)
        if spec is None:
            continue  # Luke also lists internal fields the schema API omits
        for prop, letter in _LETTER.items():
            ours, solrs = effective(spec, types, prop), letter in flags
            if ours != solrs:
                mismatches.append(f"{name}.{prop}: ours={ours} solr={solrs}")

    assert not mismatches, (
        "the manifest would report flags Solr disagrees with: "
        f"{sorted(mismatches)}"
    )


def test_the_check_can_actually_fail(solr_url):
    """A guard on the guard. If Luke returned nothing, or every field were
    absent from the schema API, the test above would pass vacuously."""
    schema = solr_fields()
    checked = [n for n in _luke_flags() if n in schema]
    assert len(checked) >= 20, (
        f"only {len(checked)} fields were compared; the assertion above proves "
        "nothing at this size"
    )


def test_string_fields_inherit_docvalues(solr_url):
    """The specific case that was wrong. Named explicitly so a regression says
    what broke rather than dumping a diff of forty fields."""
    schema, types = solr_fields(), solr_fieldtypes()
    for name in ("tenant_id", "availability_s", "brand_exact", "category_paths"):
        assert effective(schema[name], types, "docValues") is True, (
            f"{name} must report docValues=True -- it is a string field and "
            "<fieldType name='string'> sets docValues='true'"
        )


def test_the_merchandiser_hard_filter_survives_an_atomic_update(solr_url):
    """exclude_from_search_b is how a merchandiser takes a product out of
    search. If an atomic update drops it, the product comes BACK, silently.

    BoolField sets no docValues, so this field must set it itself. The three
    other exposed fields are TextFields, which cannot have docValues at all --
    for those the guard in SolrAdapter.patch() is the only protection, and Lane C
    will have to make them stored=true before it can use atomic updates.
    """
    schema, types = solr_fields(), solr_fieldtypes()
    flags = resolve_flags(schema["exclude_from_search_b"], types)
    assert flags.survives_reconstruction, (
        "exclude_from_search_b is indexed with neither stored nor docValues, so "
        "any atomic update on this document silently un-hides the product"
    )
