#!/usr/bin/env bash
#
# Build a search node from Postgres and verify it agrees with an existing one.
#
# NOT SolrCloud replication. Postgres is the source of truth and search nodes
# hold no state, so a node is REBUILT rather than replicated -- which is also
# why a corrupted index is fixed by rebuilding rather than by repairing.
#
#   ./ops/bin/add-search-node.sh http://localhost:8984/solr localhost:9984 acme
#
# 🔴 It refuses to report success unless the new node holds the same document
# count as the reference node. A node that comes up short is worse than no node:
# the load balancer sends it a third of the traffic and a third of shoppers get
# a smaller catalogue, with nothing in any log to say so.
set -euo pipefail

TARGET_SOLR="${1:?usage: add-search-node.sh <solr-url> <zk-host> <tenant>}"
TARGET_ZK="${2:?usage: add-search-node.sh <solr-url> <zk-host> <tenant>}"
TENANT="${3:?usage: add-search-node.sh <solr-url> <zk-host> <tenant>}"

REFERENCE_SOLR="${CSEARCH_REFERENCE_SOLR:-http://localhost:8983/solr}"
COLLECTION="${CSEARCH_COLLECTION:-catalog_esci_v1}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

echo "==> pushing the configset to ${TARGET_ZK}"
# The same validated path the reference node used. A configset copied by hand is
# a configset whose schema can differ from the one that was tested, and an
# invalid one fails SILENTLY: Solr keeps the last good schema and RELOAD still
# answers status 0.
CSEARCH_ZK="$TARGET_ZK" CSEARCH_SOLR_URL="$TARGET_SOLR" \
  ./ops/bin/push-solr-config.sh

echo "==> creating ${COLLECTION} on ${TARGET_SOLR}"
curl -sf "${TARGET_SOLR}/admin/collections?action=CREATE&name=${COLLECTION}\
&numShards=1&replicationFactor=1&collection.configName=catalog" >/dev/null \
  || echo "    collection already exists"

echo "==> projecting every document from Postgres"
# 🔴 reindex(), never load_esci.py and never ingest(). Re-ingesting pushes
# fragments back through the monotonic guard, which correctly drops everything
# Postgres already holds -- MEASURED 2026-08-16: "3,998 ingested, 1,000 dropped
# as stale", exit code 0, index a thousand documents short and nothing said so.
CSEARCH_TARGET_SOLR="$TARGET_SOLR" CSEARCH_TENANT="$TENANT" \
CSEARCH_COLLECTION="$COLLECTION" uv run python - <<'PY'
import os
import pathlib
import sys

sys.path.insert(0, "src")
import sqlalchemy

from csearch.api.deps import Services
from csearch.enrich.orchestrator import EnrichmentOrchestrator
from csearch.feed.service import IngestService
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import FragmentStore
from csearch.index.solr import SolrAdapter
from csearch.model.enums import Domain

target = os.environ["CSEARCH_TARGET_SOLR"]
tenant = os.environ["CSEARCH_TENANT"]
collection = os.environ["CSEARCH_COLLECTION"]

services = Services()
adapter = SolrAdapter(target)

enrichers = []
model_dir = pathlib.Path("models/multilingual-e5-small-onnx")
if (model_dir / "model.onnx").exists():
    from csearch.enrich.embedder import TextEmbedder

    enrichers = [EnrichmentOrchestrator([TextEmbedder(model_dir)])]

store = FragmentStore(services.engine)
svc = IngestService(
    store=store, adapter=adapter, collection=collection,
    precedence=PrecedenceConfig(
        order={d: ["pim", "erp", "wms", "amazon", "academy"] for d in Domain}),
    enrichers=enrichers,
)

keys = store.resolution_keys(tenant)
print(f"    {len(keys):,} resolution keys in Postgres")
projected = 0
for start in range(0, len(keys), 500):
    projected += svc._project(tenant, sorted(keys[start:start + 500]))
print(f"    projected {projected:,}")
PY

echo "==> verifying the new node agrees with ${REFERENCE_SOLR}"
count() {
  curl -sf "$1/${COLLECTION}/select?q=*:*&rows=0&wt=json" \
    | python3 -c "import json,sys; print(json.load(sys.stdin)['response']['numFound'])"
}
REF="$(count "$REFERENCE_SOLR")"
NEW="$(count "$TARGET_SOLR")"
echo "    reference ${REF}   new ${NEW}"

if [ "$REF" != "$NEW" ]; then
  echo
  echo "REFUSING to report success: the new node holds ${NEW} documents and the"
  echo "reference holds ${REF}. Do NOT put this node behind the load balancer."
  exit 1
fi

echo
echo "OK — ${NEW} documents on both nodes."
echo "Run the parity test before routing traffic:"
echo "  CSEARCH_SOLR_URL_B=${TARGET_SOLR} uv run pytest tests/ha -v"
