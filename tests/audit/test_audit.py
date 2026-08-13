"""The audit trail, against a real database.

The property that matters most is ATOMICITY: a change and its record commit
together or not at all. Written any other way, a crash between them produces one
of two lies -- a change nobody made, or a record of a change that never happened
-- and an auditor cannot tell which entries to trust.
"""

import pytest

from csearch.audit.log import PostgresAuditLog
from csearch.audit.model import Action, Actor, ActorKind, AuditEvent
from csearch.audit.schema import audit_log  # noqa: F401 -- registers the table
from csearch.experience.model import Page, PageStatus
from csearch.experience.store import PostgresPageStore
from csearch.experience.trigger import PageTrigger

pytestmark = pytest.mark.live

AJAY = Actor.workbench("ajay")
KEY = Actor.api_key("ad85b488b9e2")


def _page(nav=("mens",), headline="Winter sale", **over) -> Page:
    base = dict(
        tenant_id="acme",
        site_id="US",
        status=PageStatus.ACTIVE,
        trigger=PageTrigger(page_type="category", nav_state=nav),
        zones={"top": [{"type": "banner", "headline": headline}]},
    )
    base.update(over)
    return Page(**base)


@pytest.fixture()
def store(db):
    return PostgresPageStore(db, audit=PostgresAuditLog(db))


@pytest.fixture()
def trail(db):
    return PostgresAuditLog(db)


# --- the basics --------------------------------------------------------------


def test_a_create_is_recorded_with_who_and_what(store, trail):
    store.put(_page(), actor=AJAY)
    events = trail.history("acme")
    assert len(events) == 1
    e = events[0]
    assert e.action is Action.CREATE
    assert e.actor_kind is ActorKind.WORKBENCH and e.actor_id == "ajay"
    assert e.object_type == "page" and e.object_id == "category:mens@"
    assert e.after["zones"]["top"][0]["headline"] == "Winter sale"
    assert e.before is None


def test_a_second_write_is_an_UPDATE_and_keeps_the_previous_state(store, trail):
    """"What did it look like before?" is the first question after an incident,
    and the only one a diff cannot answer on its own."""
    store.put(_page(headline="Old"), actor=AJAY)
    store.put(_page(headline="New"), actor=AJAY)

    newest = trail.history("acme")[0]
    assert newest.action is Action.UPDATE
    assert newest.before["zones"]["top"][0]["headline"] == "Old"
    assert newest.after["zones"]["top"][0]["headline"] == "New"


def test_a_delete_records_what_was_removed(store, trail):
    store.put(_page(), actor=AJAY)
    store.delete("acme", "US", PageTrigger(page_type="category", nav_state=("mens",)), actor=AJAY)
    newest = trail.history("acme")[0]
    assert newest.action is Action.DELETE
    assert newest.before["zones"]["top"][0]["headline"] == "Winter sale"


def test_deleting_something_that_was_never_there_is_NOT_an_event(store, trail):
    """Logging it would fill the trail with noise that hides the real
    deletions."""
    store.delete("acme", "US", PageTrigger(page_type="category", nav_state=("ghost",)), actor=AJAY)
    assert trail.history("acme") == []


def test_an_api_key_actor_is_recorded_by_its_key_id(store, trail):
    store.put(_page(), actor=KEY)
    e = trail.history("acme")[0]
    assert e.actor_kind is ActorKind.API_KEY
    assert e.actor_id == "ad85b488b9e2"


# --- atomicity ---------------------------------------------------------------


def test_a_FAILED_write_leaves_NO_audit_row(db, trail):
    """The property the whole design rests on.

    The audit row is written inside the store's own transaction, so a write that
    rolls back takes its record with it. If the audit were a separate
    connection, this test would find an entry describing a change that never
    happened -- and every other entry would become untrustworthy by association.
    """

    class Exploding:
        """An audit sink that fails AFTER the page insert has been executed but
        before the transaction commits."""

        def record(self, conn, event):
            raise RuntimeError("audit sink is down")

    store = PostgresPageStore(db, audit=Exploding())
    with pytest.raises(RuntimeError):
        store.put(_page(), actor=AJAY)

    # Neither the page nor an audit row survived.
    assert store.get_by_trigger(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens",))
    ) is None
    assert trail.history("acme") == []


def test_a_successful_write_commits_BOTH(store, trail):
    store.put(_page(), actor=AJAY)
    assert store.get_by_trigger(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens",))
    ) is not None
    assert len(trail.history("acme")) == 1


