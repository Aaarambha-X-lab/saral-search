import pytest
from pydantic import BaseModel

from csearch.experience.model import Page
from csearch.experience.registry import (
    CartridgeRegistry,
    DuplicateCartridgeError,
    UnknownCartridgeError,
    default_registry,
    validate_page,
)
from csearch.experience.trigger import PageTrigger


class VideoCartridge(BaseModel):
    """A type the core knows nothing about. Defined in the TEST on purpose:
    if a new cartridge needs a core edit, this file cannot compile."""

    type: str = "video"
    url: str


def _page(zones) -> Page:
    return Page(
        tenant_id="acme",
        site_id="US",
        trigger=PageTrigger(page_type="category"),
        zones=zones,
    )


def test_default_registry_knows_the_built_ins():
    got = default_registry().validate({"type": "banner", "headline": "Winter sale"})
    assert got.headline == "Winter sale"


def test_a_new_cartridge_type_needs_no_core_edit():
    registry = CartridgeRegistry()
    registry.register("video", VideoCartridge)
    assert registry.validate({"type": "video", "url": "/v.mp4"}).url == "/v.mp4"


def test_registering_a_name_twice_is_an_error():
    """Silent overwrite would let a plugin hijack 'banner' and change what every
    existing page renders, with nothing in any log to say so."""
    registry = CartridgeRegistry()
    registry.register("video", VideoCartridge)
    with pytest.raises(DuplicateCartridgeError):
        registry.register("video", VideoCartridge)


def test_registries_are_isolated_from_each_other():
    """A custom registry must not leak into the default one, or a test would
    change production behaviour."""
    CartridgeRegistry().register("video", VideoCartridge)
    with pytest.raises(UnknownCartridgeError):
        default_registry().validate({"type": "video", "url": "/v.mp4"})


def test_unknown_type_names_the_valid_ones():
    with pytest.raises(UnknownCartridgeError) as exc:
        default_registry().validate({"type": "bannner", "headline": "x"})
    assert "banner" in str(exc.value)


def test_missing_type_is_an_unknown_cartridge_not_a_crash():
    with pytest.raises(UnknownCartridgeError):
        default_registry().validate({"headline": "x"})


def test_validate_page_reports_zone_and_index():
    """'a cartridge is invalid' is not actionable on a page carrying twenty of
    them. The error must say which one."""
    page = _page({"top": [{"type": "banner", "headline": "ok"}, {"type": "bannner"}]})
    with pytest.raises(UnknownCartridgeError) as exc:
        validate_page(page, default_registry())
    assert "top" in str(exc.value) and "1" in str(exc.value)


def test_validate_page_reports_a_malformed_known_cartridge():
    page = _page({"top": [{"type": "banner", "headline": ""}]})
    with pytest.raises(ValueError) as exc:
        validate_page(page, default_registry())
    assert "top" in str(exc.value)


def test_validate_page_accepts_a_valid_page():
    page = _page({"top": [{"type": "banner", "headline": "ok"}]})
    assert validate_page(page, default_registry()) is page


def test_validate_page_uses_the_registry_it_is_given():
    """The whole modularity claim in one assertion: the same page is invalid
    against the default registry and valid against a custom one."""
    page = _page({"top": [{"type": "video", "url": "/v.mp4"}]})
    with pytest.raises(UnknownCartridgeError):
        validate_page(page, default_registry())

    registry = CartridgeRegistry()
    registry.register("video", VideoCartridge)
    assert validate_page(page, registry) is page
