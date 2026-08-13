import pytest
from tests.conftest import InMemoryPageRepository

from csearch.audit.model import Actor
from csearch.experience.model import Page
from csearch.experience.registry import default_registry
from csearch.experience.service import PageService
from csearch.experience.trigger import PageTrigger

TRIGGER = PageTrigger(page_type="category", nav_state=("mens",))
AJAY = Actor.workbench("ajay")


def _page(zones):
    return Page(tenant_id="acme", site_id="US", trigger=TRIGGER, zones=zones)


def _service(repo):
    return PageService(repo, default_registry())


def test_save_writes_a_valid_page():
    repo = InMemoryPageRepository()
    _service(repo).save(actor=AJAY, page=_page({"main": [{"type": "banner", "headline": "Sale"}]}))
    assert repo.get_by_trigger("acme", "US", TRIGGER) is not None


def test_save_refuses_an_unknown_cartridge_and_writes_NOTHING():
    """Asserting the store is still empty is what makes this a real test.

    A version that only asserted the raise would pass even if save() validated
    AFTER writing -- which is the one implementation that would leave exactly the
    broken page this class exists to refuse.
    """
    repo = InMemoryPageRepository()
    with pytest.raises(ValueError):
        _service(repo).save(actor=AJAY, page=_page({"main": [{"type": "no_such_widget"}]}))
    assert repo.get_by_trigger("acme", "US", TRIGGER) is None


def test_save_refuses_a_boost_of_factor_one_and_writes_NOTHING():
    """A no-op that looks configured. The model refuses it; this proves the
    service surfaces that rather than swallowing it."""
    repo = InMemoryPageRepository()
    with pytest.raises(ValueError):
        _service(repo).save(
            actor=AJAY,
            page=_page(
                {
                    "main": [
                        {"type": "boost_bury", "field": "brand", "value": "acme", "factor": 1.0}
                    ]
                }
            )
        )
    assert repo.get_by_trigger("acme", "US", TRIGGER) is None


def test_save_refuses_an_empty_pin_list():
    """min_length=1 on PinnedProductsWidget: a pin widget with nothing pinned
    renders nothing and reports no error."""
    repo = InMemoryPageRepository()
    with pytest.raises(ValueError):
        _service(repo).save(
            actor=AJAY, page=_page({"main": [{"type": "pinned_products", "doc_ids": []}]})
        )
    assert repo.get_by_trigger("acme", "US", TRIGGER) is None


def test_the_error_names_the_zone_and_index():
    """'A cartridge is invalid' is not actionable on a page carrying twenty."""
    repo = InMemoryPageRepository()
    with pytest.raises(ValueError, match=r"zone 'rail' item 1"):
        _service(repo).save(
            actor=AJAY,
            page=_page(
                {
                    "rail": [
                        {"type": "banner", "headline": "fine"},
                        {"type": "banner"},  # headline missing
                    ]
                }
            )
        )


def test_delete_goes_through_the_service_too():
    repo = InMemoryPageRepository()
    svc = _service(repo)
    svc.save(actor=AJAY, page=_page({}))
    svc.delete("acme", "US", TRIGGER, actor=AJAY)
    assert repo.get_by_trigger("acme", "US", TRIGGER) is None


def test_the_actor_is_REQUIRED_not_defaulted():
    """A default actor would make "we could not determine who" indistinguishable
    from a real one, which is the single thing an audit trail must never do.

    Pinned as a test because a default is exactly the kind of convenience that
    gets added later to unblock one call site.
    """
    import inspect

    signature = inspect.signature(PageService.save)
    assert signature.parameters["actor"].default is inspect.Parameter.empty

    repo = InMemoryPageRepository()
    with pytest.raises(TypeError):
        _service(repo).save(_page({}))


def test_the_actor_reaches_the_STORE_not_just_the_service():
    """A service that accepted an actor and dropped it would pass every test
    above while recording nothing."""
    repo = InMemoryPageRepository()
    _service(repo).save(actor=AJAY, page=_page({}))
    assert repo.audited == [("put", "category:mens@", AJAY)]
