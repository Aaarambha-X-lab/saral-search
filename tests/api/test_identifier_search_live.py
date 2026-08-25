"""A pasted SKU must reach a REALLY INDEXED product.

The unit tests in tests/query/test_identifier_search.py drive a fake adapter, so
none of them can see whether `identifiers` is populated. It is a copyField and
populates at INDEX TIME: a collection whose documents were written before the
field existed has it in the schema and NOTHING in it, and the branch then finds
nothing -- silently, because an empty result is indistinguishable from "no such
identifier". Every unit test would still pass.
"""

import pytest

pytestmark = pytest.mark.live


def test_a_pasted_sku_finds_a_REALLY_INDEXED_product(services, seeded):
    """🔴 The test the fake-adapter ones cannot be.

    `identifiers` is a copyField, so it is populated AT INDEX TIME. A collection
    whose documents were written before the field existed has it in the schema
    and NOTHING in it -- and the branch then finds nothing, silently, because an
    empty result is indistinguishable from "no such identifier". Every test
    above would still pass.

    This one indexes a document through the real feed and looks its sku up
    through the real stage, so a missing copyField, a missed reindex or a
    schema that never shipped all fail here.
    """
    from csearch.model.context import QueryContext
    from csearch.query.stages.retrieve import RetrieveStage

    # `seeded` indexes S1/S2/S3 with sku == product_id == the id suffix.
    ctx = QueryContext.new(raw="S1", tenant_id="acme", site_id="US", locale="en-US")
    RetrieveStage(services.adapter, "catalog_test_v1").run(ctx)

    assert ctx.diag.notes.get("matched_identifier") is True, (
        "a pasted sku did not reach the product. If `identifiers` is empty in "
        "the index, the copyField shipped but the collection was never reindexed."
    )
    assert [h.doc_id for h in ctx.output.results.hits] == ["acme!US!S1"]
