import pytest

from csearch.rules.model import Condition, Effect, Rule, SynonymSet
from csearch.rules.store import RuleStore, SynonymStore

pytestmark = pytest.mark.live


def _rule(rule_id: str, query: str = "shoes", priority: int = 100) -> Rule:
    return Rule(
        rule_id=rule_id,
        tenant_id="acme",
        conditions=[Condition(kind="query_is", value=query)],
        effects=[Effect(kind="pin", doc_ids=["acme!US!S1"])],
        priority=priority,
    )


def test_put_then_get_round_trips(db):
    store = RuleStore(db)
    store.put(_rule("pin-shoes"))
    loaded = store.get("acme", "pin-shoes")
    assert loaded.effects[0].doc_ids == ["acme!US!S1"]


def test_put_is_an_upsert(db):
    store = RuleStore(db)
    store.put(_rule("pin-shoes"))
    store.put(_rule("pin-shoes", query="boots"))
    assert store.get("acme", "pin-shoes").conditions[0].value == "boots"


def test_list_returns_enabled_rules_in_priority_order(db):
    store = RuleStore(db)
    store.put(_rule("low", priority=200))
    store.put(_rule("high", priority=10))
    assert [r.rule_id for r in store.list_active("acme")] == ["high", "low"]


def test_disabled_rules_are_not_listed(db):
    store = RuleStore(db)
    r = _rule("off")
    r.enabled = False
    store.put(r)
    assert store.list_active("acme") == []


def test_rules_are_tenant_scoped(db):
    """A pin for acme must never reach another tenant's results."""
    store = RuleStore(db)
    store.put(_rule("pin-shoes"))
    assert store.list_active("other") == []


def test_get_returns_none_for_an_unknown_rule(db):
    assert RuleStore(db).get("acme", "nope") is None


def test_list_all_includes_disabled_but_list_active_does_not(db):
    """A disabled set is invisible to list_active, so the editor would have no
    way to find it and turn it back on. Both assertions matter: if list_active
    widened, the QUERY PIPELINE would start expanding queries a merchandiser had
    switched off.
    """
    store = SynonymStore(db)
    store.put(SynonymSet(set_id="live", tenant_id="acme", terms=["a", "b"]))
    store.put(SynonymSet(set_id="off", tenant_id="acme", terms=["c", "d"], enabled=False))

    assert [s.set_id for s in store.list_all("acme")] == ["live", "off"]
    assert [s.set_id for s in store.list_active("acme")] == ["live"]


def test_synonym_get_is_tenant_scoped(db):
    store = SynonymStore(db)
    store.put(SynonymSet(set_id="shared", tenant_id="acme", terms=["a", "b"]))
    assert store.get("acme", "shared") is not None
    assert store.get("rival", "shared") is None
