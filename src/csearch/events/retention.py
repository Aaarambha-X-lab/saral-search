"""Monthly partitions for `query_impressions`, and the retention that drops them.

Retention has to be an OPERATION, not a sentence in a policy document. The
version an auditor accepts is the one that runs.

`DROP TABLE` on a monthly child is O(1) and returns the disk immediately.
Deleting 90 days of rows from one table scans, writes a tombstone per row,
bloats the heap, and gives the space back whenever autovacuum next gets to it --
which on a busy box is not a time anyone can name.

🔴 The cost of partitioning: a partitioned parent with NO child covering a row's
timestamp REJECTS the insert. So `ensure_partitions` must run AHEAD of the
months being written. It is idempotent and cheap, so the right cadence is
monthly from cron with `months_ahead` comfortably greater than one -- a job that
fails to run for a few weeks must not take search telemetry down with it.

⚠️ Deliberately NOT automatic on write. Creating a partition from the insert
path would mean a shopper's search occasionally does DDL, taking an ACCESS
EXCLUSIVE lock on the parent and blocking every concurrent insert. Provisioning
is an operator's job with an operator's schedule.
"""

import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, text

# The tables that carry behavioural data and expire together. Both are range
# -partitioned by month for the same reason and on the same schedule.
#
# `events` was left un-partitioned through Phase 0 and retained by DELETE, which
# is the slow instrument: scan, a tombstone per row, bloat, and the disk returns
# whenever autovacuum gets to it. Two tables that grow together and expire
# together should not differ in that.
PARTITIONED = ("query_impressions", "events")

DEFAULT_TABLE = "query_impressions"

# Child names are built from integers we formatted ourselves, never from input.
# The assertion below is a belt-and-braces guard: these strings are interpolated
# into DDL, where bound parameters are not available.
_SAFE = re.compile(r"^[a-z0-9_]+$")


def _child(table: str, year: int, month: int) -> str:
    return f"{table}_{year:04d}_{month:02d}"


def _month_start(when: datetime) -> datetime:
    return datetime(when.year, when.month, 1, tzinfo=UTC)


def _next_month(when: datetime) -> datetime:
    return (
        datetime(when.year + 1, 1, 1, tzinfo=UTC)
        if when.month == 12
        else datetime(when.year, when.month + 1, 1, tzinfo=UTC)
    )


def ensure_partitions(
    engine: Engine,
    around: datetime | None = None,
    months_ahead: int = 3,
    table: str = DEFAULT_TABLE,
) -> list[str]:
    """Create the monthly children covering `around` and the next `months_ahead`.

    Idempotent -- `IF NOT EXISTS`, so a re-run neither fails nor recreates a
    child. Recreating one would silently drop every row inside it, which is why
    this is not written as DROP-then-CREATE.

    Returns the names it ensured, so a caller can log what it provisioned.
    """
    start = _month_start(around or datetime.now(UTC))
    made = []
    with engine.begin() as conn:
        for _ in range(months_ahead + 1):
            end = _next_month(start)
            name = _child(table, start.year, start.month)
            assert _SAFE.match(name) and _SAFE.match(table), (name, table)
            conn.execute(
                text(
                    f"CREATE TABLE IF NOT EXISTS {name} "
                    f"PARTITION OF {table} "
                    f"FOR VALUES FROM ('{start.isoformat()}') "
                    f"TO ('{end.isoformat()}')"
                )
            )
            made.append(name)
            start = end
    return made


def partition_names(engine: Engine, table: str = DEFAULT_TABLE) -> list[str]:
    """Every child partition currently attached, oldest first."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.relname FROM pg_inherits i "
                "JOIN pg_class c ON c.oid = i.inhrelid "
                "JOIN pg_class p ON p.oid = i.inhparent "
                "WHERE p.relname = :parent ORDER BY c.relname"
            ),
            {"parent": table},
        ).scalars()
        return list(rows)


def drop_partitions_older_than(
    engine: Engine,
    days: int,
    now: datetime | None = None,
    table: str = DEFAULT_TABLE,
) -> list[str]:
    """Drop every partition whose whole range predates the cutoff.

    🔴 The WHOLE range. A partition is dropped only when its LAST day is older
    than the cutoff, never when its first day is -- an off-by-one-month here
    destroys training data that cannot be regenerated, and reports success while
    doing it.
    """
    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    dropped = []
    with engine.begin() as conn:
        for name in partition_names(engine, table=table):
            match = re.fullmatch(rf"{table}_(\d{{4}})_(\d{{2}})", name)
            if not match:
                # A child nobody here created. Leaving it alone is the only safe
                # thing to do: this function cannot know what its range is.
                continue
            year, month = int(match.group(1)), int(match.group(2))
            partition_end = _next_month(datetime(year, month, 1, tzinfo=UTC))
            if partition_end <= cutoff:
                assert _SAFE.match(name), name
                conn.execute(text(f"DROP TABLE IF EXISTS {name}"))
                dropped.append(name)
    return dropped
