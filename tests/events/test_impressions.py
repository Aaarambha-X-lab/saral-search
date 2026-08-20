"""The impression record — what was SHOWN, captured at query time.

Without this, a click is unusable. "Someone clicked rank 3" says nothing unless
you know what occupied ranks 1, 2, 4 and 5, and you cannot find out later: the
catalogue moves, prices move, rules move, and re-embedding history is out of
reach at the measured 29.4 docs/s. An impression not written at query time is a
training pair that never existed.

🔴 This is also the ONLY table in the system that is neither telemetry nor audit.

    query_log     BEST EFFORT. A shopper's search must never fail for a log.
    audit_log     ATOMIC. Evidence, in the transaction of the change it records.
    impressions   NEITHER. It must not fail a search -- but a silent loss
                  corrupts a training pair, and a model trained on corrupted
                  pairs is worse than no model. So: never raises, and never
                  fails QUIETLY. A drop is counted and logged at error level,
                  and the counter is the thing an operator alerts on.
"""

import uuid
from datetime import UTC, datetime

import pytest

from csearch.events.impressions import (
    Impression,
    PostgresImpressionStore,
    ScoredDoc,
    query_impressions,  # noqa: F401  -- registers the table
)

pytestmark = pytest.mark.live

AT = datetime(2026, 8, 20, 12, 0, tzinfo=UTC)


def _impression(**over) -> Impression:
    kwargs = dict(
        query_id=str(uuid.uuid4()),
        tenant_id="acme",
        site_id="US",
        # Fixed, not now(): `at` is part of the uniqueness key under
        # partitioning, so a helper that produced a fresh timestamp per call
        # would make the idempotency test unable to fail.
        at=AT,
        query="ceiling fan",
        match_mode="all_partial",
        fell_back=False,
        page=0,
        rows=24,
        model_version="rrf-1.0",
        rules_applied=("boost_honeywell", "pin_B08"),
        docs=(
            ScoredDoc(
                doc_id="acme!US!A",
                position=1,
                score=0.0227,
                lexical_score=14.2,
                lexical_rank=1,
                vector_score=0.812,
                vector_rank=2,
                rerank_score=2.14,
                pinned=False,
            ),
            ScoredDoc(
                doc_id="acme!US!B",
                position=2,
                score=0.0161,
                lexical_score=11.1,
                lexical_rank=2,
                vector_score=None,
                vector_rank=None,
                rerank_score=None,
                pinned=True,
            ),
        ),
    )
    kwargs.update(over)
    return Impression(**kwargs)


@pytest.fixture()
def store(db) -> PostgresImpressionStore:
    return PostgresImpressionStore(db)


def test_the_rendered_set_survives_in_ORDER(store):
    """The order IS the data. A set of doc_ids without their positions cannot
    support any position-bias correction, which is the whole reason to log."""
    imp = _impression()
    assert store.record(imp) is True

    got = store.get(imp.tenant_id, imp.query_id)
    assert [d.doc_id for d in got.docs] == ["acme!US!A", "acme!US!B"]
    assert [d.position for d in got.docs] == [1, 2]


def test_every_per_document_feature_round_trips(store):
    """Each of these is an LTR feature. One silently dropped is a column of the
    training matrix that is empty for the first six months and nobody notices
    until the model underperforms for a reason no one can name."""
    imp = _impression()
    store.record(imp)
    a = store.get("acme", imp.query_id).docs[0]

    assert a.score == pytest.approx(0.0227)
    assert a.lexical_score == pytest.approx(14.2)
    assert a.lexical_rank == 1
    assert a.vector_score == pytest.approx(0.812)
    assert a.vector_rank == 2
    assert a.rerank_score == pytest.approx(2.14)
    assert a.pinned is False


def test_absent_branch_signals_stay_None_and_do_not_become_zero(store):
    """🔴 The distinction the whole feature vector rests on.

    Doc B was never returned by the vector branch. If that round-trips as 0.0,
    the model learns "the vector branch scored this document zero" -- a false
    statement -- and learns it about every lexical-only result in the corpus.
    """
    imp = _impression()
    store.record(imp)
    b = store.get("acme", imp.query_id).docs[1]

    assert b.vector_score is None
    assert b.vector_rank is None
    assert b.rerank_score is None


def test_pinned_documents_are_MARKED(store):
    """A pinned document is at rank 1 because a merchandiser put it there, not
    because it earned it. Training on it without the flag teaches the model that
    whatever the merchandiser pins is what shoppers want -- it then predicts the
    merchandiser, and the merchandiser is already free."""
    imp = _impression()
    store.record(imp)
    assert store.get("acme", imp.query_id).docs[1].pinned is True


