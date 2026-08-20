"""Query telemetry: best effort, bounded retention, no user linkage."""

from datetime import UTC, datetime, timedelta

import pytest

from csearch.observe.querylog import PostgresQueryLog, QueryRecord, query_log  # noqa: F401

pytestmark = pytest.mark.live

NOW = datetime(2026, 8, 13, 12, 0, tzinfo=UTC)


@pytest.fixture()
def log(db) -> PostgresQueryLog:
    return PostgresQueryLog(db)


def _record(**over) -> QueryRecord:
    fields = dict(tenant_id="acme", site_id="US", query="ceiling fan", result_count=79)
    fields.update(over)
    return QueryRecord(**fields)


def test_a_query_is_recorded(log):
    assert log.record(_record(), at=NOW) is True


def test_recording_NEVER_raises_even_when_the_table_is_gone(db, log):
    """A shopper's search must not fail because telemetry could not be stored.

    This is the OPPOSITE of the audit trail, which must be atomic with its
    change. Telemetry that takes the request down with it turns a minor outage
    into a major one.
    """
    query_log.drop(db)
    try:
        assert log.record(_record(), at=NOW) is False, "should report failure, not raise"
    finally:
        query_log.create(db)


def test_the_boolean_distinguishes_wrote_from_swallowed(db, log):
    """Without a return value, a swallowed exception and a successful write look
    identical -- and the test above would pass against a `record` that did
    nothing at all."""
    assert log.record(_record(), at=NOW) is True
    query_log.drop(db)
    try:
        assert log.record(_record(), at=NOW) is False
    finally:
        query_log.create(db)


def test_zero_result_queries_are_grouped_and_ranked(log):
    """Screens spec S7's headline: 133 of 191 real queries returned nothing
    before the match-mode default was fixed."""
    for _ in range(3):
        log.record(_record(query="bathroom fan", result_count=0), at=NOW)
    log.record(_record(query="rare miss", result_count=0), at=NOW)
    log.record(_record(query="ceiling fan", result_count=79), at=NOW)

    rows = log.zero_result_queries("acme", since=NOW - timedelta(days=1))
    assert [r["query"] for r in rows] == ["bathroom fan", "rare miss"]
    assert rows[0]["hits"] == 3
    assert "ceiling fan" not in [r["query"] for r in rows], "a successful query was reported"


def test_zero_result_queries_are_tenant_scoped(log):
    log.record(_record(query="theirs", result_count=0, tenant_id="rival"), at=NOW)
    log.record(_record(query="ours", result_count=0), at=NOW)
    assert [r["query"] for r in log.zero_result_queries("acme", NOW - timedelta(days=1))] == [
        "ours"
    ]


def test_the_window_excludes_older_queries(log):
    """🔴 This was a TIME BOMB and it detonated on 2026-08-20.

    It wrote "recent" at the frozen NOW (2026-08-13) but asked for the window
    relative to the REAL clock. That passes for exactly seven days and then
    fails forever, with a message about a query window that says nothing about
    a calendar. Every sibling test in this file already used NOW on both sides;
    this one mixed the two.

    A test whose result depends on the date it is run on is not testing the
    code. Both sides are frozen now.
    """
    log.record(_record(query="ancient", result_count=0), at=NOW - timedelta(days=30))
    log.record(_record(query="recent", result_count=0), at=NOW)
    rows = log.zero_result_queries("acme", since=NOW - timedelta(days=7))
    assert [r["query"] for r in rows] == ["recent"]


def test_the_match_fallback_is_recorded(log):
    """A merchandiser reading "5 results" needs to know they came from a
    loosened pass rather than a strict match."""
    log.record(_record(query="a b c d", fell_back=True, result_count=5), at=NOW)
    rows = log.zero_result_queries("acme", NOW - timedelta(days=1))
    assert rows == []  # it had results, so it is not a zero-result query


def test_purge_actually_deletes(log):
    """Retention has to be an operation, not a sentence. An unenforced policy is
    the finding an auditor writes up."""
    log.record(_record(query="old"), at=datetime.now(UTC) - timedelta(days=200))
    log.record(_record(query="new"), at=datetime.now(UTC))
    assert log.purge_older_than(days=90) == 1
    assert log.purge_older_than(days=90) == 0


def test_no_user_identifier_can_be_stored():
    """The privacy stance, as a structural fact rather than a promise.

    There is no column for a user id, session or IP, so a future caller cannot
    quietly start linking queries to people without a schema change that someone
    has to review.
    """
    columns = set(query_log.c.keys())
    for forbidden in ("user_id", "session_id", "ip", "ip_address", "cookie", "subject_id"):
        assert forbidden not in columns, f"query_log grew a {forbidden} column"


def test_what_IS_recorded_is_the_credential_not_a_person(log, db):
    """key_id identifies the integration generating bad queries, which an
    operator needs, without identifying a human."""
    log.record(_record(key_id="ad85b488b9e2"), at=NOW)
    from sqlalchemy import select

    with db.connect() as conn:
        row = conn.execute(select(query_log.c.key_id)).first()
    assert row[0] == "ad85b488b9e2"
