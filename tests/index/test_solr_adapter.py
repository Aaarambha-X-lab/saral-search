import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Price, Scope
from csearch.model.enums import RecordType
from csearch.model.plan import Facet, Filter, LexicalStrategy, RetrievalPlan

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


def _doc(sku: str, title: str, brand: str = "Nike") -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": title}, brand=brand),
        prices=[Price(price_group="default", currency="USD", list_price=100.0)],
    )


@pytest.fixture()
def adapter(solr_url):
    a = SolrAdapter(solr_url)
    a.delete_by_query(COLLECTION, "*:*")
    yield a
    a.delete_by_query(COLLECTION, "*:*")


def test_upsert_then_query_returns_the_document(adapter):
    adapter.upsert([_doc("S1", "Running Shoe")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 3.0}, query="running")]
    )
    rs = adapter.query(plan, COLLECTION)
    assert rs.total == 1
    assert rs.hits[0].doc_id == "acme!US!S1"


def test_filter_narrows_results(adapter):
    adapter.upsert([_doc("S1", "Running Shoe"), _doc("S2", "Trail Shoe", "Asics")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")],
        filters=[Filter(field="brand_exact", eq="Asics")],
    )
    assert adapter.query(plan, COLLECTION).total == 1


def test_entitlement_filter_uses_any(adapter):
    d = _doc("S3", "Restricted Item")
    d.eligibility.entitlement_tokens = ["segA"]
    adapter.upsert([_doc("S1", "Public Shoe"), d], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="*")],
        filters=[Filter(field="entitlement_tokens", any=["public"])],
    )
    rs = adapter.query(plan, COLLECTION)
    assert all(h.doc_id != "acme!US!S3" for h in rs.hits)


def test_facets_are_returned(adapter):
    adapter.upsert([_doc("S1", "Running Shoe"), _doc("S2", "Trail Shoe", "Asics")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")],
        facets=[Facet(field="brand_exact", type="terms")],
    )
    rs = adapter.query(plan, COLLECTION)
    assert set(rs.facets["brand_exact"]) == {"Nike", "Asics"}


def test_delete_removes_the_document(adapter):
    adapter.upsert([_doc("S1", "Running Shoe")], COLLECTION)
    adapter.commit(COLLECTION)
    adapter.delete(["acme!US!S1"], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="running")]
    )
    assert adapter.query(plan, COLLECTION).total == 0
