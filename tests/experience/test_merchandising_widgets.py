"""Merchandising as widgets, not as rule effects.

In Endeca a merchandiser pinned products and boosted brands BY PLACING A WIDGET
ON A PAGE, and one page could carry several. That is why these live in the
widget registry rather than as Effect kinds, and why composition is a property
of a page rather than of the rule engine (behaviour model §4).
"""

import pytest
from pydantic import ValidationError

from csearch.experience.model import BoostBuryWidget, Page, PinnedProductsWidget
from csearch.experience.registry import default_registry, validate_page
from csearch.experience.trigger import PageTrigger


def test_pinned_products_preserves_the_authored_order():
    """Order is the merchandiser's intent, so it is a list and not a set."""
    w = PinnedProductsWidget(doc_ids=["acme!US!S2", "acme!US!S1"])
    assert w.doc_ids == ["acme!US!S2", "acme!US!S1"]


def test_pinning_nothing_is_an_error():
    """A pin widget with no products renders nothing and reports no error, so
    it has to fail when it is written."""
    with pytest.raises(ValidationError):
        PinnedProductsWidget(doc_ids=[])


def test_boost_and_bury_are_the_same_widget():
    assert BoostBuryWidget(field="brand_exact", value="Nike", factor=2.0).factor == 2.0
    assert BoostBuryWidget(field="brand_exact", value="Nike", factor=0.5).factor == 0.5


def test_a_factor_of_one_is_refused():
    """A no-op that looks like a configured boost. The merchandiser wondering
    why nothing happened deserves the error at author time."""
    with pytest.raises(ValidationError):
        BoostBuryWidget(field="brand_exact", value="Nike", factor=1.0)


def test_a_negative_or_zero_factor_is_refused():
    with pytest.raises(ValidationError):
        BoostBuryWidget(field="brand_exact", value="Nike", factor=0.0)


def test_both_are_in_the_default_registry():
    assert "pinned_products" in default_registry().names()
    assert "boost_bury" in default_registry().names()


def test_a_page_may_carry_SEVERAL_merchandising_widgets():
    """The composition Endeca actually had: several widgets inside ONE page,
    rather than several rules composing across pages."""
    page = Page(
        tenant_id="acme",
        site_id="US",
        trigger=PageTrigger(page_type="category", nav_state=("mens", "shoes")),
        zones={
            "main": [
                {"type": "pinned_products", "doc_ids": ["acme!US!S1"]},
                {"type": "boost_bury", "field": "brand_exact", "value": "Nike", "factor": 2.0},
                {"type": "boost_bury", "field": "availability_s", "value": "OOS", "factor": 0.1},
            ]
        },
    )
    assert validate_page(page, default_registry()) is page
    assert len(page.zones["main"]) == 3


def test_a_malformed_merchandising_widget_fails_at_author_time():
    page = Page(
        tenant_id="acme",
        site_id="US",
        trigger=PageTrigger(page_type="category"),
        zones={"main": [{"type": "pinned_products", "doc_ids": []}]},
    )
    with pytest.raises(ValueError) as exc:
        validate_page(page, default_registry())
    assert "main" in str(exc.value)
