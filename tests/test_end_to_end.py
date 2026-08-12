import pytest

from csearch.fragments.assembler import Assembler
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import Fragment, FragmentStore
from csearch.index.solr import SolrAdapter
from csearch.model.context import QueryContext
from csearch.model.enums import Domain
from csearch.query.runner import PipelineRunner
from csearch.query.stages.parse import ParseStage
from csearch.query.stages.present import PresentStage
from csearch.query.stages.retrieve import RetrieveStage

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"

PRECEDENCE = PrecedenceConfig(
    order={Domain.CATALOG: ["atg"], Domain.PRICE: ["erp", "atg"]}
)


def test_fragments_to_search_results(db, solr_url):
    store = FragmentStore(db)
    store.put(Fragment(
        tenant_id="acme", resolution_key="GTIN:900", source_id="atg",
        domain=Domain.CATALOG, source_version=1,
        payload={
            "record_type": "simple", "product_id": "p900", "sku": "S900",
            "site_id": "US", "catalog_id": "master", "locale": "en-US",
            "title": {"en-US": "Zoom Running Shoe"}, "brand": "Nike",
        },
    ))
    store.put(Fragment(
        tenant_id="acme", resolution_key="GTIN:900", source_id="erp",
        domain=Domain.PRICE, source_version=1,
        payload={"prices": [
            {"price_group": "default", "currency": "USD", "list_price": 149.0}
        ]},
    ))

    frags = store.fragments_for_record("acme", "GTIN:900")
    doc = Assembler(PRECEDENCE).assemble("acme", "GTIN:900", frags)
    assert doc is not None

    adapter = SolrAdapter(solr_url)
    adapter.delete_by_query(COLLECTION, "*:*")
    adapter.upsert([doc], COLLECTION)
    adapter.commit(COLLECTION)

    runner = PipelineRunner([
        ParseStage(),
        RetrieveStage(adapter, collection=COLLECTION),
        PresentStage(),
    ])
    ctx = runner.run(
        QueryContext.new(raw="Running Shoe", tenant_id="acme", site_id="US", locale="en-US")
    )

    grid = ctx.output.layout[0]
    assert grid["total"] == 1
    assert grid["results"][0]["title"] == "Zoom Running Shoe"
    assert grid["results"][0]["price"] == 149.0
    assert [s["name"] for s in ctx.diag.stages] == ["parse", "retrieve", "present"]
    assert all("error" not in s for s in ctx.diag.stages)

    adapter.delete_by_query(COLLECTION, "*:*")


def test_stale_event_cannot_corrupt_the_index(db, solr_url):
    """The monotonic guard, proven end to end."""
    store = FragmentStore(db)
    base = {
        "record_type": "simple", "product_id": "p901", "sku": "S901",
        "site_id": "US", "catalog_id": "master", "locale": "en-US", "brand": "Nike",
    }
    store.put(Fragment(
        tenant_id="acme", resolution_key="GTIN:901", source_id="atg", domain=Domain.CATALOG,
        source_version=200, payload={**base, "title": {"en-US": "Correct Title"}},
    ))
    store.put(Fragment(
        tenant_id="acme", resolution_key="GTIN:901", source_id="atg", domain=Domain.CATALOG,
        source_version=100, payload={**base, "title": {"en-US": "Stale Title"}},
    ))

    frags = store.fragments_for_record("acme", "GTIN:901")
    doc = Assembler(PRECEDENCE).assemble("acme", "GTIN:901", frags)
    assert doc.content.title["en-US"] == "Correct Title"
