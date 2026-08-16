"""Recommendations from catalogue STRUCTURE, because there is no behaviour.

Measured on production 2026-08-16: 34 queries all time, zero events. Behavioural
recommendations need ~10,000 sessions and learning-to-rank ~100,000 impressions,
so co-occurrence is not blocked on a DPIA -- it is blocked on there being no
shoppers. A first customer is in the same position on day one.

So: same category, shared attributes, variant siblings. Weaker than co-purchase,
and it must SAY it is weaker rather than be presented as behavioural.
"""

import pytest

from csearch.model.document import CPD, Attribute, Content, Identity, Merchandising, Scope, Taxonomy
from csearch.model.enums import Availability, RecordType
from csearch.recommend.engine import Reason, Recommender


def product(sku, category="cat>a", attrs=(), excluded=False,
            status=Availability.IN_STOCK, product_id=None) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE,
                          product_id=product_id or sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": f"Product {sku}"}, brand="Acme"),
        taxonomy=Taxonomy(primary_category=category),
        attributes=[Attribute(key=k, value=v) for k, v in attrs],
        merchandising=Merchandising(exclude_from_search=excluded),
        availability=__import__("csearch.model.document", fromlist=["AvailabilityBlock"])
            .AvailabilityBlock(status=status, inventory_total=0 if status != Availability.IN_STOCK else 5),
    )


@pytest.fixture
def catalogue():
    return [
        product("SEED",  "boots", [("colour", "brown"), ("material", "leather")]),
        product("SAME",  "boots", [("colour", "brown"), ("material", "leather")]),
        product("CLOSE", "boots", [("colour", "black"), ("material", "leather")]),
        product("FAR",   "hats",  [("colour", "brown")]),
        product("HIDDEN", "boots", [("colour", "brown")], excluded=True),
        product("GONE",  "boots", [("colour", "brown")],
                status=Availability.OUT_OF_STOCK),
    ]


@pytest.fixture
def rec(catalogue):
    return Recommender(catalogue)


def _skus(results):
    return [r.doc_id.rsplit("!", 1)[-1] for r in results]


def test_a_structurally_similar_product_is_recommended(rec):
    assert "SAME" in _skus(rec.similar("acme", "acme!US!SEED"))


def test_the_seed_is_never_recommended_to_itself(rec):
    """It looks like a bug to a shopper and wastes a slot."""
    assert "SEED" not in _skus(rec.similar("acme", "acme!US!SEED"))


def test_more_shared_attributes_ranks_higher(rec):
    """SAME shares colour AND material; CLOSE shares only material. A recommender
    that cannot tell them apart is returning the category, not a recommendation."""
    out = _skus(rec.similar("acme", "acme!US!SEED"))
    assert out.index("SAME") < out.index("CLOSE")


def test_a_different_category_ranks_below_the_same_category(rec):
    out = _skus(rec.similar("acme", "acme!US!SEED", limit=10))
    assert out.index("SAME") < out.index("FAR")


def test_an_excluded_product_is_never_recommended(rec):
    """The same boundary search, autocomplete and the agent tools honour --
    and search itself was found not honouring it on 2026-08-16."""
    assert "HIDDEN" not in _skus(rec.similar("acme", "acme!US!SEED", limit=10))


def test_an_out_of_stock_product_is_never_recommended(rec):
    """Recommending something unbuyable is worse than recommending nothing."""
    assert "GONE" not in _skus(rec.similar("acme", "acme!US!SEED", limit=10))


def test_recommendations_do_not_cross_a_tenant_boundary(rec):
    assert rec.similar("globex", "acme!US!SEED") == []


def test_an_unknown_seed_returns_nothing_rather_than_the_catalogue(rec):
    assert rec.similar("acme", "acme!US!NOPE") == []


def test_every_recommendation_says_it_is_STRUCTURAL_not_behavioural(rec):
    """🔴 The honesty requirement. Presented as behavioural, a structural
    recommendation is a claim about shoppers nobody measured."""
    out = rec.similar("acme", "acme!US!SEED")
    assert out
    assert all(r.reason is Reason.CATALOGUE_STRUCTURE for r in out)


def test_every_recommendation_explains_WHY_in_words(rec):
    """Same rule as the facet recommender: a merchandiser asking "why this one?"
    gets an answer, not a score."""
    for r in rec.similar("acme", "acme!US!SEED"):
        assert r.explanation
        assert "categor" in r.explanation or "share" in r.explanation


def test_the_limit_is_respected(rec):
    assert len(rec.similar("acme", "acme!US!SEED", limit=1)) == 1
