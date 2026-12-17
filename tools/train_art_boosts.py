#!/usr/bin/env python3
"""Train Automatic Relevance Tuning (ART) click-boost rules from anonymous event aggregates.

Usage:
  uv run python tools/train_art_boosts.py --tenant acme --out artifacts/art_boosts_acme.json
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
from datetime import UTC, datetime, timedelta

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from sqlalchemy import create_engine  # noqa: E402

from csearch.events.store import PostgresEventStore  # noqa: E402
from csearch.query.art import train_art_boost_map  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--min-impressions", type=int, default=5)
    parser.add_argument("--out", type=pathlib.Path, required=True)
    args = parser.parse_args()

    dsn = os.environ.get("CSEARCH_DSN", "postgresql+psycopg://localhost/csearch_test")
    store = PostgresEventStore(create_engine(dsn, future=True))
    since = datetime.now(UTC) - timedelta(days=args.days)
    aggregates = store.query_doc_click_rates(args.tenant, since=since)
    boost_map = train_art_boost_map(aggregates, min_impressions=args.min_impressions)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(boost_map, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Trained ART boost rules for {len(boost_map)} queries -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
