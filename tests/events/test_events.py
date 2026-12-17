"""Behavioural capture: consent, pseudonymisation, and subject rights.

These are the tests that have legal weight. Each asserts a property that a DPIA
or a DSAR response would rely on.
"""

from datetime import UTC, datetime, timedelta

import pytest

from csearch.events.model import Consent, Event, EventType, pseudonymise
from csearch.events.service import EventService
from csearch.events.store import PostgresEventStore, events  # noqa: F401

pytestmark = pytest.mark.live

PEPPER = "test-pepper-not-a-real-secret"
NOW = datetime(2026, 8, 14, 12, 0, tzinfo=UTC)


@pytest.fixture()
def store(db) -> PostgresEventStore:
    return PostgresEventStore(db)


@pytest.fixture()
def svc(store) -> EventService:
    return EventService(store, pepper=PEPPER, now=lambda: NOW)


def _capture(svc, **over) -> bool:
    kwargs = dict(
        tenant_id="acme",
        site_id="US",
        raw_subject="user-42",
        consent=Consent.GRANTED,
        event_type=EventType.SEARCH,
        query="ceiling fan",
    )
    kwargs.update(over)
    return svc.capture(**kwargs)


# --- consent -----------------------------------------------------------------


def test_consent_granted_records(svc):
    assert _capture(svc) is True


def test_consent_DENIED_records_nothing(svc, store):
    assert _capture(svc, consent=Consent.DENIED) is False
    assert store.export_subject("acme", pseudonymise("user-42", "acme", PEPPER)) == []


def test_consent_UNKNOWN_is_treated_as_DENIED(svc, store):
    """Opt-in under GDPR and DPDP: silence is not permission. A default of
    "record it" is the one mistake that cannot be undone afterwards."""
    assert _capture(svc, consent=Consent.UNKNOWN) is False
    assert store.export_subject("acme", pseudonymise("user-42", "acme", PEPPER)) == []


def test_refusal_is_a_normal_return_NOT_an_exception(svc):
    """Raising would tempt a storefront to stop sending consent rather than
    handle the exception -- which is the opposite of what we want."""
    assert _capture(svc, consent=Consent.DENIED) is False  # no raise


def test_capture_is_OFF_without_a_pepper(store):
    """Deployment-level opt-in. A customer who has not thought about consent
    must not begin collecting behaviour because they upgraded."""
    svc = EventService(store, pepper="", now=lambda: NOW)
    assert svc.enabled is False
    assert _capture(svc) is False


# --- pseudonymisation --------------------------------------------------------


def test_the_raw_identifier_is_NEVER_stored(svc):
    """The single most important assertion in this file.

    Goes through the SERVICE rather than recomputing an id: since 2026-08-20 the
    subject_id is the ledger's random uuid, not the HMAC, so a test that derives
    the id itself is asserting against a scheme the code no longer uses.
    """
    _capture(svc, raw_subject="alice@example.com")
    rows = svc.export_subject("acme", "alice@example.com")
    assert len(rows) == 1
    assert "alice@example.com" not in str(rows)


def test_the_same_person_maps_to_the_same_subject(svc):
    """Determinism is a REQUIREMENT: a DSAR names a person, and answering it
    means resolving them back to their subject. A random per-EVENT id would make
    erasure impossible.

    The uuid is random per SUBJECT and stable thereafter -- the ledger is what
    holds that mapping, and it is the only thing that does.
    """
    _capture(svc)
    _capture(svc, event_type=EventType.CLICK, doc_id="acme!US!S1", position=1)
    assert len(svc.export_subject("acme", "user-42")) == 2


def test_the_same_person_at_TWO_TENANTS_is_two_unrelated_subjects(svc):
    """Otherwise a breach of one customer's data would let someone correlate
    shoppers across every customer we have."""
    assert pseudonymise("user-42", "acme", PEPPER) != pseudonymise("user-42", "rival", PEPPER)


def test_a_different_pepper_gives_a_different_subject():
    """The pepper is what makes reversal infeasible. A bare sha256 of a small
    identifier space -- emails, sequential ids -- is trivially walked back."""
    assert pseudonymise("user-42", "acme", "pepper-a") != pseudonymise(
        "user-42", "acme", "pepper-b"
    )


def test_an_empty_pepper_is_REFUSED_not_defaulted():
    """It would silently degrade to a plain hash, and nothing downstream would
    look any different."""
    with pytest.raises(ValueError, match="pepper"):
        pseudonymise("user-42", "acme", "")


def test_a_subject_id_that_looks_like_raw_pii_is_refused():
    """Last line of defence for a caller that bypassed the boundary."""
    with pytest.raises(ValueError, match="raw identifier"):
        Event(
            tenant_id="acme", site_id="US", subject_id="alice@example.com",
            event_type=EventType.SEARCH, at=NOW,
        )


