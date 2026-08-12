import pytest
from pydantic import ValidationError

from csearch.nav.model import PrecedenceRule, Refinement, RefinementValue


def test_refinement_carries_ordered_values():
    r = Refinement(
        dimension="brand_exact",
        values=[RefinementValue(value="Nike", count=3), RefinementValue(value="Asics", count=1)],
    )
    assert [v.value for v in r.values] == ["Nike", "Asics"]
    assert r.implicitly_selected is False


def test_a_refinement_value_cannot_have_a_negative_count():
    with pytest.raises(ValidationError):
        RefinementValue(value="Nike", count=-1)


def test_precedence_rule_names_a_trigger_and_a_revealed_dimension():
    rule = PrecedenceRule(when_selected="primary_category", reveal="size_exact")
    assert rule.when_selected == "primary_category"


def test_a_precedence_rule_cannot_reveal_its_own_trigger():
    """A dimension that unlocks itself can never be reached."""
    with pytest.raises(ValidationError):
        PrecedenceRule(when_selected="brand_exact", reveal="brand_exact")
