from csearch.model.context import QueryContext
from csearch.model.plan import RetrievalPlan
from csearch.rules.engine import RuleEngine
from csearch.rules.model import Condition, Effect, Rule


def _ctx(raw: str = "shoes") -> QueryContext:
    ctx = QueryContext.new(raw=raw, tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = raw
    ctx.plan = RetrievalPlan()
    return ctx


def _rule(rule_id: str, cond: Condition, *effects: Effect, priority: int = 100) -> Rule:
    return Rule(
        rule_id=rule_id, tenant_id="acme",
        conditions=[cond], effects=list(effects), priority=priority,
    )


def test_query_is_matches_exactly():
    rule = _rule("r", Condition(kind="query_is", value="shoes"),
                 Effect(kind="pin", doc_ids=["A"]))
    assert RuleEngine([rule]).match(_ctx("shoes")) == [rule]
    assert RuleEngine([rule]).match(_ctx("running shoes")) == []


def test_query_contains_matches_a_substring():
    rule = _rule("r", Condition(kind="query_contains", value="shoe"),
                 Effect(kind="pin", doc_ids=["A"]))
    assert RuleEngine([rule]).match(_ctx("running shoes")) == [rule]


def test_always_matches_everything():
    rule = _rule("r", Condition(kind="always"), Effect(kind="pin", doc_ids=["A"]))
    assert RuleEngine([rule]).match(_ctx("anything")) == [rule]


def test_pin_populates_elevate_ids():
    rule = _rule("r", Condition(kind="always"), Effect(kind="pin", doc_ids=["A", "B"]))
    ctx = RuleEngine([rule]).apply(_ctx(), [rule])
    assert ctx.plan.elevate_ids == ["A", "B"]
    assert ctx.diag.rules_fired == ["r"]


def test_bury_populates_exclude_ids():
    rule = _rule("r", Condition(kind="always"), Effect(kind="bury", doc_ids=["Z"]))
    assert RuleEngine([rule]).apply(_ctx(), [rule]).plan.exclude_ids == ["Z"]


def test_filter_injection_adds_a_filter():
    rule = _rule("r", Condition(kind="always"),
                 Effect(kind="filter", field="brand_exact", value="Nike"))
    ctx = RuleEngine([rule]).apply(_ctx(), [rule])
    assert ctx.plan.filters[0].field == "brand_exact"
    assert ctx.plan.filters[0].eq == "Nike"


def test_redirect_short_circuits_and_stops_later_rules():
    """A redirect means 'do not run this search at all'. A pin applied after it
    would be work nobody will ever see."""
    redirect = _rule("go", Condition(kind="always"),
                     Effect(kind="redirect", target="/sale"), priority=1)
    pin = _rule("pin", Condition(kind="always"),
                Effect(kind="pin", doc_ids=["A"]), priority=2)
    ctx = RuleEngine([redirect, pin]).apply(_ctx(), [redirect, pin])
    assert ctx.output.redirect == "/sale"
    assert ctx.plan.elevate_ids == []
    assert ctx.diag.rules_fired == ["go"]


def test_effects_compose_across_rules_in_priority_order():
    first = _rule("a", Condition(kind="always"), Effect(kind="pin", doc_ids=["A"]), priority=1)
    second = _rule("b", Condition(kind="always"), Effect(kind="pin", doc_ids=["B"]), priority=2)
    ctx = RuleEngine([first, second]).apply(_ctx(), [first, second])
    assert ctx.plan.elevate_ids == ["A", "B"]
    assert ctx.diag.rules_fired == ["a", "b"]


def test_a_rule_with_no_matching_condition_changes_nothing():
    rule = _rule("r", Condition(kind="query_is", value="boots"),
                 Effect(kind="pin", doc_ids=["A"]))
    engine = RuleEngine([rule])
    ctx = _ctx("shoes")
    ctx = engine.apply(ctx, engine.match(ctx))
    assert ctx.plan.elevate_ids == [] and ctx.diag.rules_fired == []


def test_a_rule_fires_on_navigation_state():
    """Navigation state is the filter list, so filter_active IS the nav trigger.

    This test deliberately requires NO new source code. If it had, we would have
    built two sources of truth for "what has the shopper selected" -- and they
    would eventually disagree.
    """
    from csearch.model.plan import Filter

    rule = _rule(
        "boots-banner",
        Condition(kind="filter_active", field="primary_category"),
        Effect(kind="pin", doc_ids=["BOOT"]),
    )
    ctx = _ctx()
    assert RuleEngine([rule]).match(ctx) == [], "fired with no filter selected"

    ctx.plan.filters.append(Filter(field="primary_category", eq="boots"))
    assert RuleEngine([rule]).match(ctx) == [rule]
