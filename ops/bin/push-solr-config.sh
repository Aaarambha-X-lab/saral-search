#!/usr/bin/env bash
set -euo pipefail

# Push the catalog configset to ZooKeeper and reload the collections that use it.
#
# WHY THIS EXISTS: editing ops/solr/configsets/catalog/conf/ does nothing on its
# own -- SolrCloud reads the configset from ZooKeeper, not from disk. Worse, an
# invalid configset FAILS SILENTLY: Solr keeps the last good schema and the
# RELOAD call still answers "status": 0. A schema change can therefore look
# applied while every new field is missing.
#
# So this script validates the XML BEFORE uploading, and verifies a named field
# is live AFTER reloading. Both checks are the point; do not skip them.
#
# The trap that motivated it: a double hyphen inside an XML comment is invalid
# XML. It reads as a harmless note and silently discards the whole schema.

SOLR_VERSION="10.0.0"
SOLR_HOME="${HOME}/opt/solr-${SOLR_VERSION}"
export JAVA_HOME="${JAVA_HOME:-/opt/homebrew/opt/openjdk@21}"

# Overridable so a new schema can be uploaded WITHOUT touching live collections.
#
# 🔴 The reload loop below reloads every collection using CONFIG_NAME. Pushing a
# docValues change under the live name therefore reloads the live collection,
# whose segments still hold the OLD docValues type -- and every write returns 400
# until the collection is rebuilt. Measured 2026-08-16 on catalog_esci_v1.
#
# So for a schema change: push under a NEW name, build the new collection with
# it, verify, swap the alias. The live collection keeps its old configset until
# the swap, and never stops accepting writes.
#
#     CSEARCH_CONFIGSET=catalog_20260816 ./ops/bin/push-solr-config.sh
CONFIG_NAME="${CSEARCH_CONFIGSET:-catalog}"
CONFIG_DIR="$(cd "$(dirname "$0")/../.." && pwd)/ops/solr/configsets/catalog"
# Overridable so a SECOND search node can be built with the same configset by
# the same validated path. A node configured any other way is a node whose
# schema can differ from the one that was tested.
ZK="${CSEARCH_ZK:-localhost:9983}"
SOLR_URL="${CSEARCH_SOLR_URL:-http://localhost:8983/solr}"

# Optional: a field name to assert is live after the reload.
VERIFY_FIELD="${1:-}"

echo "==> validating XML in ${CONFIG_DIR}/conf"
python3 - "$CONFIG_DIR" <<'PY'
import pathlib
import sys
import xml.etree.ElementTree as ET

conf = pathlib.Path(sys.argv[1]) / "conf"
failed = False
for path in sorted(conf.glob("*.xml")):
    try:
        ET.parse(path)
        print(f"    ok   {path.name}")
    except ET.ParseError as exc:
        failed = True
        print(f"    FAIL {path.name}: {exc}")
if failed:
    print("\nrefusing to upload a broken configset -- Solr would keep the old one "
          "and still answer status 0")
    raise SystemExit(1)
PY

echo "==> uploading configset '${CONFIG_NAME}' to ZooKeeper"
"${SOLR_HOME}/bin/solr" zk upconfig -n "${CONFIG_NAME}" -d "${CONFIG_DIR}" -z "${ZK}" 2>&1 \
  | grep -v "WARN" || true

echo "==> reloading collections using '${CONFIG_NAME}'"
collections=$(curl -sf "${SOLR_URL}/admin/collections?action=CLUSTERSTATUS&wt=json" \
  | python3 -c "
import json,sys
d=json.load(sys.stdin)['cluster']['collections']
print(' '.join(n for n,c in d.items() if c.get('configName')=='${CONFIG_NAME}'))
")

for c in ${collections}; do
  curl -sf "${SOLR_URL}/admin/collections?action=RELOAD&name=${c}" >/dev/null
  echo "    reloaded ${c}"
done

if [ -n "${VERIFY_FIELD}" ]; then
  echo "==> verifying field '${VERIFY_FIELD}' is live"
  sleep 2
  for c in ${collections}; do
    code=$(curl -s -o /dev/null -w "%{http_code}" \
      "${SOLR_URL}/${c}/schema/fields/${VERIFY_FIELD}")
    if [ "${code}" != "200" ]; then
      echo "    ERROR: ${c} does not have ${VERIFY_FIELD} (http ${code})"
      echo "    The upload reported success. That is exactly the silent failure"
      echo "    this check exists to catch."
      exit 1
    fi
    echo "    ${c} has ${VERIFY_FIELD}"
  done
fi

echo "OK"
