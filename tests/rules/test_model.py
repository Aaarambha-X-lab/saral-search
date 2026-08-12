import pytest
from pydantic import ValidationError

from csearch.rules.model import Condition, Effect, Rule


def test_a_rule_carries_conditions_and_effects():
    rule = Rule(
        rule_id="pin-shoes",
        tenant_id="acme",
        conditions=[Condition(kind="query_is", value="shoes")],
        effects=[Effect(kind="pin", doc_ids=["acme!US!S1"])],
    )
    assert rule.enabled is True
    assert rule.effects[0].kind == "pin"


def test_pin_requires_doc_ids():
    """A pin with nothing to pin is a merchandiser mistake, not a no-op."""
    with pytest.raises(ValidationError):
        Effect(kind="pin")


def test_redirect_requires_a_target():
    with pytest.raises(ValidationError):
        Effect(kind="redirect")


def test_filter_effect_requires_field_and_value():
    with pytest.raises(ValidationError):
        Effect(kind="filter", field="brand_exact")


def test_unknown_condition_kind_is_rejected():
    with pytest.raises(ValidationError):
        Condition(kind="phase_of_moon", value="waxing")
