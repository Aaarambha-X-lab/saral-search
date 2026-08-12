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


def test_blue_green_alias_swap(adapter, solr_url):
    """Zero-downtime reindex: build v2, verify, repoint alias, drop v1.

    NOTE: Solr refuses DELETE on a collection that is still referenced by an
    alias ("Collection : X is part of aliases: [...], remove or modify the
    aliases before removing this collection" — HTTP 400, confirmed live).
    SolrAdapter has no delete_alias method (build_projection/swap_alias/
    drop_collection only), so this test drops the alias via a raw admin call
    before the final drop_collection, and a try/finally guarantees no stray
    alias or catalog_bg_v* collection survives a failed run.
    """
    import httpx

    alias = "catalog_bg_test"
    v1, v2 = "catalog_bg_v1", "catalog_bg_v2"

    def _delete_alias():
        httpx.get(
            f"{solr_url}/admin/collections",
            params={"action": "DELETEALIAS", "name": alias},
        )

    _delete_alias()
    for c in (v1, v2):
        try:
            adapter.drop_collection(c)
        except Exception:
            pass

    try:
        adapter.build_projection(v1, "catalog")
        adapter.upsert([_doc("OLD", "Old Shoe")], v1)
        adapter.commit(v1)
        adapter.swap_alias(alias, v1)

        plan = RetrievalPlan(strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")])
        assert adapter.query(plan, alias).hits[0].doc_id == "acme!US!OLD"

        adapter.build_projection(v2, "catalog")
        adapter.upsert([_doc("NEW", "New Shoe")], v2)
        adapter.commit(v2)
        adapter.swap_alias(alias, v2)

        assert adapter.query(plan, alias).hits[0].doc_id == "acme!US!NEW"

        adapter.drop_collection(v1)
        assert adapter.query(plan, alias).total == 1

        _delete_alias()
        adapter.drop_collection(v2)
    finally:
        _delete_alias()
        for c in (v1, v2):
            try:
                adapter.drop_collection(c)
            except Exception:
                pass