# --- scoping and querying ----------------------------------------------------


def test_the_trail_is_tenant_scoped(store, trail):
    store.put(_page(), actor=AJAY)
    store.put(
        Page(
            tenant_id="globex",
            site_id="US",
            trigger=PageTrigger(page_type="category", nav_state=("womens",)),
        ),
        actor=AJAY,
    )
    assert [e.tenant_id for e in trail.history("acme")] == ["acme"]
    assert [e.tenant_id for e in trail.history("globex")] == ["globex"]


def test_history_can_be_filtered_to_one_object(store, trail):
    store.put(_page(nav=("mens",)), actor=AJAY)
    store.put(_page(nav=("kids",)), actor=AJAY)
    events = trail.history("acme", object_type="page", object_id="category:kids@")
    assert [e.object_id for e in events] == ["category:kids@"]


def test_history_can_be_filtered_to_one_actor(store, trail):
    store.put(_page(nav=("mens",)), actor=AJAY)
    store.put(_page(nav=("kids",)), actor=KEY)
    assert [e.actor_id for e in trail.history("acme", actor_id="ajay")] == ["ajay"]


def test_history_is_newest_first(store, trail):
    store.put(_page(headline="first"), actor=AJAY)
    store.put(_page(headline="second"), actor=AJAY)
    assert trail.history("acme")[0].after["zones"]["top"][0]["headline"] == "second"


# --- the model's own rules ---------------------------------------------------


def test_an_actor_cannot_be_anonymous():
    """An entry whose actor is unknown answers none of the questions an audit
    exists to answer."""
    with pytest.raises(ValueError):
        Actor(kind=ActorKind.WORKBENCH, id="")


def test_system_actors_must_name_the_job():
    """`system` is a category, not a way to avoid threading the real actor."""
    assert Actor.system("feed-ingest").id == "feed-ingest"
    with pytest.raises(ValueError):
        Actor(kind=ActorKind.SYSTEM, id="")


def test_a_create_must_record_the_resulting_state():
    from datetime import UTC, datetime

    with pytest.raises(ValueError):
        AuditEvent.of(
            actor=AJAY, tenant_id="acme", action=Action.CREATE,
            object_type="page", object_id="x", at=datetime.now(UTC), after=None,
        )


def test_a_delete_must_record_what_was_removed():
    from datetime import UTC, datetime

    with pytest.raises(ValueError):
        AuditEvent.of(
            actor=AJAY, tenant_id="acme", action=Action.DELETE,
            object_type="page", object_id="x", at=datetime.now(UTC), before=None,
        )


def test_record_JOINS_the_callers_transaction_rather_than_opening_its_own(db, trail):
    """The discriminating test for atomicity.

    The one above proves a failing audit sink rolls the change back. It does NOT
    prove the reverse -- with an exploding sink no row is ever written, so
    "history is empty" is true for the wrong reason.

    This is the version that fails if PostgresAuditLog.record ever opens its own
    `engine.begin()`: the row would then survive a rollback of the transaction it
    was supposed to belong to, and the trail would contain a change that never
    happened.
    """
    from datetime import UTC, datetime

    event = AuditEvent.of(
        actor=AJAY,
        tenant_id="acme",
        action=Action.CREATE,
        object_type="page",
        object_id="category:rolled-back@",
        at=datetime.now(UTC),
        after={"never": "committed"},
    )

    with pytest.raises(RuntimeError):
        with db.begin() as conn:
            trail.record(conn, event)
            raise RuntimeError("the surrounding change failed")

    assert trail.history("acme") == [], (
        "an audit row survived the rollback of its own transaction -- record() "
        "is opening its own connection instead of using the caller's"
    )


def test_the_same_record_DOES_persist_when_the_transaction_commits(db, trail):
    """The other half, so the test above cannot pass by never writing at all."""
    from datetime import UTC, datetime

    with db.begin() as conn:
        trail.record(
            conn,
            AuditEvent.of(
                actor=AJAY, tenant_id="acme", action=Action.CREATE,
                object_type="page", object_id="category:committed@",
                at=datetime.now(UTC), after={"did": "commit"},
            ),
        )
    assert [e.object_id for e in trail.history("acme")] == ["category:committed@"]


# --- rules, synonyms and api keys --------------------------------------------


