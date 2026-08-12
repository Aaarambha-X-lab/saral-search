import pytest

from csearch.feed.service import IngestService, UnknownSourceError
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import FragmentStore
from csearch.index.solr import SolrAdapter
from csearch.model.enums import Domain

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"
PRECEDENCE = PrecedenceConfig(
    order={d: ["pim", "erp", "wms"] for d in Domain}
)


def _catalog(sku: str, title: str) -> dict:
    return {
        "record_type": "simple", "product_id": sku, "sku": sku,
        "site_id": "US", "catalog_id": "master", "locale": "en-US",
        "title": {"en-US": title}, "brand": "Magellan",
    }


def _service(db, solr_url) -> IngestService:
    adapter = SolrAdapter(solr_url)
    adapter.delete_by_query(COLLECTION, "*:*")
    return IngestService(
        store=FragmentStore(db), adapter=adapter,
        collection=COLLECTION, precedence=PRECEDENCE,
    )


def test_a_catalog_batch_is_accepted_and_projected(db, solr_url):
    svc = _service(db, solr_url)
    report = svc.ingest(
        tenant_id="acme", source_id="pim", domain=Domain.CATALOG, batch_id="b1",
        records=[{"resolution_key": "GTIN:1", "source_version": 100,
                  "payload": _catalog("S1", "Laguna Madre Fishing Shirt")}],
    )
    assert report.accepted == 1 and report.rejected == []
    assert report.projected == 1


def test_a_stale_replay_is_REPORTED_not_silently_dropped(db, solr_url):
    """A source replaying an old export otherwise sees 'accepted' and believes
    it updated everything, while the monotonic guard discarded the lot."""
    svc = _service(db, solr_url)
    rec = {"resolution_key": "GTIN:1", "source_version": 100, "payload": _catalog("S1", "New")}
    svc.ingest(tenant_id="acme", source_id="pim", domain=Domain.CATALOG,
               batch_id="b1", records=[rec])

    old = {**rec, "source_version": 50, "payload": _catalog("S1", "OLD TITLE")}
    report = svc.ingest(tenant_id="acme", source_id="pim", domain=Domain.CATALOG,
                        batch_id="b2", records=[old])
    assert report.accepted == 0
    assert report.dropped_stale == 1, "a stale claim must be counted, not hidden"


def test_an_unknown_source_is_refused(db, solr_url):
    """An unconfigured source outranks nothing and would lose every tie
    silently. Better a 400 than a feed that appears to work."""
    svc = _service(db, solr_url)
    with pytest.raises(UnknownSourceError):
        svc.ingest(tenant_id="acme", source_id="mystery", domain=Domain.CATALOG,
                   batch_id="b1", records=[{"resolution_key": "GTIN:1",
                                            "source_version": 1, "payload": _catalog("S1", "x")}])


def test_a_price_feed_cannot_overwrite_a_title(db, solr_url):
    """The whole point of domain-partitioned fragments."""
    svc = _service(db, solr_url)
    svc.ingest(tenant_id="acme", source_id="pim", domain=Domain.CATALOG, batch_id="b1",
               records=[{"resolution_key": "GTIN:1", "source_version": 1,
                         "payload": _catalog("S1", "Laguna Madre Fishing Shirt")}])
    svc.ingest(tenant_id="acme", source_id="erp", domain=Domain.PRICE, batch_id="b2",
               records=[{"resolution_key": "GTIN:1", "source_version": 1,
                         "payload": {"prices": [{"price_group": "default",
                                                 "currency": "USD", "list_price": 19.99}]}}])
    doc = svc.assemble_one("acme", "GTIN:1")
    assert doc.content.title["en-US"] == "Laguna Madre Fishing Shirt"
    assert doc.prices[0].list_price == 19.99


def test_a_fragment_arriving_before_its_catalog_is_orphaned_not_lost(db, solr_url):
    """Feeds arrive out of order. Dropping the early price is data loss; failing
    the batch makes backfill impossible."""
    svc = _service(db, solr_url)
    report = svc.ingest(
        tenant_id="acme", source_id="erp", domain=Domain.PRICE, batch_id="b1",
        records=[{"resolution_key": "GTIN:9", "source_version": 1,
                  "payload": {"prices": [{"price_group": "default",
                                          "currency": "USD", "list_price": 5.0}]}}],
    )
    assert report.orphaned == 1 and report.accepted == 0
    assert svc.orphan_count("acme") == 1


def test_an_orphan_is_replayed_when_its_catalog_arrives(db, solr_url):
    svc = _service(db, solr_url)
    svc.ingest(tenant_id="acme", source_id="erp", domain=Domain.PRICE, batch_id="b1",
               records=[{"resolution_key": "GTIN:9", "source_version": 1,
                         "payload": {"prices": [{"price_group": "default",
                                                 "currency": "USD", "list_price": 5.0}]}}])
    report = svc.ingest(tenant_id="acme", source_id="pim", domain=Domain.CATALOG,
                        batch_id="b2",
                        records=[{"resolution_key": "GTIN:9", "source_version": 1,
                                  "payload": _catalog("S9", "Hammock")}])
    assert report.replayed_orphans == 1
    assert svc.orphan_count("acme") == 0
    doc = svc.assemble_one("acme", "GTIN:9")
    assert doc.prices and doc.prices[0].list_price == 5.0


def test_orphan_count_is_reported_as_a_health_number(db, solr_url):
    """A permanently growing orphan count means two sources use different
    resolution keys and their feeds will NEVER meet -- with no error anywhere."""
    svc = _service(db, solr_url)
    for i in range(3):
        svc.ingest(tenant_id="acme", source_id="erp", domain=Domain.PRICE,
                   batch_id=f"b{i}",
                   records=[{"resolution_key": f"SKU:erp:{i}", "source_version": 1,
                             "payload": {"prices": [{"price_group": "default",
                                                     "currency": "USD", "list_price": 1.0}]}}])
    assert svc.orphan_count("acme") == 3


def test_a_batch_report_is_retrievable_afterwards(db, solr_url):
    svc = _service(db, solr_url)
    svc.ingest(tenant_id="acme", source_id="pim", domain=Domain.CATALOG, batch_id="bX",
               records=[{"resolution_key": "GTIN:1", "source_version": 1,
                         "payload": _catalog("S1", "x")}])
    assert svc.status("bX").accepted == 1


def test_a_malformed_payload_is_rejected_per_record_not_per_batch(db, solr_url):
    """One bad record must not lose the 99 good ones next to it."""
    svc = _service(db, solr_url)
    report = svc.ingest(
        tenant_id="acme", source_id="pim", domain=Domain.CATALOG, batch_id="b1",
        records=[
            {"resolution_key": "GTIN:1", "source_version": 1, "payload": _catalog("S1", "good")},
            {"resolution_key": "GTIN:2", "source_version": 1, "payload": {"nonsense": True}},
        ],
    )
    assert report.accepted == 1
    assert len(report.rejected) == 1 and report.rejected[0]["resolution_key"] == "GTIN:2"