def test_the_rules_that_fired_are_recorded(store):
    """Same reason as pinning, one level up. A boost rule moved this ranking;
    without knowing which, the model attributes a merchandiser's decision to
    organic relevance."""
    imp = _impression()
    store.record(imp)
    assert store.get("acme", imp.query_id).rules_applied == (
        "boost_honeywell",
        "pin_B08",
    )


def test_the_model_version_is_recorded(store):
    """Two rankers' impressions in one training set is a silent mixture, and the
    resulting model is fit to neither."""
    imp = _impression(model_version="rrf-1.0+rerank-minilm6")
    store.record(imp)
    assert store.get("acme", imp.query_id).model_version == "rrf-1.0+rerank-minilm6"


def test_the_query_is_REDACTED_before_storage(store):
    """The impression carries free text for the same reason query_log does, so
    it needs the same protection. Asserted against the STORED value: redacting
    on read would leave the raw string in the table."""
    imp = _impression(query="refund to user@example.com card 4111111111111111")
    store.record(imp)
    assert store.get("acme", imp.query_id).query == "refund to [EMAIL] card [CARD]"


def test_impressions_are_TENANT_SCOPED(store):
    """A query_id is a uuid, but a uuid is not an authorisation. Reading another
    tenant's impression must be impossible even holding the id."""
    imp = _impression(tenant_id="acme")
    store.record(imp)
    assert store.get("rival", imp.query_id) is None


def test_a_failed_write_is_reported_and_NOT_swallowed(store, monkeypatch):
    """The property that separates this table from query_log.

    A dropped impression must never fail the shopper's search -- so record()
    returns False rather than raising -- but it must be COUNTABLE, because a
    silent loss corrupts training pairs and the corruption is invisible until a
    model underperforms months later.
    """
    def boom(*_a, **_k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(store, "_insert", boom)
    before = store.dropped

    assert store.record(_impression()) is False   # did not raise
    assert store.dropped == before + 1            # and did not go unnoticed


def test_recording_the_same_query_id_twice_does_not_duplicate(store):
    """A retried write must not produce two impressions for one search, which
    would double-count every position in the training data."""
    imp = _impression()
    assert store.record(imp) is True
    assert store.record(imp) is True
    assert store.count(imp.tenant_id) == 1


def test_an_impression_with_no_documents_is_still_recorded(store):
    """A zero-result search is a real event and arguably the most interesting
    one on the Query Health screen. Skipping it would bias the log toward
    successful searches."""
    imp = _impression(docs=())
    assert store.record(imp) is True
    got = store.get("acme", imp.query_id)
    assert got.docs == ()
    assert got.query == "ceiling fan"


def test_a_click_can_be_JOINED_back_to_its_impression(store, db):
    """🔴 The assertion the whole behavioural tier rests on.

    Before 2026-08-20 there was no `query_id` anywhere in the codebase, so a
    click could not be joined to the search that produced it. Every click was an
    isolated fact: this document was clicked, at this rank, in a result set
    nobody could reconstruct. Unusable for training and unusable for attribution.
    """
    from csearch.events.model import Consent, EventType
    from csearch.events.service import EventService
    from csearch.events.store import PostgresEventStore

    imp = _impression()
    store.record(imp)

    svc = EventService(PostgresEventStore(db), pepper="test-pepper-not-real")
    assert svc.capture(
        tenant_id="acme",
        site_id="US",
        raw_subject="user-42",
        consent=Consent.GRANTED,
        event_type=EventType.CLICK,
        doc_id="acme!US!A",
        position=1,
        query_id=imp.query_id,
    )

    from sqlalchemy import text

    with db.connect() as conn:
        row = conn.execute(
            text(
                "SELECT e.doc_id, e.position, i.query, i.docs "
                "FROM events e JOIN query_impressions i "
                "  ON e.query_id = i.query_id AND e.tenant_id = i.tenant_id "
                "WHERE e.event_type = 'click'"
            )
        ).mappings().one()

    assert row["doc_id"] == "acme!US!A"
    assert row["position"] == 1
    # And the join yields what the click alone could never say: what ELSE was
    # shown, which is the entire basis of position-bias correction.
    assert [d["doc_id"] for d in row["docs"]] == ["acme!US!A", "acme!US!B"]


def test_a_click_without_a_query_id_is_still_accepted(store, db):
    """Not every interaction comes from a search -- a click on a category page
    has no impression. Requiring query_id would either lose those events or
    tempt an integrator into inventing one, which is worse."""
    from csearch.events.model import Consent, EventType
    from csearch.events.service import EventService
    from csearch.events.store import PostgresEventStore

    svc = EventService(PostgresEventStore(db), pepper="test-pepper-not-real")
    assert svc.capture(
        tenant_id="acme",
        site_id="US",
        raw_subject="user-42",
        consent=Consent.GRANTED,
        event_type=EventType.CLICK,
        doc_id="acme!US!Z",
        position=4,
    )
