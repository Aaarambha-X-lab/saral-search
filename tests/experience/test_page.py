from csearch.experience.model import Page, PageStatus
from csearch.experience.trigger import PageTrigger


def _page(**over) -> Page:
    base = dict(
        tenant_id="acme",
        site_id="US",
        trigger=PageTrigger(page_type="category", nav_state=("mens",)),
        zones={"top": [{"type": "banner", "headline": "Winter sale"}]},
    )
    base.update(over)
    return Page(**base)


def test_page_id_is_derived_from_the_trigger():
    """The trigger IS the identity. A separate page_id would let two pages claim
    the same trigger, and resolution could then return either one."""
    assert _page().page_id == "category:mens@"


def test_default_status_is_draft():
    """New pages must not go live by being saved. Publishing is an act."""
    assert _page().status == PageStatus.DRAFT


def test_zone_order_is_preserved_within_a_zone():
    page = _page(zones={"top": [
        {"type": "banner", "headline": "first"},
        {"type": "banner", "headline": "second"},
    ]})
    assert [c["headline"] for c in page.zones["top"]] == ["first", "second"]


def test_empty_zones_are_allowed():
    assert _page(zones={}).zones == {}
