#!/usr/bin/env python
"""Delete behavioural events past their retention window.

    ./ops/bin/purge-events.py            # uses CSEARCH_EVENT_RETENTION_DAYS (180)
    ./ops/bin/purge-events.py --days 90

Run from cron, alongside purge-query-log.py.

Retention is the ONLY thing bounding how long behavioural data about a person is
held, and it is the control an auditor checks first. A policy that is not
enforced by something that RUNS is a sentence in a document.

⚠️ It is also the backstop for pepper rotation: rotating the pepper orphans every
previously written subject_id, so those rows can no longer be reached by an
erasure request. Retention is what eventually removes them -- see docs/PRIVACY.md.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from sqlalchemy import create_engine  # noqa: E402

from csearch.events.store import PostgresEventStore  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--days",
        type=int,
        default=int(os.environ.get("CSEARCH_EVENT_RETENTION_DAYS", "180")),
    )
    args = parser.parse_args()
    dsn = os.environ.get("CSEARCH_DSN", "postgresql+psycopg://localhost/csearch_test")
    deleted = PostgresEventStore(create_engine(dsn, future=True)).purge_older_than(args.days)
    print(f"purged {deleted} event(s) older than {args.days} days")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
