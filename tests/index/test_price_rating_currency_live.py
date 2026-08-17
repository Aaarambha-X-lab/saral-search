"""Price, currency and rating -- indexed, filtered, sorted and DISPLAYED.

These three fields shipped and, until this file, no value had ever flowed
through them end to end. They were covered at the edges -- `test_plan` builds a
SortClause naming `rating_bayes_f`, `test_fast_lane` proves Lane B *refuses*
`price_flt_f_*`, `test_contract` asserts its declared shape -- and nothing in
between ever put a number in Solr and asked for it back.

So the tests assert VALUES and ORDER, never counts alone. A price filter that
returns "some documents" proves nothing; the question is whether it returns the
right SKUs and rejects the others.

The two facts worth knowing, both found by writing this file:

1. **The filter price and the display price were different numbers.** Filters
   read `sale_price or list_price`; `display_min_s` read `prices[0].list_price`.
   A product on sale at 50 filtered into a 20-120 band and then rendered "100".
2. **The display price depended on feed order.** `prices[0]` is whichever price
   group the feed happened to list first, so a catalogue with trade pricing
   showed the trade price to the public if the trade group arrived first.

Both reached the shopper (`query/stages/present.py`) and the agent API
(`capability/tools.py`).
"""

import json

import pytest

from csearch.index.mapping import cpd_to_solr_doc
from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Price, Scope, Signals
from csearch.model.enums import RecordType
from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan, SortClause

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


def _doc(sku: str, prices: list[Price], rating: float | None = None) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                    locale="en-US"),
        # One shared noun so a single query retrieves the whole set and the
        # ordering assertions are about price, not relevance.
        content=Content(title={"en-US": f"widget {sku}"}, brand="Acme"),
        prices=prices,
        signals=Signals(rating_bayesian=rating) if rating is not None else Signals(),
    )


def _usd(group: str, list_price: float, sale: float | None = None) -> Price:
    return Price(price_group=group, currency="USD", list_price=list_price,
                 sale_price=sale)


# A: plain cheap.  B: ON SALE -- list 100, sells at 50.  C: plain expensive.
# D: priced in EUR.  E: public 500, trade 20 -- the B2B contract-pricing shape.
CATALOGUE = [
    _doc("A", [_usd("default", 10.0)], rating=4.8),
    _doc("B", [_usd("default", 100.0, sale=50.0)], rating=3.1),
    _doc("C", [_usd("default", 200.0)], rating=4.2),
    _doc("D", [Price(price_group="default", currency="EUR", list_price=75.0)]),
    _doc("E", [_usd("default", 500.0), _usd("trade", 20.0)]),
]


@pytest.fixture()
def priced(solr_url):
    a = SolrAdapter(solr_url)
    a.delete_by_query(COLLECTION, "*:*")
    a.upsert(CATALOGUE, COLLECTION)
    a.commit(COLLECTION)
    yield a
    a.delete_by_query(COLLECTION, "*:*")


def _skus(rs) -> list[str]:
    return [h.doc_id.rsplit("!", 1)[-1] for h in rs.hits]


def _plan(**kw) -> RetrievalPlan:
    return RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="widget")],
        **kw,
    )


def test_the_whole_catalogue_is_retrievable(priced):
    """Guards every other test here: if the shared query stopped matching, the
    filter assertions below would pass by returning nothing."""
    assert sorted(_skus(priced.query(_plan(), COLLECTION))) == ["A", "B", "C", "D", "E"]


def test_a_price_band_selects_exactly_the_products_inside_it(priced):
    """B costs 50 because it is ON SALE; its list price of 100 is outside the
    band. So this also proves the SALE price is what filters."""
    rs = priced.query(
        _plan(filters=[Filter(field="price_flt_f_default", gte=20.0, lte=120.0)]),
        COLLECTION,
    )
    assert sorted(_skus(rs)) == ["B", "D"]


def test_sorting_by_price_orders_the_whole_catalogue(priced):
    """Ascending and descending must be exact reverses. Asserting only one
    direction would pass against a sort that silently did nothing, since the
    insertion order happens to be cheapest-first."""
    asc = _skus(priced.query(
        _plan(sort_stack=[SortClause(module="static", field="price_flt_f_default",
                                     direction="asc")]), COLLECTION))
    desc = _skus(priced.query(
        _plan(sort_stack=[SortClause(module="static", field="price_flt_f_default",
                                     direction="desc")]), COLLECTION))
    assert asc == ["A", "B", "D", "C", "E"]
    assert desc == list(reversed(asc))


def test_currency_separates_a_multi_currency_catalogue(priced):
    """D is 75 EUR. Without a currency filter it lands in a USD band, because
    a price field holds a NUMBER and knows nothing about its unit."""
    band = [Filter(field="price_flt_f_default", gte=20.0, lte=120.0)]
    assert "D" in _skus(priced.query(_plan(filters=band), COLLECTION))

    usd = priced.query(
        _plan(filters=[*band, Filter(field="currency", eq="USD")]), COLLECTION)
    assert sorted(_skus(usd)) == ["B"]


def test_rating_sorts_best_first(priced):
    """Only three products carry a rating; the unrated two must not be
    promoted above them by a missing value sorting as zero-or-infinity."""
    rs = priced.query(
        _plan(sort_stack=[SortClause(module="static", field="rating_bayes_f",
                                     direction="desc")]), COLLECTION)
    assert _skus(rs)[:3] == ["A", "C", "B"]


def test_price_groups_are_independent(priced):
    """The contract-pricing shape: E is 500 to the public and 20 on trade
    terms. The same band must find it in one group and not the other."""
    cheap = [Filter(field="price_flt_f_trade", gte=10.0, lte=30.0)]
    assert _skus(priced.query(_plan(filters=cheap), COLLECTION)) == ["E"]

    public = [Filter(field="price_flt_f_default", gte=10.0, lte=30.0)]
    assert _skus(priced.query(_plan(filters=public), COLLECTION)) == ["A"]


# --- what the shopper is SHOWN, which is a separate question -----------------

def _display(doc: CPD) -> dict:
    return json.loads(cpd_to_solr_doc(doc)["display_min_s"])


def test_the_displayed_price_is_the_price_that_filtered(priced):
    """B filters into a 20-120 band at its sale price of 50. Rendering "100"
    next to that is the shopper seeing a different number from the one the
    search used -- and it is the sale, so it is the worse direction to get
    wrong."""
    d = _display(CATALOGUE[1])
    assert d["price"] == 50.0
    assert d["list_price"] == 100.0, "the struck-through original must survive"


def test_the_displayed_price_carries_its_currency(priced):
    """75 is not a price. 75 EUR is."""
    assert _display(CATALOGUE[3])["currency"] == "EUR"


def test_the_displayed_price_does_not_depend_on_feed_order(priced):
    """E has a public price and a trade price. Which one a shopper sees must
    not be decided by which group the feed serialised first."""
    public_first = _display(_doc("E", [_usd("default", 500.0), _usd("trade", 20.0)]))
    trade_first = _display(_doc("E", [_usd("trade", 20.0), _usd("default", 500.0)]))
    assert public_first == trade_first
    assert public_first["price"] == 500.0, "the DEFAULT group is the public price"
