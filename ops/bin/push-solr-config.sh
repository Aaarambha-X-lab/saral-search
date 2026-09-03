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

# Solr BASIC AUTH, using the same variable names the application reads
# (csearch.api.config). Empty on a dev box, required on any deployment that ran
# enable-solr-auth.sh.
#
# 🔴 Without this the admin calls below return a 401 HTML page, the collection
# list parses to nothing, the reload loop runs zero times, and the script prints
# OK. Measured against VPS3 on 2026-08-16: a configset uploaded, nothing
# reloaded, success reported. That is precisely the silent-schema-failure this
# script was written to prevent, reproduced inside the script itself.
SOLR_USER="${CSEARCH_SOLR_USER:-}"
SOLR_PASSWORD="${CSEARCH_SOLR_PASSWORD:-}"
# Expanded as ${CURL_AUTH[@]+"${CURL_AUTH[@]}"} everywhere below: bash 3.2 on
# macOS treats "${arr[@]}" on an empty array as unbound under `set -u`, so the
# plain form works on the server and breaks on a developer's laptop.
CURL_AUTH=()
if [ -n "${SOLR_USER}" ]; then
  CURL_AUTH=(-u "${SOLR_USER}:${SOLR_PASSWORD}")
fi

SOLR_VERSION="10.0.0"
# Overridable: a laptop has it under ~/opt, VPS3 has it at /opt. Hardcoding
# ${HOME} made `zk upconfig` fail with "No such file or directory" on the
# server -- and the `|| true` below swallowed it, so the script uploaded
# NOTHING and printed OK. Third silent failure found in this one script today,
# in the script whose entire purpose is preventing silent schema failures.
SOLR_HOME="${CSEARCH_SOLR_HOME:-${HOME}/opt/solr-${SOLR_VERSION}}"
if [ ! -x "${SOLR_HOME}/bin/solr" ]; then
  echo "no solr at ${SOLR_HOME}/bin/solr — set CSEARCH_SOLR_HOME" >&2
  exit 1
fi
# Only fall back to the Homebrew path if it actually exists. Exporting a
# macOS path on Linux makes Solr abort with "JAVA_HOME points to a location
# where Java could not be found" -- and before the upconfig status was checked,
# that abort was swallowed and the script reported OK.
if [ -z "${JAVA_HOME:-}" ] && [ -d /opt/homebrew/opt/openjdk@21 ]; then
  export JAVA_HOME=/opt/homebrew/opt/openjdk@21
fi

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
# NOT `|| true`. That swallowed a missing-binary failure and let the script
# report success having uploaded nothing. WARN lines are filtered for
# readability; the EXIT STATUS is checked, via PIPESTATUS so the grep's own
# status cannot mask it.
set +e
"${SOLR_HOME}/bin/solr" zk upconfig -n "${CONFIG_NAME}" -d "${CONFIG_DIR}" -z "${ZK}" 2>&1 \
  | grep -v "WARN"
upconfig_status=${PIPESTATUS[0]}
set -e
if [ "${upconfig_status}" -ne 0 ]; then
  echo "upconfig FAILED (exit ${upconfig_status}) — nothing was uploaded" >&2
  exit 1
fi

# And prove it landed. An upload that exits 0 having written nothing is the
# failure mode this file exists to catch.
if ! "${SOLR_HOME}/bin/solr" zk ls "/configs/${CONFIG_NAME}" -z "${ZK}" 2>/dev/null \
     | grep -q "managed-schema"; then
  echo "configset '${CONFIG_NAME}' is not in ZooKeeper after upload" >&2
  exit 1
fi

echo "==> reloading collections using '${CONFIG_NAME}'"
status_json="$(curl -s ${CURL_AUTH[@]+"${CURL_AUTH[@]}"} \
  "${SOLR_URL}/admin/collections?action=CLUSTERSTATUS&wt=json")"

# Parse EXPLICITLY, and fail on anything that is not cluster status. Zero
# collections is a legitimate answer -- a freshly named configset is used by
# none, which is the whole point of pushing under a dated name -- but an
# unreadable response is not, and the two used to be indistinguishable.
collections=$(printf '%s' "${status_json}" | python3 -c "
import json, sys

raw = sys.stdin.read()
try:
    cluster = json.loads(raw)['cluster']['collections']
except Exception:
    sys.stderr.write(
        'could not read cluster status from Solr. If this deployment has auth '
        'enabled, set CSEARCH_SOLR_USER and CSEARCH_SOLR_PASSWORD. First 120 '
        'bytes of the response:\n  ' + raw[:120].replace(chr(10), ' ') + '\n')
    raise SystemExit(1)
print(' '.join(n for n, c in cluster.items()
                if c.get('configName') == '${CONFIG_NAME}'))
")

if [ -z "${collections}" ]; then
  echo "    none — no live collection uses '${CONFIG_NAME}' yet."
  echo "    That is expected for a NEW configset: build a collection with it,"
  echo "    verify, then swap the alias. Nothing live was touched."
fi
for c in ${collections}; do
  curl -sf ${CURL_AUTH[@]+"${CURL_AUTH[@]}"} \
    "${SOLR_URL}/admin/collections?action=RELOAD&name=${c}" >/dev/null
  echo "    reloaded ${c}"
done

if [ -n "${VERIFY_FIELD}" ]; then
  echo "==> verifying field '${VERIFY_FIELD}' is live"
  sleep 2
  for c in ${collections}; do
    code=$(curl -s -o /dev/null -w "%{http_code}" ${CURL_AUTH[@]+"${CURL_AUTH[@]}"} \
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
