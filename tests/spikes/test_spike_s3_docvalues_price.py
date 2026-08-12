import random
import time

import httpx
import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Price, Scope
from csearch.model.enums import RecordType

pytestmark = [pytest.mark.spike, pytest.mark.live]

COLLECTION = "catalog_test_v1"
N_DOCS = 50_000
BUDGET_MS = 50.0


def _doc(i: int) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=f"p{i}", sku=f"S{i}"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": f"Product {i}"}, brand="Nike"),
        prices=[Price(price_group="default", currency="USD",
                      list_price=round(random.uniform(5, 500), 2))],
    )


def test_price_range_filter_latency_on_docvalues_only_field(solr_url):
    adapter = SolrAdapter(solr_url, timeout=300.0)
    adapter.delete_by_query(COLLECTION, "*:*")

    for start in range(0, N_DOCS, 5000):
        adapter.upsert([_doc(i) for i in range(start, start + 5000)], COLLECTION)
    adapter.commit(COLLECTION)

    client = httpx.Client(timeout=60.0)
    timings = []
    for _ in range(20):
        t0 = time.perf_counter()
        r = client.get(
            f"{solr_url}/{COLLECTION}/select",
            params={"q": "*:*", "fq": "price_grp_f_default:[50 TO 150]", "rows": 24},
        )
        r.raise_for_status()
        timings.append((time.perf_counter() - t0) * 1000)

    timings.sort()
    p50, p95 = timings[len(timings) // 2], timings[int(len(timings) * 0.95)]
    print(f"\nSPIKE S3 — {N_DOCS} docs: p50={p50:.1f}ms  p95={p95:.1f}ms")

    adapter.delete_by_query(COLLECTION, "*:*")
    assert p95 < BUDGET_MS, (
        f"FINDING: docValues-only price range filter p95={p95:.1f}ms exceeds "
        f"{BUDGET_MS}ms. Spec section 6.4 needs a separate indexed price field."
    )


def test_in_place_update_does_not_destroy_the_vector(solr_url):
    """Guards the trap: a non-stored vector is silently lost on atomic update."""
    adapter = SolrAdapter(solr_url)
    adapter.delete_by_query(COLLECTION, "*:*")

    doc = _doc(1)
    doc.derived.text_vector = [0.1] * 384
    adapter.upsert([doc], COLLECTION)
    adapter.commit(COLLECTION)

    adapter.patch(doc.doc_id, {"inv_total_i": 0}, COLLECTION)
    adapter.commit(COLLECTION)

    r = httpx.get(
        f"{solr_url}/{COLLECTION}/select",
        params={"q": f'id:"{doc.doc_id}"', "fl": "id,text_vector"},
        timeout=30.0,
    )
    docs = r.json()["response"]["docs"]
    assert docs, "document disappeared after atomic update"
    assert len(docs[0].get("text_vector", [])) == 384, (
        "FINDING: vector lost on atomic update — text_vector must be stored=true"
    )

    adapter.delete_by_query(COLLECTION, "*:*")
