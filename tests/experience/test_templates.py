import pytest

from csearch.experience.registry import default_registry
from csearch.experience.templates import (
    DuplicateTemplateError,
    PageTemplate,
    TemplateRegistry,
    UnknownTemplateError,
    default_templates,
)


def test_every_allowed_widget_is_a_registered_cartridge():
    """The assertion that turns a typo into an ImportError at startup rather
    than a silently empty palette -- the failure a merchandiser cannot diagnose
    and will not report."""
    known = set(default_registry().names())
    for tpl in default_templates().all():
        for zone, allowed in tpl.allowed.items():
            assert set(allowed) <= known, f"{tpl.page_type}/{zone} names unknown widgets"


def test_every_allowed_key_is_a_declared_zone():
    for tpl in default_templates().all():
        assert set(tpl.allowed) <= set(tpl.zones)


def test_a_template_naming_an_unregistered_widget_is_REFUSED():
    """This is the check that makes the test above meaningful: it proves the
    validator would actually fire, rather than the defaults merely happening to
    be correct."""
    with pytest.raises(ValueError, match="no_such_widget"):
        PageTemplate(
            page_type="category", zones=["main"], allowed={"main": ["no_such_widget"]}
        )


def test_a_template_allowing_an_undeclared_zone_is_REFUSED():
    with pytest.raises(ValueError, match="undeclared"):
        PageTemplate(page_type="category", zones=["main"], allowed={"rail": ["banner"]})


def test_a_template_with_no_zones_is_refused():
    """A page_type with no zones has nowhere to put a widget, so the editor
    would render an empty screen with no error."""
    with pytest.raises(ValueError):
        PageTemplate(page_type="category", zones=[])


def test_allows_answers_per_zone():
    tpl = default_templates().get("category")
    assert "banner" in tpl.allows("header")
    assert "banner" not in tpl.allows("main")
    assert tpl.allows("no_such_zone") == []


def test_allows_returns_a_copy_so_a_caller_cannot_mutate_the_template():
    """The registry is process-wide. A view that appended to the returned list
    would change the palette for every later request."""
    tpl = default_templates().get("category")
    tpl.allows("header").append("rich_text")
    assert "rich_text" not in tpl.allows("header")


def test_unknown_page_type_raises_rather_than_returning_none():
    """Returning None would surface as an AttributeError three frames away, in
    a template, with no clue that the page_type was the problem."""
    with pytest.raises(UnknownTemplateError, match="no_such_type"):
        default_templates().get("no_such_type")


def test_every_page_type_in_the_trigger_literal_has_a_template():
    """A page_type a merchandiser can select but not author is a dead end."""
    from typing import get_args

    from csearch.experience.trigger import PageType

    assert set(get_args(PageType)) == set(default_templates().names())


def test_registering_twice_is_refused():
    r = TemplateRegistry()
    tpl = PageTemplate(page_type="search", zones=["main"], allowed={"main": []})
    r.register(tpl)
    with pytest.raises(DuplicateTemplateError):
        r.register(tpl)


def test_registry_is_an_instance_so_a_test_cannot_poison_production():
    r = TemplateRegistry()
    r.register(PageTemplate(page_type="search", zones=["main"], allowed={"main": []}))
    assert r.names() == ["search"]
    assert r is not default_templates()
    assert len(default_templates().names()) > 1


def test_zone_order_is_preserved_because_it_is_the_authoring_order():
    assert default_templates().get("category").zones == [
        "header",
        "left_nav",
        "main",
        "rail",
        "footer",
    ]
