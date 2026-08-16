"""Lane A runs TWELVE steps, proven through the service rather than asserted.

`grep -cE "policy|normalise|derive|classify" src/csearch/feed/service.py`
returned 0 on 2026-08-16: every module built that day had zero callers, and the
pipeline document said twelve while the code ran eight.
"""

import httpx
import pytest

from csearch.enrich.prepare import DocumentPreparer
from csearch.feed.service import IngestService
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import FragmentStore
from csearch.index.solr import SolrAdapter
from csearch.model.enums import Domain
from csearch.registry.model import AttributeDef, AttributePolicy

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"
TENANT = "lanewiring"


def catalog_record(sku: str, colour: str = "Navy") -> dict:
    return {
        "resolution_key": sku,
        "source_version": 1,
        "payload": {
            "record_type": "simple", "product_id": f"P-{sku}", "sku": sku,
            "site_id": "US", "catalog_id": "master", "locale": "en-US",
            "title": {"en-US": f"Product {sku}"}, "brand": "Acme",
            "attributes": [{"key": "Color", "value": colour}],
        },
    }


@pytest.fixture
def service(db, solr_url):
    adapter = SolrAdapter(solr_url)
    try:
        adapter.build_projection(COLLECTION, "catalog")
    except Exception:
        pass
    policy = AttributePolicy(definitions={
        "colour": AttributeDef(tenant_id=TENANT, key="colour"),
        "colour_family": AttributeDef(tenant_id=TENANT, key="colour_family"),
    })
    svc = IngestService(
        store=FragmentStore(db),
        adapter=adapter,
        collection=COLLECTION,
        precedence=PrecedenceConfig(order={d: ["pim"] for d in Domain}),
        preparer=DocumentPreparer(policy_resolver=lambda *a: policy),
    )
    yield svc, adapter
    adapter.delete_by_query(COLLECTION, f"tenant_id:{TENANT}")


def _doc(adapter, sku: str) -> dict:
    r = httpx.get(f"{adapter._base}/{COLLECTION}/select", params={
        "q": f'sku:"{sku}"',
        "fl": "sku,attr_s_colour,attr_s_colour_family,attributes_projected_by,rollup_key",
        "wt": "json",
    }, timeout=30.0)
    r.raise_for_status()
    docs = r.json()["response"]["docs"]
    return docs[0] if docs else {}


def test_step_6_normalisation_reaches_the_index(service):
    """The feed sends `Color`; the index must hold `attr_s_colour`."""
    svc, adapter = service
    svc.ingest(TENANT, "pim", Domain.CATALOG, "b1", [catalog_record("LW1")])
    adapter.commit(COLLECTION)
    assert _doc(adapter, "LW1").get("attr_s_colour") == "Navy"


def test_step_6_derives_a_colour_family(service):
    svc, adapter = service
    svc.ingest(TENANT, "pim", Domain.CATALOG, "b2", [catalog_record("LW2")])
    adapter.commit(COLLECTION)
    assert _doc(adapter, "LW2").get("attr_s_colour_family") == "blue"


def test_step_11_projects_through_the_registry(service):
    svc, adapter = service
    svc.ingest(TENANT, "pim", Domain.CATALOG, "b3", [catalog_record("LW3")])
    adapter.commit(COLLECTION)
    assert _doc(adapter, "LW3").get("attributes_projected_by") == "registry"


def test_step_9_writes_a_rollup_key(service):
    svc, adapter = service
    svc.ingest(TENANT, "pim", Domain.CATALOG, "b4", [catalog_record("LW4")])
    adapter.commit(COLLECTION)
    assert _doc(adapter, "LW4").get("rollup_key")


def test_a_service_with_no_preparer_still_ingests(service, db, solr_url):
    """The pre-registry path must keep working, or every existing deployment
    breaks on upgrade."""
    adapter = SolrAdapter(solr_url)
    svc = IngestService(
        store=FragmentStore(db), adapter=adapter, collection=COLLECTION,
        precedence=PrecedenceConfig(order={d: ["pim"] for d in Domain}),
    )
    report = svc.ingest(TENANT, "pim", Domain.CATALOG, "b5",
                        [catalog_record("LW5")])
    adapter.commit(COLLECTION)
    assert report.projected == 1
    assert _doc(adapter, "LW5").get("attributes_projected_by") == "value_type"
