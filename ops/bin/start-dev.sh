#!/usr/bin/env bash
set -euo pipefail

SOLR_VERSION="${CSEARCH_SOLR_VERSION:-10.0.0}"
SOLR_HOME="${CSEARCH_SOLR_HOME:-${HOME}/opt/solr-${SOLR_VERSION}}"

# Auto-detect JAVA_HOME across macOS (Apple Silicon / Intel) and Linux
if [ -z "${JAVA_HOME:-}" ]; then
  for candidate in \
    "/opt/homebrew/opt/openjdk@21" \
    "/usr/local/opt/openjdk@21" \
    "/usr/lib/jvm/java-21-openjdk-amd64" \
    "/usr/lib/jvm/java-21-openjdk-arm64" \
    "/usr/lib/jvm/java-21-openjdk"; do
    if [ -d "${candidate}" ]; then
      export JAVA_HOME="${candidate}"
      break
    fi
  done
fi

# Start PostgreSQL 17 across macOS Homebrew or Linux systemd
if ! pg_isready -q 2>/dev/null; then
  if command -v brew >/dev/null 2>&1; then
    brew services start postgresql@17 || true
  elif command -v systemctl >/dev/null 2>&1; then
    sudo systemctl start postgresql || true
  fi
fi

until pg_isready -q; do echo "waiting for postgres..."; sleep 1; done
echo "postgres ready"

psql -d postgres -tc "SELECT 1 FROM pg_database WHERE datname='csearch_test'" \
  | grep -q 1 || psql -d postgres -c "CREATE DATABASE csearch_test"
echo "database csearch_test ready"

if [ ! -x "${SOLR_HOME}/bin/solr" ]; then
  echo "Solr ${SOLR_VERSION} not found at ${SOLR_HOME}; installing via ops/bin/setup-solr.sh..."
  ./ops/bin/setup-solr.sh
fi

# Solr 10 runs SolrCloud by default (with embedded ZooKeeper on :9983)
"${SOLR_HOME}/bin/solr" start -p 8983 || echo "solr already running"

until curl -sf "http://localhost:8983/solr/admin/info/system" >/dev/null; do
  echo "waiting for solr..."; sleep 1
done
echo "solr ready at http://localhost:8983/solr"
