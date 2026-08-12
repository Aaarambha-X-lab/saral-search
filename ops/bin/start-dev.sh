#!/usr/bin/env bash
set -euo pipefail

SOLR_VERSION="9.10.1"
SOLR_HOME="${HOME}/opt/solr-${SOLR_VERSION}"
export JAVA_HOME="/opt/homebrew/opt/openjdk@21"

brew services start postgresql@17 || true

until pg_isready -q; do echo "waiting for postgres..."; sleep 1; done
echo "postgres ready"

psql -d postgres -tc "SELECT 1 FROM pg_database WHERE datname='csearch_test'" \
  | grep -q 1 || psql -d postgres -c "CREATE DATABASE csearch_test"
echo "database csearch_test ready"

# -c starts SolrCloud with embedded ZooKeeper (dev only; prod uses external ZK)
"${SOLR_HOME}/bin/solr" start -c -p 8983 || echo "solr already running"

until curl -sf "http://localhost:8983/solr/admin/info/system" >/dev/null; do
  echo "waiting for solr..."; sleep 1
done
echo "solr ready at http://localhost:8983/solr"
