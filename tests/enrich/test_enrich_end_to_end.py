import pathlib

import pytest

from csearch.enrich.embedder import TextEmbedder
from csearch.enrich.orchestrator import EnrichmentOrchestrator
from csearch.fragments.assembler import Assembler
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import Fragment, FragmentStore
from csearch.index.solr import SolrAdapter
from csearch.model.enums import Domain
from csearch.model.plan import RetrievalPlan, VectorStrategy

MODEL_DIR = pathlib.Path("models/multilingual-e5-small-onnx")
pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not (MODEL_DIR / "model.onnx").exists(),
        reason="run ./ops/bin/fetch-models.sh first",
    ),
]

COLLECTION = "catalog_test_v1"
PRECEDENCE = PrecedenceConfig(order={Domain.CATALOG: ["atg"]})


def _catalog_fragment(key: str, sku: str, title: str) -> Fragment:
    return Fragment(
        tenant_id="acme",
        resolution_key=key,
        source_id="atg",
        domain=Domain.CATALOG,
        source_version=1,
        payload={
            "record_type": "simple",
            "product_id": sku,
            "sku": sku,
            "site_id": "US",
            "catalog_id": "master",
            "locale": "en-US",
            "title": {"en-US": title},
            "brand": "Generic",
        },
    )


def test_spanish_query_retrieves_english_product_through_solr(db, solr_url):
    store = FragmentStore(db)
    catalog = [
        ("GTIN:s1", "S1", "Nike Air Zoom Running Shoe"),
        ("GTIN:s2", "S2", "Wireless Bluetooth Headphones"),
        ("GTIN:s3", "S3", "Leather Office Chair"),
    ]
    for key, sku, title in catalog:
        store.put(_catalog_fragment(key, sku, title))

    assembler = Assembler(PRECEDENCE)
    docs = [
        assembler.assemble("acme", key, store.fragments_for_record("acme", key))
        for key, _, _ in catalog
    ]
    assert all(d is not None for d in docs)

    embedder = TextEmbedder(MODEL_DIR)
    docs = EnrichmentOrchestrator([embedder]).run(docs)
    assert all(len(d.derived.text_vector) == 384 for d in docs)

    adapter = SolrAdapter(solr_url)
    adapter.delete_by_query(COLLECTION, "*:*")
    adapter.upsert(docs, COLLECTION)
    adapter.commit(COLLECTION)

    qv = embedder.embed_query("zapatos para correr")
    plan = RetrievalPlan(
        strategies=[VectorStrategy(field="text_vector", topk=10, vector=qv)],
        rows=3,
    )
    rs = adapter.query(plan, COLLECTION)
    assert rs.hits, "no results for the Spanish query"
    assert rs.hits[0].doc_id == "acme!US!S1", (
        f"Spanish query did not rank the shoe first: {[h.doc_id for h in rs.hits]}"
    )

    adapter.delete_by_query(COLLECTION, "*:*")


def test_price_change_triggers_no_re_embedding(db, solr_url):
    """The cost control, proven end to end."""
    store = FragmentStore(db)
    store.put(_catalog_fragment("GTIN:s9", "S9", "Running Shoe"))
    assembler = Assembler(PRECEDENCE)
    doc = assembler.assemble("acme", "GTIN:s9", store.fragments_for_record("acme", "GTIN:s9"))

    class Counting(TextEmbedder):
        calls = 0

        def run(self, batch):
            Counting.calls += 1
            return super().run(batch)

    embedder = Counting(MODEL_DIR)
    orch = EnrichmentOrchestrator([embedder])
    orch.run([doc])
    assert Counting.calls == 1

    store.put(
        Fragment(
            tenant_id="acme",
            resolution_key="GTIN:s9",
            source_id="erp",
            domain=Domain.PRICE,
            source_version=1,
            payload={
                "prices": [{"price_group": "default", "currency": "USD", "list_price": 49.0}]
            },
        )
    )
    doc2 = assembler.assemble("acme", "GTIN:s9", store.fragments_for_record("acme", "GTIN:s9"))
    doc2.meta.enrichment = doc.meta.enrichment
    orch.run([doc2])
    assert Counting.calls == 1, "a price change re-ran the embedder"
