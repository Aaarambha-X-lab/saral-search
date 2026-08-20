"""`events` gets the same monthly partitions `query_impressions` already has.

Left un-partitioned in Phase 0, so retention there was still a DELETE: scan,
tombstone per row, bloat, and the disk comes back whenever autovacuum gets to
it. The two tables grow together and expire together, so having one O(1) and the
other O(rows) is a difference with no reason behind it.

🔴 Free to do ONLY because capture has never run in production. Partitioning an
existing table is a full rewrite under an ACCESS EXCLUSIVE lock; partitioning an
empty one is a DDL statement.
"""

from datetime import UTC, datetime, timedelta

import pytest

from csearch.events.model import Consent, EventType
from csearch.events.retention import (
    drop_partitions_older_than,
    ensure_partitions,
    partition_names,
)
from csearch.events.service import EventService
from csearch.events.store import PostgresEventStore

pytestmark = pytest.mark.live

JAN = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
FEB = datetime(2026, 2, 15, 12, 0, tzinfo=UTC)
PEPPER = "test-pepper-not-a-real-secret"


@pytest.fixture()
def svc(db):
    return EventService(PostgresEventStore(db), pepper=PEPPER, now=lambda: JAN)


def _capture(svc, subject="user-42"):
    return svc.capture(
        tenant_id="acme",
        site_id="US",
        raw_subject=subject,
        consent=Consent.GRANTED,
        event_type=EventType.SEARCH,
        query="ceiling fan",
    )


def test_an_event_lands_in_the_partition_for_its_month(db, svc):
    ensure_partitions(db, table="events", around=JAN, months_ahead=2)
    assert _capture(svc) is True

    from sqlalchemy import text

    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM events_2026_01")).scalar_one() == 1


def test_both_tables_are_partitioned_independently(db):
    ensure_partitions(db, table="events", around=JAN, months_ahead=1)
    ensure_partitions(db, table="query_impressions", around=JAN, months_ahead=1)

    assert "events_2026_01" in partition_names(db, table="events")
    assert "events_2026_01" not in partition_names(db, table="query_impressions")


def test_dropping_events_partitions_does_not_touch_impressions(db, svc):
    """The tables expire on the SAME schedule but must not expire each other --
    a retention job that took the wrong table's partitions would destroy data it
    was never asked about, and report success."""
    ensure_partitions(db, table="events", around=JAN, months_ahead=2)
    ensure_partitions(db, table="query_impressions", around=JAN, months_ahead=2)

    dropped = drop_partitions_older_than(db, days=14, now=FEB, table="events")

    # Name it rather than compare the whole list: conftest provisions a wide
    # window, so other months are legitimately expired too and dropping THOSE
    # is correct. What must hold is that only `events` children were touched.
    assert "events_2026_01" in dropped
    assert all(name.startswith("events_") for name in dropped)
    assert "query_impressions_2026_01" in partition_names(db, table="query_impressions")


def test_erasure_still_works_ACROSS_partitions(db, svc):
    """The one that would be easy to break. A subject's events span months, so
    erasure has to reach every partition -- and a DELETE on a partitioned parent
    does, but only if the query is not accidentally scoped to one child."""
    ensure_partitions(db, table="events", around=JAN, months_ahead=2)

    svc._now = lambda: JAN
    _capture(svc)
    svc._now = lambda: FEB
    _capture(svc)

    assert len(svc.export_subject("acme", "user-42")) == 2
    assert svc.erase_subject("acme", "user-42") == 2
    assert svc.export_subject("acme", "user-42") == []


def test_retention_purge_still_works_on_the_partitioned_table(db, svc):
    """purge_older_than is DELETE-based and stays -- partitions are the coarse
    instrument, this is the fine one. It must keep working, not silently stop."""
    ensure_partitions(db, table="events", around=datetime.now(UTC), months_ahead=1)
    ensure_partitions(
        db, table="events", around=datetime.now(UTC) - timedelta(days=400), months_ahead=1
    )

    store = PostgresEventStore(db)
    old = datetime.now(UTC) - timedelta(days=400)
    svc._now = lambda: old
    _capture(svc)
    svc._now = lambda: datetime.now(UTC)
    _capture(svc)

    assert store.purge_older_than(days=90) == 1
