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


def test_list_all_includes_drafts_but_list_active_still_does_not(db):
    """S2's tree exists partly to show the 'never published' badge, so it needs
    drafts.

    Both assertions matter. If list_active started returning drafts, the query
    pipeline -- which calls it -- would serve unpublished pages to SHOPPERS. So
    this pins that list_active did not widen, not merely that list_all works.
    """
    store = PostgresPageStore(db)
    store.put(_page(page_id="live"))
    store.put(_page(page_id="wip", status=PageStatus.DRAFT))
    store.put(_page(page_id="old", status=PageStatus.ARCHIVED))

    assert [p.trigger.nav_state[0] for p in store.list_all("acme", "US")] == [
        "live",
        "old",
        "wip",
    ]
    assert [p.trigger.nav_state[0] for p in store.list_active("acme", "US")] == ["live"]


def test_list_all_is_scoped_to_tenant_and_site(db):
    """Trap #8: the tenant filter is a security boundary, and the tenancy tests
    once covered rules but not products."""
    store = PostgresPageStore(db)
    store.put(_page())
    store.put(_page(tenant_id="rival", page_id="theirs"))
    assert [p.trigger.nav_state[0] for p in store.list_all("rival", "US")] == ["theirs"]
    assert store.list_all("acme", "EU") == []


def test_delete_removes_only_the_named_page(db):
    store = PostgresPageStore(db)
    store.put(_page(page_id="a"))
    store.put(_page(page_id="b"))
    store.delete("acme", "US", _trig("a"))
    assert store.get_by_trigger("acme", "US", _trig("a")) is None
    assert store.get_by_trigger("acme", "US", _trig("b")) is not None


def test_delete_is_scoped_to_tenant(db):
    """A delete that ignored tenancy would let one customer remove another's
    pages -- the write-side of trap #8."""
    store = PostgresPageStore(db)
    store.put(_page())
    store.delete("rival", "US", _trig("winter"))
    assert store.get_by_trigger("acme", "US", _trig("winter")) is not None


def test_delete_of_an_absent_page_is_not_an_error(db):
    """Idempotent: a merchandiser double-clicking delete should not see a 500."""
    PostgresPageStore(db).delete("acme", "US", _trig("never-existed"))
