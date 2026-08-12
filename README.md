# csearch — commerce search platform core

Core of a commerce search platform. The Fragment Store (Postgres) is the source of
truth; Solr is a disposable projection rebuilt via blue/green alias swap.

## Design documents

- Spec: `docs/superpowers/specs/2026-08-11-commerce-search-core-design.md`
- Plan: `docs/superpowers/plans/2026-08-11-core-foundation.md`
- LLM consults (with corrections applied): `docs/CONSULTS/`

## Prerequisites

- Python 3.12 via `uv` (system Python 3.14 is too new for several ML wheels)
- Java 21 via `brew install openjdk@21` (Solr 10's minimum supported Java version)
- PostgreSQL 17 via `brew install postgresql@17`
- Apache Solr 10.0.0 — installed by `ops/bin/setup-solr.sh`

## Getting started

```bash
uv sync
./ops/bin/setup-solr.sh
./ops/bin/start-dev.sh

# create the test collection (first run only)
export JAVA_HOME=/opt/homebrew/opt/openjdk@21
~/opt/solr-10.0.0/bin/solr zk upconfig -n catalog -d ops/solr/configsets/catalog -z localhost:9983
curl -s "http://localhost:8983/solr/admin/collections?action=CREATE&name=catalog_test_v1&numShards=1&replicationFactor=1&collection.configName=catalog"

uv run pytest -v          # regression suite (spikes excluded)
uv run pytest -m spike -s # architecture spikes, with output
uv run ruff check .
```

Tests run against **live local Postgres and Solr**, not mocks. No container runtime is
required or used.

## Module boundaries

| Module | Owns | Knows nothing about |
|---|---|---|
| `model/` | Data contracts, pure | I/O of any kind |
| `fragments/` | Postgres | Solr |
| `index/` | Solr — the only place Solr syntax appears | Postgres |
| `query/` | Orchestration | Either datastore directly |
