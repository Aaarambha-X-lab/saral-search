"""A merchandiser's exclusion must actually exclude.

MEASURED 2026-08-16: it did not. `exclude_from_search_b` was written to the
index, declared `indexed="true"` "because it is filtered on", and given
docValues so an atomic update could not destroy it -- and **nothing ever added
the filter query**. A product marked excluded was returned by search.

The schema comment names the exact symptom as the reason the field exists:

    Modelled on CPD since day one but never mapped or indexed, so a
    merchandiser could set exclude_from_search and watch the product keep
    appearing.

The mapping half was fixed. The query half was not, so the symptom survived the
fix that was supposed to remove it.
"""

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Merchandising, Scope
from csearch.model.enums import RecordType
from csearch.model.plan import LexicalStrategy, RetrievalPlan

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"
TENANT = "excltest"


def product(sku: str, excluded: bool) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id=TENANT, site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "Zarquon Widget"}, brand="Acme"),
        merchandising=Merchandising(exclude_from_search=excluded),
    )


@pytest.fixture
def adapter(solr_url):
    a = SolrAdapter(solr_url)
    try:
        a.build_projection(COLLECTION, "catalog")
    except Exception:
        pass
    a.upsert([product("KEEP", False), product("HIDDEN", True)], COLLECTION)
    a.commit(COLLECTION)
    yield a
    a.delete_by_query(COLLECTION, f"tenant_id:{TENANT}")


def _search(adapter, **kw) -> list[str]:
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="Zarquon")],
        match_mode="any", rows=10, **kw)
    return [h.doc_id for h in adapter.query(plan, COLLECTION).hits]


def test_an_excluded_product_is_not_returned(adapter):
    """The defect, as a test."""
    assert f"{TENANT}!US!HIDDEN" not in _search(adapter), (
        "a product the merchandiser excluded from search was returned by search"
    )


def test_a_normal_product_IS_returned(adapter):
    """The guard on the guard. Without this, an exclusion filter that matched
    everything would pass the test above and break the catalogue."""
    assert f"{TENANT}!US!KEEP" in _search(adapter)


def test_preview_can_see_excluded_products_deliberately(adapter):
    """The same shape as PageResolver.resolve(include_drafts=True): default
    False so a shopper can never reach it, and one explicit opt-in for the
    workbench, which has to show a merchandiser what they hid."""
    assert f"{TENANT}!US!HIDDEN" in _search(adapter, include_excluded=True)


def test_the_default_is_to_exclude(adapter):
    """Stated as its own test because the default IS the security property. A
    plan built without thinking about exclusion must exclude."""
    assert RetrievalPlan().include_excluded is False


def test_a_document_written_before_the_field_existed_is_still_returned(adapter):
    """A pure negative filter must not drop documents that lack the field.

    The mapper writes exclude_from_search_b unconditionally for exactly this
    reason -- "a missing exclude_from_search_b would make
    fq=-exclude_from_search_b:true treat old and new documents differently" --
    but an index rebuilt from an older mapper can still hold documents without
    it, and those are not excluded, they are unmarked.
    """
    adapter._client.post(
        f"{adapter._base}/{COLLECTION}/update?commit=true",
        json=[{"id": f"{TENANT}!US!LEGACY", "tenant_id": TENANT,
               "title_en": "Zarquon Widget"}],
    ).raise_for_status()
    assert f"{TENANT}!US!LEGACY" in _search(adapter), (
        "a document with no exclude_from_search_b value was dropped; the filter "
        "is excluding 'unmarked' as though it meant 'excluded'"
    )
