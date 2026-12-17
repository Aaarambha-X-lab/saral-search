"""Tenant scoping at the DATA layer, for every store method that takes a tenant.

tests/api/test_isolation_boundary.py covers HTTP routes. It is not enough, and
that was demonstrated rather than assumed: removing the tenant filter from
`PostgresPageStore.list_all` left all seventeen of those tests green, because
`list_all` is reachable only from the workbench -- whose own tenancy tests run
against the IN-MEMORY repository and therefore cannot see a broken SQL filter.

So this module works one layer down. Every store method that accepts a
`tenant_id` must be listed with a proof, and a method nobody listed fails the
build.
"""

import inspect

import pytest

from csearch.audit.model import Actor
from csearch.auth.model import Scope
from csearch.auth.store import PostgresApiKeyStore
from csearch.experience.model import Page, PageStatus
from csearch.experience.store import PostgresPageStore
from csearch.experience.trigger import PageTrigger
from csearch.rules.model import Rule, SynonymSet
from csearch.rules.store import RuleStore, SynonymStore

pytestmark = pytest.mark.live

ACTOR = Actor.system("tenant-scoping-test")

# Every store method that takes a `tenant_id`, and the test that proves it is
# scoped. Introspection below fails if a method is missing from here -- so a new
# read cannot be added without someone deciding how it is scoped.
SCOPED_METHODS = {
    ("PostgresPageStore", "get_by_trigger"): "test_pages_are_scoped",
    ("PostgresPageStore", "list_active"): "test_pages_are_scoped",
    ("PostgresPageStore", "list_all"): "test_pages_are_scoped",
    ("PostgresPageStore", "delete"): "test_a_delete_cannot_cross_tenants",
    ("RuleStore", "get"): "test_rules_are_scoped",
    ("RuleStore", "list_active"): "test_rules_are_scoped",
    ("RuleStore", "rollback"): "test_rule_rollback_cannot_cross_tenants",
    ("SynonymStore", "list_active"): "test_synonyms_are_scoped",
    ("SynonymStore", "list_all"): "test_synonyms_are_scoped",
    ("SynonymStore", "get"): "test_synonyms_are_scoped",
    ("PostgresApiKeyStore", "list_for_tenant"): "test_api_keys_are_scoped",
}

STORES = [PostgresPageStore, RuleStore, SynonymStore, PostgresApiKeyStore]


def test_every_tenant_taking_method_is_listed():
    """The guard. A new read that takes a tenant_id and is not listed here has
    no proof that it filters on it -- which is precisely the state `list_all`
    was in until this module existed."""
    unlisted = []
    for store in STORES:
        for name, method in inspect.getmembers(store, inspect.isfunction):
            if name.startswith("_"):
                continue
            if "tenant_id" not in inspect.signature(method).parameters:
                continue
            if (store.__name__, name) not in SCOPED_METHODS:
                unlisted.append(f"{store.__name__}.{name}")
    assert not unlisted, (
        f"these methods take a tenant_id but have no scoping proof: {unlisted}. "
        "Add each to SCOPED_METHODS naming the test that seeds TWO tenants and "
        "asserts no crossover."
    )


def test_the_listed_methods_still_exist():
    """A stale entry silently shrinks the guard."""
    phantom = [
        f"{cls}.{name}"
        for cls, name in SCOPED_METHODS
        if not any(c.__name__ == cls and hasattr(c, name) for c in STORES)
    ]
    assert not phantom, f"listed methods that no longer exist: {phantom}"


def test_every_named_proof_exists():
    import sys

    module = sys.modules[__name__]
    missing = {k: v for k, v in SCOPED_METHODS.items() if not hasattr(module, v)}
    assert not missing, f"SCOPED_METHODS names tests that do not exist: {missing}"


# --- the proofs --------------------------------------------------------------
#
# Each seeds the SAME object id under two tenants, then asserts each tenant sees
# only its own. Using the same id matters: a filter that accidentally works
# because the ids differ proves nothing.

TRIGGER = PageTrigger(page_type="category", nav_state=("mens",))


def _page(tenant: str) -> Page:
    return Page(
        tenant_id=tenant,
        site_id="US",
        status=PageStatus.ACTIVE,
        trigger=TRIGGER,
        zones={"top": [{"type": "banner", "headline": tenant}]},
    )


