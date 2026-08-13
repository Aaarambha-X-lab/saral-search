"""Generated widget forms.

These tests are the check that spec D2 is holding: if the forms ever stop
agreeing with the pydantic models, one of these fails rather than a merchandiser
discovering it.
"""

import pytest

from csearch.experience.registry import UnknownCartridgeError, default_registry
from csearch.workbench.forms import form_for_payload, widget_form_class


def test_a_generated_form_carries_the_models_required_fields():
    form = widget_form_class("banner")()
    assert form.fields["headline"].required
    assert not form.fields["image_url"].required


def test_type_is_not_a_field_the_merchandiser_can_set():
    """It identifies the cartridge; it is not a choice."""
    assert "type" not in widget_form_class("banner")().fields


def test_the_form_refuses_what_the_MODEL_refuses():
    """The payoff for generating rather than re-declaring: BoostBuryWidget's
    "factor 1.0 is a no-op" rule reaches the screen without being restated.

    If this fails, the form and the model have drifted -- which is the exact
    failure spec D2 exists to prevent.
    """
    form_class = widget_form_class("boost_bury")
    assert not form_class(
        data={"field": "brand", "value": "acme", "factor": "1.0"}
    ).is_valid()
    assert form_class(data={"field": "brand", "value": "acme", "factor": "1.5"}).is_valid()


def test_the_factor_error_explains_itself():
    form = widget_form_class("boost_bury")(
        data={"field": "brand", "value": "acme", "factor": "1.0"}
    )
    form.is_valid()
    assert "no-op" in str(form.errors)


def test_a_negative_factor_is_refused():
    """gt=0.0 on the model: a negative multiplier is not a bury, it is nonsense."""
    assert not widget_form_class("boost_bury")(
        data={"field": "brand", "value": "acme", "factor": "-1"}
    ).is_valid()


def test_doc_ids_round_trips_as_an_ORDERED_list():
    form = widget_form_class("pinned_products")(data={"doc_ids": "a!b!c\nd!e!f"})
    assert form.is_valid(), form.errors
    assert form.to_payload()["doc_ids"] == ["a!b!c", "d!e!f"]


def test_doc_ids_drops_blank_lines_rather_than_storing_empties():
    form = widget_form_class("pinned_products")(data={"doc_ids": "a!b!c\n\n  \nd!e!f\n"})
    assert form.is_valid(), form.errors
    assert form.to_payload()["doc_ids"] == ["a!b!c", "d!e!f"]


def test_an_empty_pin_list_is_refused():
    """min_length=1 on the model: a pin widget with nothing pinned renders
    nothing and reports no error."""
    assert not widget_form_class("pinned_products")(data={"doc_ids": ""}).is_valid()


def test_whitespace_only_doc_ids_is_refused_too():
    """A test that accepted "\\n\\n" would prove nothing -- CharField's notion of
    empty is the empty string."""
    assert not widget_form_class("pinned_products")(data={"doc_ids": "\n\n  \n"}).is_valid()


def test_optional_fields_are_omitted_from_the_payload_not_stored_as_null():
    form = widget_form_class("banner")(data={"headline": "Sale"})
    assert form.is_valid(), form.errors
    assert form.to_payload() == {"type": "banner", "headline": "Sale"}


def test_the_payload_carries_its_type():
    form = widget_form_class("rich_text")(data={"html": "<p>hi</p>"})
    assert form.is_valid()
    assert form.to_payload()["type"] == "rich_text"


def test_a_missing_required_field_reports_against_that_FIELD():
    """Not as one form-wide pydantic error: a merchandiser needs to know which
    box to fill in."""
    form = widget_form_class("banner")(data={})
    assert not form.is_valid()
    assert "headline" in form.errors


def test_every_registered_cartridge_can_produce_a_form():
    """Adding a cartridge type must not silently produce an unusable screen."""
    for name in default_registry().names():
        form = widget_form_class(name)()
        assert form.fields, f"{name} generated a form with no fields"


def test_an_unknown_type_raises_rather_than_producing_an_empty_form():
    with pytest.raises(UnknownCartridgeError):
        widget_form_class("no_such_widget")


def test_a_stored_payload_comes_back_into_a_filled_form():
    form = form_for_payload(
        {"type": "product_carousel", "title": "Picks", "doc_ids": ["a", "b"]}
    )
    assert form.initial["title"] == "Picks"
    # BoundField.value() applies prepare_value, so the list arrives in the
    # textarea one per line -- which is how it is edited and reordered.
    assert form["doc_ids"].value() == "a\nb"


def test_a_round_trip_through_the_form_preserves_the_payload():
    """Store -> render -> submit -> store must be an identity, or editing one
    field would quietly drop another."""
    original = {"type": "banner", "headline": "Sale", "cta_url": "/sale", "cta_label": "Go"}
    initial = form_for_payload(original).initial
    resubmitted = widget_form_class("banner")(data=initial)
    assert resubmitted.is_valid(), resubmitted.errors
    assert resubmitted.to_payload() == original
