"""Variant-as-document, flat. Decided 2026-08-15 on both consults' advice.

Nested documents need `_root_` and `_nest_path_` in the schema and a full
reindex to introduce, so this is a decision that gets more expensive every day
it is deferred. Both models gave the same reason to refuse them: updating one
child re-indexes the entire block, so a 30-variant product costs 31 writes for a
single stock change -- which destroys the only thing Lane B exists to do.

This fails if someone adds the nesting fields, which makes introducing them a
deliberate act with a conversation attached rather than a schema edit.
"""

from pathlib import Path

import pytest

from csearch.index.mapping import cpd_to_solr_doc
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType

SCHEMA = (
    Path(__file__).resolve().parents[2]
    / "ops/solr/configsets/catalog/conf/managed-schema.xml"
)


def variant(variant_id: str, sku: str) -> CPD:
    """The minimum CPD that validates. `catalog_id` and `locale` are required on
    Scope, and `content` is required on CPD -- omitting any of the three raises
    a pydantic ValidationError rather than producing a partial document."""
    return CPD(
        identity=Identity(
            record_type=RecordType.VARIANT, product_id="P1",
            variant_id=variant_id, sku=sku, rollup_key="P1",
        ),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "A title"}),
    )


def test_the_schema_has_no_nested_document_fields():
    xml = SCHEMA.read_text()
    for field in ("_root_", "_nest_path_", "_nest_parent_"):
        assert f'name="{field}"' not in xml, (
            f"{field} introduces nested documents. Both consults advised against "
            "them: an update to one child re-indexes the whole block, so a "
            "30-variant product costs 31 writes per stock change. If this is "
            "being reversed on purpose, delete this test and say why in the "
            "commit -- it also requires a full reindex."
        )


def test_the_document_id_is_per_variant_not_per_product():
    """The identity half of the same decision. If doc_id were the product, two
    variants would collide on the uniqueKey and one would silently overwrite
    the other. The id is built from the VARIANT: `acme!US!RED-SM`.
    """
    small = cpd_to_solr_doc(variant("RED-SM", "SKU-RED-SM"))["id"]
    large = cpd_to_solr_doc(variant("RED-LG", "SKU-RED-LG"))["id"]

    assert small != large, (
        "two variants of one product produced the same Solr id, so indexing one "
        "would overwrite the other"
    )


@pytest.mark.parametrize("field", ["product_id", "variant_id", "rollup_key"])
def test_the_fields_that_make_flat_variants_workable_are_emitted(field):
    """Flat variants only work if the group can be reconstructed at query time.
    Losing any of these turns a variant grid into a list of near-duplicates."""
    assert field in cpd_to_solr_doc(variant("P1-RED", "SKU1"))