def test_pages_are_scoped(db):
    store = PostgresPageStore(db)
    store.put(_page("acme"), actor=ACTOR)
    store.put(_page("rival"), actor=ACTOR)

    assert store.get_by_trigger("acme", "US", TRIGGER).zones["top"][0]["headline"] == "acme"
    assert store.get_by_trigger("rival", "US", TRIGGER).zones["top"][0]["headline"] == "rival"
    assert [p.tenant_id for p in store.list_active("acme", "US")] == ["acme"]
    assert [p.tenant_id for p in store.list_all("acme", "US")] == ["acme"]
    assert [p.tenant_id for p in store.list_all("rival", "US")] == ["rival"]


def test_a_delete_cannot_cross_tenants(db):
    """The destructive one: one customer removing another's page."""
    store = PostgresPageStore(db)
    store.put(_page("acme"), actor=ACTOR)
    store.put(_page("rival"), actor=ACTOR)

    store.delete("rival", "US", TRIGGER, actor=ACTOR)

    assert store.get_by_trigger("rival", "US", TRIGGER) is None
    assert store.get_by_trigger("acme", "US", TRIGGER) is not None, (
        "deleting the rival's page removed ours"
    )


def _rule(tenant: str) -> Rule:
    return Rule(
        rule_id="shared-id",
        tenant_id=tenant,
        conditions=[{"kind": "always"}],
        effects=[{"kind": "pin", "doc_ids": [tenant]}],
    )


def test_rules_are_scoped(db):
    store = RuleStore(db)
    store.put(_rule("acme"), actor=ACTOR)
    store.put(_rule("rival"), actor=ACTOR)

    assert store.get("acme", "shared-id").effects[0].doc_ids == ["acme"]
    assert store.get("rival", "shared-id").effects[0].doc_ids == ["rival"]
    assert [r.tenant_id for r in store.list_active("acme")] == ["acme"]


def test_rule_rollback_cannot_cross_tenants(db):
    from csearch.audit.log import PostgresAuditLog

    audit = PostgresAuditLog(db)
    store = RuleStore(db, audit=audit)
    store.put(_rule("acme"), actor=ACTOR)
    store.put(
        Rule(
            rule_id="shared-id",
            tenant_id="acme",
            conditions=[{"kind": "always"}],
            effects=[{"kind": "pin", "doc_ids": ["acme-v2"]}],
        ),
        actor=ACTOR,
    )
    store.put(_rule("rival"), actor=ACTOR)

    with pytest.raises(LookupError):
        store.rollback("rival", "shared-id", actor=ACTOR)
    assert store.get("acme", "shared-id").effects[0].doc_ids == ["acme-v2"]
    assert store.get("rival", "shared-id").effects[0].doc_ids == ["rival"]
    restored = store.rollback("acme", "shared-id", actor=ACTOR)
    assert restored.effects[0].doc_ids == ["acme"]
    assert store.get("rival", "shared-id").effects[0].doc_ids == ["rival"]


def test_synonyms_are_scoped(db):
    store = SynonymStore(db)
    store.put(SynonymSet(set_id="shared", tenant_id="acme", terms=["a", "b"]), actor=ACTOR)
    store.put(SynonymSet(set_id="shared", tenant_id="rival", terms=["c", "d"]), actor=ACTOR)

    assert [s.terms for s in store.list_active("acme")] == [["a", "b"]]
    assert [s.terms for s in store.list_active("rival")] == [["c", "d"]]
    # list_all and get are the workbench's reads, and were added with the
    # synonyms screen -- the guard caught them the moment they existed.
    assert [s.terms for s in store.list_all("acme")] == [["a", "b"]]
    assert store.get("acme", "shared").terms == ["a", "b"]
    assert store.get("rival", "shared").terms == ["c", "d"]


def test_api_keys_are_scoped(db):
    """A key list leaks who has access and how much."""
    store = PostgresApiKeyStore(db)
    from csearch.auth.service import AuthService

    svc = AuthService(store)
    svc.issue("acme", [Scope.SEARCH], label="acme key", actor=ACTOR)
    svc.issue("rival", [Scope.ADMIN], label="rival key", actor=ACTOR)

    assert [k.label for k in store.list_for_tenant("acme")] == ["acme key"]
    assert [k.label for k in store.list_for_tenant("rival")] == ["rival key"]