# --- subject rights ----------------------------------------------------------


def test_export_returns_everything_held_about_one_person(svc):
    _capture(svc, query="fan")
    _capture(svc, event_type=EventType.CLICK, doc_id="acme!US!S1", position=2)
    rows = svc.export_subject("acme", "user-42")
    assert len(rows) == 2
    assert {r["event_type"] for r in rows} == {"search", "click"}


def test_export_is_keyed_by_the_identifier_the_PERSON_knows(svc):
    """A DSAR arrives naming a person, not a hash. If the caller had to supply a
    subject_id, no DSAR could ever be answered."""
    _capture(svc)
    assert svc.export_subject("acme", "user-42") != []
    assert svc.export_subject("acme", "somebody-else") == []


def test_erasure_actually_deletes(svc):
    """A soft flag is still personal data under every regime with an opinion."""
    _capture(svc)
    _capture(svc, event_type=EventType.CLICK, doc_id="acme!US!S1", position=1)
    assert svc.erase_subject("acme", "user-42") == 2
    assert svc.export_subject("acme", "user-42") == []


def test_erasure_does_not_touch_ANOTHER_person(svc):
    _capture(svc, raw_subject="user-42")
    _capture(svc, raw_subject="user-99")
    svc.erase_subject("acme", "user-42")
    assert svc.export_subject("acme", "user-99") != []


def test_erasure_does_not_cross_TENANTS(svc, store):
    _capture(svc, raw_subject="user-42", tenant_id="acme")
    _capture(svc, raw_subject="user-42", tenant_id="rival")
    svc.erase_subject("acme", "user-42")
    # The rival tenant's copy of the same person is a DIFFERENT subject with a
    # different ledger row, and erasing one must not touch the other.
    assert svc.export_subject("rival", "user-42") != []


def test_retention_purge_deletes_old_events(store, svc):
    old = Event(
        tenant_id="acme", site_id="US",
        subject_id=pseudonymise("user-42", "acme", PEPPER),
        event_type=EventType.SEARCH, at=datetime.now(UTC) - timedelta(days=400),
    )
    fresh = Event(
        tenant_id="acme", site_id="US",
        subject_id=pseudonymise("user-42", "acme", PEPPER),
        event_type=EventType.SEARCH, at=datetime.now(UTC),
    )
    store.record(old)
    store.record(fresh)
    assert store.purge_older_than(days=90) == 1


# --- what the data is for ----------------------------------------------------


def test_click_through_rates_are_AGGREGATE_and_carry_no_subject(svc, store):
    """The shape a reranker may consume. Anything learning from behaviour must
    read this rather than the raw table, so a model cannot memorise a person."""
    for _ in range(4):
        _capture(svc, event_type=EventType.IMPRESSION, doc_id="acme!US!S1")
    _capture(svc, event_type=EventType.CLICK, doc_id="acme!US!S1", position=1)

    rows = store.click_through_rates("acme", since=NOW - timedelta(days=1))
    assert len(rows) == 1
    assert rows[0]["impressions"] == 4 and rows[0]["clicks"] == 1
    assert rows[0]["ctr"] == pytest.approx(0.25)
    assert "subject_id" not in rows[0]


def test_a_click_must_record_its_POSITION(svc):
    """Position bias cannot be corrected without it, so the row could never
    train anything -- but would still be stored and retained."""
    with pytest.raises(ValueError, match="position"):
        Event(
            tenant_id="acme", site_id="US",
            subject_id=pseudonymise("u", "acme", PEPPER),
            event_type=EventType.CLICK, at=NOW, doc_id="acme!US!S1",
        )


def test_a_click_must_name_a_document(svc):
    with pytest.raises(ValueError, match="doc_id"):
        Event(
            tenant_id="acme", site_id="US",
            subject_id=pseudonymise("u", "acme", PEPPER),
            event_type=EventType.CLICK, at=NOW, position=1,
        )


def test_events_are_NEVER_projected_into_solr():
    """A structural check, because the failure is silent.

    Solr is a disposable projection rebuilt from Postgres. If events lived there
    too, a subject erasure would be undone by the next reindex -- "we deleted it"
    would be true for hours and then quietly false.
    """
    import pathlib

    index_src = pathlib.Path(__file__).parents[2] / "src" / "csearch" / "index"
    for path in index_src.rglob("*.py"):
        text = path.read_text()
        assert "csearch.events" not in text, (
            f"{path.name} imports the events module; behavioural data must never "
            "reach Solr, or erasure is undone by the next reindex"
        )
