"""Lane B, against a live Solr collection. No mocks.

Four steps. What makes it safe is the patch() guard: before it, a Lane B write
naming an indexed field made Solr reconstruct the document and silently drop
title_es, brand_text, attr_t_* and exclude_from_search_b.
"""

import httpx
import pytest

from csearch.feed.fast_lane import FastLane
from csearch.index.mapping import cpd_to_solr_doc
from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType
from csearch.model.plan import RetrievalPlan

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


def seed_doc(sku: str) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=f"P-{sku}",
                          sku=sku),
        scope=Scope(tenant_id="fastlane", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": f"Product {sku}"}, brand="Acme"),
    )


@pytest.fixture
def lane(solr_url, db):
    from csearch.feed.watermark import WatermarkStore

    adapter = SolrAdapter(solr_url)
    try:
        adapter.build_projection(COLLECTION, "catalog")
    except Exception:
        pass  # already exists
    yield FastLane(adapter, COLLECTION, WatermarkStore(db), "fastlane"), adapter
    adapter.delete_by_query(COLLECTION, "tenant_id:fastlane")


def _stock(adapter, doc_id: str) -> int | None:
    rs = adapter.query(RetrievalPlan(rows=50), COLLECTION)
    for hit in rs.hits:
        if hit.doc_id == doc_id:
            return hit.fields.get("inv_total_i")
    return None


def test_an_in_place_stock_update_is_applied(lane):
    fast, adapter = lane
    doc = seed_doc("FL1")
    adapter.upsert([doc], COLLECTION)
    adapter.commit(COLLECTION)

    report = fast.apply([
        {"doc_id": doc.doc_id, "source_version": 1, "fields": {"inv_total_i": 42}}
    ])
    adapter.commit(COLLECTION)

    assert report.applied == 1
    assert report.rejected == []


def test_an_in_place_update_does_not_destroy_the_rest_of_the_document(lane, solr_url):
    """The whole reason the guard exists.

    Asked of Solr directly, because SolrAdapter.query() requests a fixed
    `fl` of five fields -- asserting on the adapter's response could not see
    the fields a reconstruction would drop, and a test that cannot discriminate
    is not a test (trap #9).
    """
    fast, adapter = lane
    doc = seed_doc("FL2")
    emitted = cpd_to_solr_doc(doc)
    adapter.upsert([doc], COLLECTION)
    adapter.commit(COLLECTION)

    fast.apply([
        {"doc_id": doc.doc_id, "source_version": 1, "fields": {"inv_total_i": 7}}
    ])
    adapter.commit(COLLECTION)

    r = httpx.get(f"{solr_url}/{COLLECTION}/select", params={
        "q": f'id:"{doc.doc_id}"', "fl": "title_en,brand_exact,inv_total_i",
        "wt": "json",
    }, timeout=30.0)
    r.raise_for_status()
    found = r.json()["response"]["docs"]
    assert found, "the document vanished entirely"
    after = found[0]

    assert after.get("inv_total_i") == 7, "the in-place update did not apply"
    assert after.get("title_en") == emitted["title_en"], (
        "the title did not survive a fast-lane update, so Solr reconstructed "
        "the document instead of updating docValues in place"
    )
    assert after.get("brand_exact") == emitted["brand_exact"]


def test_a_stale_replay_is_dropped_and_reported(lane):
    """🔴 No lane may skip the monotonic guard. A stale price replaying over a
    current one is customer-visible and nothing downstream would catch it."""
    fast, adapter = lane
    doc = seed_doc("FL3")
    adapter.upsert([doc], COLLECTION)
    adapter.commit(COLLECTION)

    fast.apply([{"doc_id": doc.doc_id, "source_version": 5,
                 "fields": {"inv_total_i": 100}}])
    report = fast.apply([{"doc_id": doc.doc_id, "source_version": 2,
                          "fields": {"inv_total_i": 0}}])

    assert report.applied == 0
    assert report.dropped_stale == 1


def test_replaying_the_SAME_version_counts_as_stale(lane):
    """`<=`, not `<`. A source resending the version it already sent is a
    replay, and treating it as new re-applies whatever that payload said."""
    fast, adapter = lane
    doc = seed_doc("FL4")
    adapter.upsert([doc], COLLECTION)
    adapter.commit(COLLECTION)

    fast.apply([{"doc_id": doc.doc_id, "source_version": 3,
                 "fields": {"inv_total_i": 5}}])
    report = fast.apply([{"doc_id": doc.doc_id, "source_version": 3,
                          "fields": {"inv_total_i": 999}}])
    assert report.dropped_stale == 1


def test_a_non_fast_lane_field_is_refused(lane):
    """availability_s is indexed and stored. Writing it here would reconstruct
    the document and take three other fields with it."""
    fast, _ = lane
    report = fast.apply([
        {"doc_id": "fastlane!US!X", "source_version": 1,
         "fields": {"availability_s": "out_of_stock"}}
    ])
    assert report.applied == 0
    assert "not a fast-lane field" in report.rejected[0]["reason"]


def test_a_price_group_field_is_accepted_by_prefix(lane):
    """price_grp_f_* is dynamic, so it cannot be enumerated."""
    fast, adapter = lane
    doc = seed_doc("FL5")
    adapter.upsert([doc], COLLECTION)
    adapter.commit(COLLECTION)
    report = fast.apply([
        {"doc_id": doc.doc_id, "source_version": 1,
         "fields": {"price_grp_f_trade": 19.99}}
    ])
    assert report.applied == 1


def test_the_derived_filterable_price_is_NOT_a_fast_lane_field(lane):
    """price_flt_f_* is indexed, so it is Lane A's to write. Accepting it here
    would reconstruct the document on every price tick."""
    fast, _ = lane
    report = fast.apply([
        {"doc_id": "fastlane!US!X", "source_version": 1,
         "fields": {"price_flt_f_trade": 19.99}}
    ])
    assert report.applied == 0


def test_one_malformed_row_does_not_lose_the_good_rows_beside_it(lane):
    fast, adapter = lane
    doc = seed_doc("FL6")
    adapter.upsert([doc], COLLECTION)
    adapter.commit(COLLECTION)

    report = fast.apply([
        {"doc_id": doc.doc_id, "source_version": 1, "fields": {"inv_total_i": 3}},
        {"doc_id": "broken", "source_version": "not-a-number", "fields": {}},
    ])
    assert report.applied == 1
    assert len(report.rejected) == 1


def test_an_empty_field_set_is_rejected_not_silently_applied(lane):
    fast, _ = lane
    report = fast.apply([
        {"doc_id": "fastlane!US!X", "source_version": 1, "fields": {}}
    ])
    assert report.applied == 0
    assert "non-empty" in report.rejected[0]["reason"]
