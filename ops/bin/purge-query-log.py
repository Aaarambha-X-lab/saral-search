#!/usr/bin/env python
"""Delete query telemetry past its retention window.

    ./ops/bin/purge-query-log.py            # uses CSEARCH_QUERY_LOG_DAYS (90)
    ./ops/bin/purge-query-log.py --days 30

Run it from cron. Retention that is not enforced by something that RUNS is a
policy sentence, and a policy sentence is the finding an auditor writes up.

WHY THIS EXISTS AT ALL: query_log stores no user id, session or IP, so a query
cannot be tied to a person from it. But FREE-TEXT QUERIES CAN CONTAIN PERSONAL
DATA -- people search their own name, an order number, occasionally an email.
Bounded retention is what keeps that from accumulating indefinitely.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from sqlalchemy import create_engine  # noqa: E402

from csearch.observe.querylog import PostgresQueryLog  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--days",
        type=int,
        default=int(os.environ.get("CSEARCH_QUERY_LOG_DAYS", "90")),
        help="delete rows older than this many days",
    )
    args = parser.parse_args()

    dsn = os.environ.get("CSEARCH_DSN", "postgresql+psycopg://localhost/csearch_test")
    deleted = PostgresQueryLog(create_engine(dsn, future=True)).purge_older_than(args.days)
    print(f"purged {deleted} query log row(s) older than {args.days} days")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