def test_a_rule_write_is_audited(db, trail):
    from csearch.rules.model import Rule
    from csearch.rules.store import RuleStore

    store = RuleStore(db, audit=PostgresAuditLog(db))
    rule = Rule(rule_id="pin-x", tenant_id="acme", conditions=[{"kind": "always"}],
                effects=[{"kind": "pin", "doc_ids": ["A"]}])
    store.put(rule, actor=AJAY)
    e = trail.history("acme", object_type="rule")[0]
    assert e.action is Action.CREATE and e.object_id == "pin-x"


def test_DISABLING_a_rule_is_findable_in_the_trail(db, trail):
    """`DELETE /rules/{id}` disables rather than deletes, so it arrives as an
    ordinary update. Without the note, "who turned this off?" would mean reading
    every rule edit and diffing `enabled` by hand."""
    from csearch.rules.model import Rule
    from csearch.rules.store import RuleStore

    store = RuleStore(db, audit=PostgresAuditLog(db))
    rule = Rule(rule_id="pin-x", tenant_id="acme", conditions=[{"kind": "always"}],
                effects=[{"kind": "pin", "doc_ids": ["A"]}])
    store.put(rule, actor=AJAY)
    rule.enabled = False
    store.put(rule, actor=AJAY)

    newest = trail.history("acme", object_type="rule")[0]
    assert newest.action is Action.UPDATE
    assert newest.note == "disabled"
    assert newest.before["enabled"] is True and newest.after["enabled"] is False


def test_a_synonym_write_is_audited(db, trail):
    from csearch.rules.model import SynonymSet
    from csearch.rules.store import SynonymStore

    store = SynonymStore(db, audit=PostgresAuditLog(db))
    store.put(SynonymSet(set_id="footwear", tenant_id="acme", terms=["shoe", "sneaker"]),
              actor=AJAY)
    e = trail.history("acme", object_type="synonym_set")[0]
    assert e.object_id == "footwear"
    assert e.after["terms"] == ["shoe", "sneaker"]


def test_issuing_a_key_is_audited_because_it_GRANTS_ACCESS(db, trail):
    from csearch.auth.model import Scope
    from csearch.auth.service import AuthService
    from csearch.auth.store import PostgresApiKeyStore

    svc = AuthService(PostgresApiKeyStore(db, audit=PostgresAuditLog(db)))
    key, _ = svc.issue("acme", [Scope.SEARCH], label="storefront", actor=AJAY)
    e = trail.history("acme", object_type="api_key")[0]
    assert e.action is Action.CREATE and e.object_id == key.key_id
    assert e.note == "scopes=search"


def test_the_trail_NEVER_records_the_key_hash(db, trail):
    """A trail that leaks the thing it is auditing is worse than no trail. The
    log is read by more people than hold the credential."""
    from csearch.auth.model import Scope
    from csearch.auth.service import AuthService
    from csearch.auth.store import PostgresApiKeyStore

    svc = AuthService(PostgresApiKeyStore(db, audit=PostgresAuditLog(db)))
    key, secret = svc.issue("acme", [Scope.SEARCH], actor=AJAY)
    e = trail.history("acme", object_type="api_key")[0]
    assert "key_hash" not in e.after
    assert key.key_hash not in str(e.after)
    assert secret not in str(e.after)


def test_revoking_a_key_is_its_OWN_action_not_an_update(db, trail):
    """"Show me every revocation" must not require reading every key edit and
    working out which ones withdrew access."""
    from csearch.auth.model import Scope
    from csearch.auth.service import AuthService
    from csearch.auth.store import PostgresApiKeyStore

    svc = AuthService(PostgresApiKeyStore(db, audit=PostgresAuditLog(db)))
    key, _ = svc.issue("acme", [Scope.SEARCH], actor=AJAY)
    assert svc.revoke(key.key_id, actor=AJAY) is True

    actions = [e.action for e in trail.history("acme", object_type="api_key")]
    assert Action.REVOKE in actions


def test_revoking_something_already_revoked_records_nothing_extra(db, trail):
    from csearch.auth.model import Scope
    from csearch.auth.service import AuthService
    from csearch.auth.store import PostgresApiKeyStore

    svc = AuthService(PostgresApiKeyStore(db, audit=PostgresAuditLog(db)))
    key, _ = svc.issue("acme", [Scope.SEARCH], actor=AJAY)
    svc.revoke(key.key_id, actor=AJAY)
    svc.revoke(key.key_id, actor=AJAY)
    revocations = [
        e for e in trail.history("acme", object_type="api_key") if e.action is Action.REVOKE
    ]
    assert len(revocations) == 1
