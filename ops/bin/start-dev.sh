#!/usr/bin/env bash
set -euo pipefail

SOLR_VERSION="10.0.0"
SOLR_HOME="${HOME}/opt/solr-${SOLR_VERSION}"
export JAVA_HOME="/opt/homebrew/opt/openjdk@21"

brew services start postgresql@17 || true

until pg_isready -q; do echo "waiting for postgres..."; sleep 1; done
echo "postgres ready"

psql -d postgres -tc "SELECT 1 FROM pg_database WHERE datname='csearch_test'" \
  | grep -q 1 || psql -d postgres -c "CREATE DATABASE csearch_test"
echo "database csearch_test ready"

# Solr 10 runs SolrCloud by default (with embedded ZooKeeper) unless --user-managed
# is passed, so the old "-c" flag is no longer accepted (it errors: "-c is not
# supported by this script"). Dev only; prod uses external ZK.
"${SOLR_HOME}/bin/solr" start -p 8983 || echo "solr already running"

until curl -sf "http://localhost:8983/solr/admin/info/system" >/dev/null; do
  echo "waiting for solr..."; sleep 1
done
echo "solr ready at http://localhost:8983/solr"
