"""A product outside its effectivity window must not be returned.

`effective_from` and `effective_to` were DECLARED in the Solr schema and
populated by nothing until 2026-08-16, then populated and read by nothing. So
product-level scheduling has looked supported at the model, the mapper and the
schema, and done nothing at any of them.

That is the same shape as `exclude_from_search_b`, which was mapped, indexed
"because it is filtered on", and never filtered on -- so a merchandiser's hidden
product came back from search. Found by the unused-field audit, which exists
because that shape recurs.
"""

from datetime import UTC, datetime, timedelta

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType
from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"
TENANT = "efftest"
NOW = datetime.now(UTC)


def product(sku: str, start=None, end=None) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id=TENANT, site_id="US", catalog_id="master",
                    locale="en-US", effective_from=start, effective_to=end),
        content=Content(title={"en-US": "Zenith Widget"}, brand="Acme"),
    )


@pytest.fixture
def adapter(solr_url):
    a = SolrAdapter(solr_url)
    try:
        a.build_projection(COLLECTION, "catalog")
    except Exception:
        pass
    a.upsert([
        product("ALWAYS"),                                        # no window
        product("LIVE", start=NOW - timedelta(days=1),
                end=NOW + timedelta(days=1)),                     # in window
        product("FUTURE", start=NOW + timedelta(days=7)),         # not yet live
        product("EXPIRED", end=NOW - timedelta(days=7)),          # over
    ], COLLECTION)
    a.commit(COLLECTION)
    yield a
    a.delete_by_query(COLLECTION, f"tenant_id:{TENANT}")


def _search(adapter, **kw) -> set[str]:
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="Zenith")],
        filters=[Filter(field="tenant_id", eq=TENANT)],
        match_mode="any", rows=10, **kw)
    return {h.doc_id.rsplit("!", 1)[-1] for h in adapter.query(plan, COLLECTION).hits}


def test_a_product_whose_window_has_not_opened_is_not_returned(adapter):
    assert "FUTURE" not in _search(adapter)


def test_an_EXPIRED_product_is_not_returned(adapter):
    assert "EXPIRED" not in _search(adapter)


def test_a_product_inside_its_window_IS_returned(adapter):
    assert "LIVE" in _search(adapter)


def test_a_product_with_NO_window_is_returned(adapter):
    """🔴 The trap the exclusion filter already paid for. A document with no
    value must not be dropped -- treating "unmarked" as "expired" would empty a
    catalogue where nobody uses scheduling, which is most of them."""
    assert "ALWAYS" in _search(adapter)


def test_preview_can_see_products_outside_their_window(adapter):
    """A merchandiser scheduling a campaign has to see what they scheduled.
    Same shape as include_excluded and PageResolver's include_drafts: default
    False so a shopper can never reach it, one explicit opt-in."""
    everything = _search(adapter, include_out_of_window=True)
    assert {"FUTURE", "EXPIRED"} <= everything


def test_the_default_is_to_ENFORCE_the_window(adapter):
    """Stated as its own test because the default IS the behaviour. A plan built
    without thinking about scheduling must still respect it."""
    assert RetrievalPlan().include_out_of_window is False


def test_effectivity_is_independent_of_the_merchandiser_exclusion(adapter):
    """Two different mechanisms: one is a manual hide, the other is a clock.
    Opting into one must not opt into the other, or a preview asking to see
    scheduled items would also surface things a merchandiser deliberately
    hid."""
    plan = RetrievalPlan(include_out_of_window=True)
    assert plan.include_excluded is False
