import pytest

from csearch.feed.service import IngestService
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import FragmentStore
from csearch.index.solr import SolrAdapter
from csearch.model.enums import Domain

pytestmark = pytest.mark.live

LIVE = "catalog_test_v1"
PRECEDENCE = PrecedenceConfig(order={d: ["pim", "erp"] for d in Domain})


def _catalog(sku: str, title: str) -> dict:
    return {"record_type": "simple", "product_id": sku, "sku": sku,
            "site_id": "US", "catalog_id": "master", "locale": "en-US",
            "title": {"en-US": title}, "brand": "Magellan"}


@pytest.fixture()
def svc(db, solr_url):
    """Cleans up the collections it creates.

    Each reindex builds a NEW timestamped collection by design. Without this
    teardown every test run leaked one, and a Solr node accumulated 19 orphaned
    collections before anyone noticed -- each holding an index, an updateLog and
    a ZooKeeper entry.
    """
    adapter = SolrAdapter(solr_url)
    adapter.delete_by_query(LIVE, "*:*")
    s = IngestService(store=FragmentStore(db), adapter=adapter,
                      collection=LIVE, precedence=PRECEDENCE)
    s.ingest(tenant_id="acme", source_id="pim", domain=Domain.CATALOG, batch_id="seed",
             records=[{"resolution_key": f"GTIN:{i}", "source_version": 1,
                       "payload": _catalog(f"S{i}", f"Fishing Rod {i}")} for i in range(5)])
    built: list[str] = []
    original = s.reindex

    def _tracking_reindex(*a, **k):
        report = original(*a, **k)
        built.append(report.collection)
        return report

    s.reindex = _tracking_reindex
    yield s

    adapter.delete_by_query(LIVE, "*:*")
    for alias in {c.rsplit("_", 1)[0] for c in built}:
        try:
            adapter.delete_alias(alias)
        except Exception:
            pass
    for collection in built:
        try:
            adapter.drop_collection(collection)
        except Exception:
            pass


def test_the_store_can_list_every_record_for_a_tenant(db, svc):
    keys = FragmentStore(db).resolution_keys("acme")
    assert len(keys) == 5 and keys == sorted(keys), "must be deterministic"


def test_resolution_keys_are_tenant_scoped(db, svc):
    assert FragmentStore(db).resolution_keys("rival") == []


def test_reindex_builds_projects_and_swaps(svc):
    report = svc.reindex("acme", alias="catalog_live", configset="catalog")
    assert report.projected == 5
    assert report.verified is True
    assert report.swapped is True
    assert svc._adapter.query(
        __import__("csearch.model.plan", fromlist=["RetrievalPlan"]).RetrievalPlan(),
        "catalog_live",
    ).total == 5


def test_reindex_refuses_to_swap_when_verification_fails(svc, monkeypatch):
    """Swapping to a collection that failed to build is an outage delivered by
    the tool meant to prevent one."""
    monkeypatch.setattr(svc, "_verify", lambda *a, **k: False)
    report = svc.reindex("acme", alias="catalog_live2", configset="catalog")
    assert report.verified is False
    assert report.swapped is False, "a failed build must never take live traffic"


def test_reindex_leaves_the_live_collection_untouched_until_the_swap(svc):
    """The old collection must keep serving while the new one is built."""
    before = svc._adapter.query(
        __import__("csearch.model.plan", fromlist=["RetrievalPlan"]).RetrievalPlan(), LIVE
    ).total
    svc.reindex("acme", alias="catalog_live3", configset="catalog")
    after = svc._adapter.query(
        __import__("csearch.model.plan", fromlist=["RetrievalPlan"]).RetrievalPlan(), LIVE
    ).total
    assert after == before
