"""Monthly partitions, so retention is a DROP rather than a DELETE.

Deleting 90 days of impressions from one table is the slowest possible way to
honour a retention promise: it scans, it writes tombstones, it bloats, and it
leaves the disk exactly as full as it was until a vacuum catches up. `DROP TABLE`
on a monthly child is O(1) and actually returns the space.

🔴 Partitioning has a consequence that surfaced only when writing this:

A UNIQUE index on a partitioned table MUST include the partition key. So the
impression's uniqueness is `(tenant_id, query_id, at)`, not `(tenant_id,
query_id)` -- and that breaks retry-idempotency if `at` is defaulted by the
server, because a retry gets a different `now()` and inserts a second row.

The fix is that `at` is the time the SEARCH happened, supplied by the caller,
not the time the row was written. That is the more correct model anyway: write
time and event time are different facts and only one of them is about the
shopper.
"""

from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from csearch.events.impressions import Impression, PostgresImpressionStore
from csearch.events.retention import (
    drop_partitions_older_than,
    ensure_partitions,
    partition_names,
)

pytestmark = pytest.mark.live

JAN = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
FEB = datetime(2026, 2, 15, 12, 0, tzinfo=UTC)


@pytest.fixture()
def store(db) -> PostgresImpressionStore:
    return PostgresImpressionStore(db)


def _imp(at: datetime, query_id: str = "q1") -> Impression:
    return Impression(
        query_id=query_id, tenant_id="acme", site_id="US", query="fan", at=at
    )


def test_a_row_lands_in_the_partition_for_ITS_month(db, store):
    ensure_partitions(db, around=JAN, months_ahead=2)

    assert store.record(_imp(JAN, "jan")) is True
    assert store.record(_imp(FEB, "feb")) is True

    with db.connect() as conn:
        jan = conn.execute(
            text("SELECT count(*) FROM query_impressions_2026_01")
        ).scalar_one()
        feb = conn.execute(
            text("SELECT count(*) FROM query_impressions_2026_02")
        ).scalar_one()
    assert (jan, feb) == (1, 1)


def test_a_write_with_NO_partition_fails_LOUDLY_rather_than_silently(db, store):
    """The failure mode this whole file exists to prevent.

    A partitioned parent with no matching child rejects the insert. That is
    correct -- but `record()` never raises, so without the drop counter it would
    look exactly like a successful search that happened to log nothing.
    """
    ensure_partitions(db, around=JAN, months_ahead=1)
    # Far enough out that the conftest's wide provisioning window cannot cover
    # it. Asserting "no partition exists" against a fixture that provisions
    # several years is otherwise a test of the fixture, not of the store.
    far_future = datetime(2099, 6, 15, tzinfo=UTC)

    before = store.dropped
    assert store.record(_imp(far_future, "orphan")) is False
    assert store.dropped == before + 1, "a partition miss was swallowed"


def test_ensure_partitions_is_idempotent(db):
    """It runs from cron. A second run must not fail, and must not recreate a
    child -- recreating would drop the rows inside it."""
    ensure_partitions(db, around=JAN, months_ahead=2)
    ensure_partitions(db, around=JAN, months_ahead=2)
    assert "query_impressions_2026_01" in partition_names(db)


def test_dropping_old_partitions_removes_them_and_keeps_the_rest(db, store):
    ensure_partitions(db, around=JAN, months_ahead=2)
    store.record(_imp(JAN, "jan"))
    store.record(_imp(FEB, "feb"))

    # As of 15 Feb with a 14-day window the cutoff is 1 Feb, and January's
    # partition ENDS at 1 Feb -- so the whole of it is outside the window.
    dropped = drop_partitions_older_than(db, days=14, now=FEB)

    assert "query_impressions_2026_01" in dropped
    assert "query_impressions_2026_02" not in dropped
    assert store.count("acme") == 1, "February's data was taken with January's"


def test_a_partition_only_PARTLY_outside_the_window_is_KEPT(db, store):
    """🔴 The conservatism that makes this safe, and my own first expectation
    was wrong about it.

    As of 15 Feb with a 30-day window the cutoff is 16 Jan -- so January's
    partition still holds in-window data from the 16th to the 31st. Dropping it
    would destroy two weeks of retained data to reclaim two weeks of expired
    data, and would report success. A partition goes only when its LAST day is
    past the cutoff.
    """
    ensure_partitions(db, around=JAN, months_ahead=2)
    store.record(_imp(JAN, "jan"))

    # Name the partition rather than assert the whole list is empty: the
    # conftest provisions a wide window, so other months are legitimately
    # expired and dropping THOSE is correct.
    dropped = drop_partitions_older_than(db, days=30, now=FEB)
    assert "query_impressions_2026_01" not in dropped
    assert store.count("acme") == 1


def test_dropping_never_removes_a_partition_that_is_still_IN_WINDOW(db):
    """The expensive mistake. A retention job that is one month too eager
    destroys training data that cannot be regenerated, and reports success."""
    ensure_partitions(db, around=JAN, months_ahead=2)
    dropped = drop_partitions_older_than(db, days=365, now=FEB)
    assert "query_impressions_2026_01" not in dropped
    assert "query_impressions_2026_02" not in dropped


def test_a_retried_write_does_not_duplicate_across_the_partition_key(db, store):
    """🔴 The property partitioning nearly broke.

    Uniqueness must include the partition key, so it is (tenant_id, query_id,
    at). If `at` were the WRITE time, a retry a millisecond later would be a
    different key and insert a second row -- double-counting every position in
    the training data, silently. `at` is the SEARCH time and the caller owns it.
    """
    ensure_partitions(db, around=JAN, months_ahead=2)
    imp = _imp(JAN, "retried")

    assert store.record(imp) is True
    assert store.record(imp) is True
    assert store.count("acme") == 1
