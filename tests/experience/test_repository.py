from csearch.experience.model import Page
from csearch.experience.repository import PageRepository
from csearch.experience.trigger import PageTrigger


def test_in_memory_repository_satisfies_the_protocol(pages_repo):
    """A second, non-Postgres implementation. If only one thing ever satisfied
    the Protocol, nothing would tell us whether the interface was drawn in the
    right place."""
    assert isinstance(pages_repo, PageRepository)


def test_a_class_missing_a_method_does_not_satisfy_it():
    """A runtime_checkable Protocol that everything passes proves nothing. This
    is the assertion that keeps the check discriminating."""

    class Partial:
        def get_by_trigger(self, tenant_id, site_id, trigger):
            return None

    assert not isinstance(Partial(), PageRepository)


def test_in_memory_repository_scopes_by_tenant_and_site(pages_repo):
    trig = PageTrigger(page_type="category", nav_state=("mens",))
    pages_repo.put(Page(tenant_id="acme", site_id="US", trigger=trig))
    assert pages_repo.get_by_trigger("rival", "US", trig) is None
    assert pages_repo.get_by_trigger("acme", "EU", trig) is None
    assert pages_repo.get_by_trigger("acme", "US", trig) is not None
