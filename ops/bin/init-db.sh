#!/usr/bin/env bash
set -euo pipefail

# Create the application schema.
#
# WHY THIS EXISTS: the test suite creates its tables via the `db` fixture
# (metadata.create_all) and drops them afterwards, so a green suite says nothing
# about whether a real database has a schema. It did not: csearch_test had ZERO
# tables while the service answered searches with HTTP 200, because
# PipelineRunner records a stage exception in diag and keeps going. Merchandising
# silently did nothing.
#
# EVERY schema module must be imported before create_all: rules/schema.py adds
# its tables to fragments/schema.py's MetaData, so importing only one creates
# half the schema.

DSN="${CSEARCH_DSN:-postgresql+psycopg://localhost/csearch_test}"
cd "$(dirname "$0")/../.."

.venv/bin/python - "$DSN" <<'PY'
import sys

from sqlalchemy import create_engine, inspect

from csearch.fragments.schema import metadata
import csearch.events.store  # noqa: F401  -- registers events on `metadata`
import csearch.observe.querylog  # noqa: F401  -- registers query_log on `metadata`
import csearch.audit.schema  # noqa: F401  -- registers audit_log on `metadata`
import csearch.auth.schema  # noqa: F401  -- registers api_keys on `metadata`
import csearch.feed.schema  # noqa: F401  -- registers fast_lane_watermarks + bundle_dependencies
import csearch.registry.schema  # noqa: F401  -- registers attribute_registry
import csearch.rules.schema  # noqa: F401  -- registers rules + synonyms on `metadata`
import csearch.experience.schema  # noqa: F401  -- registers pages on the same `metadata`
import csearch.capability.schema  # noqa: F401  -- registers tenant_capability + tenant_privacy_ack
import csearch.registry.type_schema  # noqa: F401 -- registers `attribute_type_ledger`
import csearch.events.ledger  # noqa: F401  -- registers subject_ledger
import csearch.events.impressions  # noqa: F401  -- registers query_impressions

engine = create_engine(sys.argv[1], future=True)
metadata.create_all(engine)

# query_impressions is RANGE-partitioned by month. create_all builds the PARENT
# only, and a partitioned parent with no matching child rejects every insert --
# so a deployment that skipped this would serve searches normally and silently
# record no impressions at all. Idempotent; also belongs in a monthly cron.
from csearch.events.retention import ensure_partitions  # noqa: E402

from csearch.events.retention import PARTITIONED  # noqa: E402

for _table in PARTITIONED:
    made = ensure_partitions(engine, months_ahead=3, table=_table)
    print(f"{_table} partitions:", ", ".join(made))

present = set(inspect(engine).get_table_names())
expected = set(metadata.tables)
missing = expected - present
if missing:
    print(f"ERROR: still missing {sorted(missing)}")
    raise SystemExit(1)
print("schema ready:", ", ".join(sorted(expected)))
PY
