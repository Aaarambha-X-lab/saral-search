"""A pin that comes back with nothing must say so.

`CPD.doc_id` is `{tenant}!{site}!{variant_id or product_id}` (model/document.py),
and the Solr `uniqueKey` is that `id`. So the moment a product has variants, the
indexed id is the VARIANT's. A merchandiser who pins the PRODUCT pins an id that
exists nowhere in the index, and QueryElevationComponent does exactly nothing --
no error, no empty result, just a page that is silently unpinned.

A typo, a delisted SKU or a pin authored against the wrong catalogue all produce
the same silence. Rather than guess at the cause, report the fact: these pins
were asked for and did not come back.

The note deliberately does NOT say the document does not exist. A tenant filter
or an entitlement token is a perfectly legitimate reason for a pinned document to
be absent, and "not found" would send a merchandiser hunting for the wrong thing.
"""

from csearch.model.context import QueryContext
from csearch.model.plan import Hit, ResultSet, RetrievalPlan
from csearch.query.stages.retrieve import RetrieveStage


class _Adapter:
    """Returns exactly the hits it was constructed with, whatever is asked."""

    def __init__(self, doc_ids: list[str]) -> None:
        self._hits = [Hit(doc_id=d, score=1.0) for d in doc_ids]

    def query(self, plan, collection):
        return ResultSet(hits=list(self._hits), total=len(self._hits))


def _ctx(pins: list[str]) -> QueryContext:
    ctx = QueryContext.new(
        raw="running shoes", tenant_id="acme", site_id="US", locale="en-US"
    )
    ctx.plan = RetrievalPlan(elevate_ids=list(pins))
    return ctx


def test_a_pin_that_does_not_come_back_is_reported():
    """The product-level pin an Endeca merchandiser would naturally author."""
    adapter = _Adapter(["acme!US!SKU-1-RED", "acme!US!SKU-2"])
    out = RetrieveStage(adapter, "catalog_test_v1").run(_ctx(["acme!US!PROD-1"]))

    assert out.diag.notes.get("pins_not_returned") == ["acme!US!PROD-1"], (
        "a pin that matched no returned document must be reported. Without this "
        "the merchandiser sees an unpinned page and no reason for it -- the id "
        "is a VARIANT id in the index, so a product-level pin matches nothing."
    )


def test_a_pin_that_works_produces_no_note():
    """Otherwise the diagnostic becomes noise and stops being read."""
    adapter = _Adapter(["acme!US!SKU-1", "acme!US!SKU-2"])
    out = RetrieveStage(adapter, "catalog_test_v1").run(_ctx(["acme!US!SKU-1"]))

    assert "pins_not_returned" not in out.diag.notes


def test_only_the_missing_pins_are_named():
    """A partial failure is the confusing case: some pins held, some did not."""
    adapter = _Adapter(["acme!US!SKU-1"])
    out = RetrieveStage(adapter, "catalog_test_v1").run(
        _ctx(["acme!US!SKU-1", "acme!US!GONE", "acme!US!ALSO-GONE"])
    )

    assert out.diag.notes.get("pins_not_returned") == [
        "acme!US!GONE",
        "acme!US!ALSO-GONE",
    ], "the note must name exactly which pins failed, in the authored order"


def test_no_pins_means_no_note():
    adapter = _Adapter(["acme!US!SKU-1"])
    out = RetrieveStage(adapter, "catalog_test_v1").run(_ctx([]))
    assert "pins_not_returned" not in out.diag.notes
