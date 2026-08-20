#!/usr/bin/env python3
"""Provision and expire the monthly partitions of the behavioural tables.

Both `query_impressions` and `events` -- they grow together and expire together.

Run from cron, monthly:

    0 3 1 * *  /opt/saral-search/.venv/bin/python \
               /opt/saral-search/ops/bin/partition-events.py --retain-days 90

🔴 A partitioned parent with NO child covering a row's timestamp REJECTS the
insert. So this must run AHEAD of the months being written. `--months-ahead`
defaults to 3 for exactly that reason: a cron job that fails to run for a few
weeks must not take impression capture down with it, and the failure would be
quiet -- searches keep succeeding and simply record nothing.

⚠️ Deliberately an OPERATOR tool and not something the write path does for
itself. Creating a partition is DDL: it takes an ACCESS EXCLUSIVE lock on the
parent and blocks every concurrent insert. A shopper's search must never be the
thing that does that.

Dry-run first when expiring. A dropped partition is not recoverable, and the
data in it cannot be regenerated -- see the behavioural tier design.
"""

import argparse
import os
import sys

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src")
)

from sqlalchemy import create_engine  # noqa: E402

from csearch.events.retention import (  # noqa: E402
    PARTITIONED,
    drop_partitions_older_than,
    ensure_partitions,
    partition_names,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dsn", default=os.environ.get("CSEARCH_DSN"), help="Postgres DSN"
    )
    parser.add_argument("--months-ahead", type=int, default=3)
    parser.add_argument(
        "--retain-days",
        type=int,
        default=None,
        help="drop partitions entirely older than this; omit to only provision",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="say what would be dropped without dropping it",
    )
    args = parser.parse_args()

    if not args.dsn:
        parser.error("no DSN: pass --dsn or set CSEARCH_DSN")

    engine = create_engine(args.dsn, future=True)

    for table in PARTITIONED:
        made = ensure_partitions(engine, months_ahead=args.months_ahead, table=table)
        print(f"{table}: provisioned {len(made)} -- {', '.join(made)}")

    if args.retain_days is None:
        return 0

    if args.dry_run:
        # Report against the SAME predicate the real drop uses, rather than a
        # second implementation of the date maths that could disagree with it.
        from datetime import UTC, datetime, timedelta

        cutoff = datetime.now(UTC) - timedelta(days=args.retain_days)
        print(f"cutoff: {cutoff.isoformat()}")
        for table in PARTITIONED:
            print(f"{table}: existing partitions")
            for name in partition_names(engine, table=table):
                print(f"  {name}")
        print("(dry run -- nothing dropped)")
        return 0

    for table in PARTITIONED:
        dropped = drop_partitions_older_than(
            engine, days=args.retain_days, table=table
        )
        print(
            f"{table}: dropped {len(dropped)} -- {', '.join(dropped) or 'nothing'}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
