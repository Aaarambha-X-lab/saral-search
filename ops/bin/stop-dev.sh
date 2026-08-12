#!/usr/bin/env bash
set -euo pipefail
SOLR_HOME="${HOME}/opt/solr-9.10.1"
export JAVA_HOME="/opt/homebrew/opt/openjdk@21"
"${SOLR_HOME}/bin/solr" stop -p 8983 || true
echo "solr stopped (postgres left running)"
