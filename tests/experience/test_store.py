import pytest

from csearch.experience.model import Page, PageStatus
from csearch.experience.repository import PageRepository
from csearch.experience.store import PostgresPageStore
from csearch.experience.trigger import PageTrigger

pytestmark = pytest.mark.live


def _page(page_id: str = "winter", headline: str = "Winter sale", **over) -> Page:
    base = dict(
        trigger=PageTrigger(page_type="category", nav_state=(page_id,)),
        status=PageStatus.ACTIVE,
        tenant_id="acme",
        site_id="US",
        zones={"top": [{"type": "banner", "headline": headline}]},
    )
    base.update(over)
    return Page(**base)


def _trig(name: str) -> PageTrigger:
    return PageTrigger(page_type="category", nav_state=(name,))


def test_store_satisfies_the_repository_protocol(db):
    assert isinstance(PostgresPageStore(db), PageRepository)


def test_put_then_get_round_trips(db):
    store = PostgresPageStore(db)
    store.put(_page())
    got = store.get_by_trigger("acme", "US", _trig("winter"))
    assert got.zones["top"][0]["headline"] == "Winter sale"


def test_put_is_an_upsert(db):
    store = PostgresPageStore(db)
    store.put(_page())
    store.put(_page(headline="Spring sale"))
    got = store.get_by_trigger("acme", "US", _trig("winter"))
    assert got.zones["top"][0]["headline"] == "Spring sale"


def test_get_returns_none_when_absent(db):
    assert PostgresPageStore(db).get_by_trigger("acme", "US", _trig("nope")) is None


def test_pages_are_scoped_to_tenant_and_site(db):
    """The tenant filter is a SECURITY boundary, not tidiness."""
    store = PostgresPageStore(db)
    store.put(_page())
    assert store.get_by_trigger("rival", "US", _trig("winter")) is None
    assert store.get_by_trigger("acme", "EU", _trig("winter")) is None


def test_list_returns_enabled_pages_in_id_order(db):
    store = PostgresPageStore(db)
    store.put(_page(page_id="b"))
    store.put(_page(page_id="a"))
    store.put(_page(page_id="c", status=PageStatus.DRAFT))
    assert [p.trigger.nav_state[0] for p in store.list_active("acme", "US")] == ["a", "b"]


def test_list_is_scoped_to_tenant(db):
    store = PostgresPageStore(db)
    store.put(_page())
    assert store.list_active("rival", "US") == []
