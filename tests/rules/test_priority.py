"""Rule priority composition — spec 8, open question Q4.

Q4 asked: "Endeca has explicit rule ordering. Is one winner-takes-all, or do
effects compose?" Phase 2 answered "compose, redirect short-circuits", which is
the right default but not a complete answer: a merchandiser sometimes needs
exactly one banner in a zone, not every banner that happened to match.

The complete answer, implemented here:
  - Effects COMPOSE by default, in priority order. Two pins both apply.
  - A rule marked `exclusive` wins within its GROUP: no lower-priority rule in
    the same group applies after it.
  - `redirect` always short-circuits everything, group or not, because no page
    will be rendered.
"""

from csearch.model.context import QueryContext
from csearch.model.plan import RetrievalPlan
from csearch.rules.engine import RuleEngine
from csearch.rules.model import Condition, Effect, Rule


def _ctx() -> QueryContext:
    ctx = QueryContext.new(raw="shoes", tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = "shoes"
    ctx.plan = RetrievalPlan()
    return ctx


def _pin(rule_id: str, doc: str, priority: int, *, group: str | None = None,
         exclusive: bool = False) -> Rule:
    return Rule(
        rule_id=rule_id, tenant_id="acme",
        conditions=[Condition(kind="always")],
        effects=[Effect(kind="pin", doc_ids=[doc])],
        priority=priority, group=group, exclusive=exclusive,
    )


def test_effects_still_compose_by_default():
    """The Phase 2 behaviour must not regress."""
    rules = [_pin("a", "A", 1), _pin("b", "B", 2)]
    assert RuleEngine(rules).apply(_ctx(), rules).plan.elevate_ids == ["A", "B"]


def test_an_exclusive_rule_blocks_later_rules_in_its_group():
    rules = [
        _pin("winner", "A", 1, group="banner", exclusive=True),
        _pin("loser", "B", 2, group="banner"),
    ]
    ctx = RuleEngine(rules).apply(_ctx(), rules)
    assert ctx.plan.elevate_ids == ["A"]
    assert ctx.diag.rules_fired == ["winner"]


def test_an_exclusive_rule_does_not_block_other_groups():
    """Exclusivity is scoped. A winning banner rule must not silently cancel an
    unrelated pin."""
    rules = [
        _pin("banner", "A", 1, group="banner", exclusive=True),
        _pin("pin", "B", 2, group="pins"),
    ]
    assert RuleEngine(rules).apply(_ctx(), rules).plan.elevate_ids == ["A", "B"]


def test_an_exclusive_rule_does_not_block_ungrouped_rules():
    rules = [
        _pin("banner", "A", 1, group="banner", exclusive=True),
        _pin("free", "B", 2),
    ]
    assert RuleEngine(rules).apply(_ctx(), rules).plan.elevate_ids == ["A", "B"]


def test_exclusivity_follows_priority_not_declaration_order():
    """The store orders by priority; a lower-priority exclusive rule must not
    win just because it was written first."""
    rules = [
        _pin("early", "A", 1, group="g"),
        _pin("exclusive", "B", 2, group="g", exclusive=True),
        _pin("late", "C", 3, group="g"),
    ]
    ctx = RuleEngine(rules).apply(_ctx(), rules)
    assert ctx.plan.elevate_ids == ["A", "B"], "the pre-exclusive rule still applies"
    assert "late" not in ctx.diag.rules_fired


def test_an_exclusive_rule_without_a_group_blocks_nothing_extra():
    """Exclusive is meaningless without a group to be exclusive WITHIN. It must
    degrade to normal composition rather than silently blocking everything."""
    rules = [_pin("a", "A", 1, exclusive=True), _pin("b", "B", 2)]
    assert RuleEngine(rules).apply(_ctx(), rules).plan.elevate_ids == ["A", "B"]


def test_redirect_short_circuits_across_every_group():
    redirect = Rule(
        rule_id="go", tenant_id="acme",
        conditions=[Condition(kind="always")],
        effects=[Effect(kind="redirect", target="/sale")],
        priority=1, group="redirects",
    )
    other = _pin("pin", "A", 2, group="pins")
    ctx = RuleEngine([redirect, other]).apply(_ctx(), [redirect, other])
    assert ctx.output.redirect == "/sale"
    assert ctx.plan.elevate_ids == []
