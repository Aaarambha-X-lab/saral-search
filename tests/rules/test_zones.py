"""Zones and styles.

A zone is a named region of the results page; a style is how content renders in
it. Both are driven by the SAME rule engine as pins and buries -- a merchandiser
who knows how to pin a product already knows how to place a banner.
"""

import pytest
from pydantic import ValidationError

from csearch.model.context import QueryContext
from csearch.model.plan import RetrievalPlan
from csearch.rules.engine import RuleEngine
from csearch.rules.model import Condition, Effect, Rule


def _ctx(raw: str = "shoes") -> QueryContext:
    ctx = QueryContext.new(raw=raw, tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = raw
    ctx.plan = RetrievalPlan()
    return ctx


def _content_rule(rule_id: str, zone: str, style: str = "banner", priority: int = 100) -> Rule:
    return Rule(
        rule_id=rule_id,
        tenant_id="acme",
        conditions=[Condition(kind="always")],
        effects=[
            Effect(
                kind="content",
                zone=zone,
                style=style,
                payload={"title": "Summer Sale", "url": "/sale"},
            )
        ],
        priority=priority,
    )


def test_a_content_effect_requires_a_zone():
    """Content with no zone has nowhere to render and would vanish silently."""
    with pytest.raises(ValidationError):
        Effect(kind="content", payload={"title": "x"})


def test_a_content_effect_requires_a_payload():
    with pytest.raises(ValidationError):
        Effect(kind="content", zone="top")


def test_content_lands_in_the_named_zone():
    rule = _content_rule("banner", "top")
    ctx = RuleEngine([rule]).apply(_ctx(), [rule])
    assert ctx.output.zones["top"][0]["payload"]["title"] == "Summer Sale"
    assert ctx.diag.rules_fired == ["banner"]


def test_the_style_travels_with_the_content():
    rule = _content_rule("carousel", "top", style="carousel")
    ctx = RuleEngine([rule]).apply(_ctx(), [rule])
    assert ctx.output.zones["top"][0]["style"] == "carousel"


def test_the_rule_that_placed_content_is_named_alongside_it():
    """A merchandiser looking at an unexpected banner must be able to find the
    rule that put it there without grepping the rule store."""
    rule = _content_rule("banner", "top")
    ctx = RuleEngine([rule]).apply(_ctx(), [rule])
    assert ctx.output.zones["top"][0]["rule_id"] == "banner"


def test_two_rules_can_stack_content_in_one_zone_in_priority_order():
    first = _content_rule("a", "top", priority=1)
    second = _content_rule("b", "top", priority=2)
    ctx = RuleEngine([first, second]).apply(_ctx(), [first, second])
    assert [c["rule_id"] for c in ctx.output.zones["top"]] == ["a", "b"]


def test_zones_are_independent():
    top = _content_rule("t", "top")
    side = _content_rule("s", "sidebar")
    ctx = RuleEngine([top, side]).apply(_ctx(), [top, side])
    assert set(ctx.output.zones) == {"top", "sidebar"}


def test_a_redirect_still_short_circuits_content():
    """No page will be rendered, so placing a banner on it is wasted work."""
    redirect = Rule(
        rule_id="go", tenant_id="acme",
        conditions=[Condition(kind="always")],
        effects=[Effect(kind="redirect", target="/sale")],
        priority=1,
    )
    banner = _content_rule("banner", "top", priority=2)
    ctx = RuleEngine([redirect, banner]).apply(_ctx(), [redirect, banner])
    assert ctx.output.zones == {}
