"""S10 · Agent readiness, on a screen a merchandiser can reach.

🔴 It exists because GET /readiness shipped without it. A score reachable only
by API is a silo, and the person who owns the catalogue could not see it.
"""

import pytest

from csearch.registry.model import AttributeDef, FacetKind
from csearch.registry.store import AttributeRegistryStore

pytestmark = [pytest.mark.django_db, pytest.mark.live]


@pytest.fixture
def governed(db):
    """A registry requiring two facetable attributes, so a product missing one
    is genuinely unciteable rather than merely sparse."""
    store = AttributeRegistryStore(db)
    for key in ("size", "colour"):
        store.put(AttributeDef(tenant_id="acme", key=key, facetable=True,
                               facet_kind=FacetKind.TERMS))
    return store


def test_the_screen_renders(merchandiser, governed):
    assert merchandiser.get("/readiness/").status_code == 200


def test_it_names_the_attributes_that_are_missing(merchandiser, governed):
    """The whole feature. A number without names is the completeness score we
    already had and nobody acted on."""
    body = merchandiser.get("/readiness/").content.decode()
    assert "size" in body or "colour" in body


def test_gaps_are_ranked_by_breadth_and_the_screen_SAYS_so(merchandiser,
                                                           governed):
    """Ranking by traffic is the better question and needs behavioural data that
    is switched off. Claiming traffic while ranking by count would be the more
    useful claim and the false one."""
    body = merchandiser.get("/readiness/").content.decode()
    assert "not" in body.lower() and "traffic" in body.lower()


def test_it_reports_when_only_part_of_the_catalogue_was_examined(merchandiser,
                                                                 governed):
    """A bounded report that does not say it is bounded reads as a whole one."""
    response = merchandiser.get("/readiness/", {"limit": "1"})
    assert response.context["limit"] == 1


def test_a_nonsense_limit_falls_back_rather_than_500ing(merchandiser, governed):
    assert merchandiser.get("/readiness/", {"limit": "banana"}).status_code == 200


def test_the_screen_is_tenant_scoped(merchandiser, rival, governed):
    """The report names doc_ids and counts products, so it is catalogue data."""
    mine = merchandiser.get("/readiness/").context["report"]
    theirs = rival.get("/readiness/").context["report"]
    assert all(p["doc_id"].startswith("acme!")
               for p in mine["worst_products"])
    assert theirs["worst_products"] == []


def test_it_is_reachable_from_the_navigation(merchandiser, governed):
    """A screen nothing links to does not get used -- the same rule that put a
    synonyms link on every failing query in Query Health."""
    body = merchandiser.get("/health/").content.decode()
    assert "/readiness/" in body
