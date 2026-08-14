#!/usr/bin/env bash
set -euo pipefail

# Turn on Solr authentication.
#
#   CSEARCH_SOLR_PASSWORD='...' ./ops/bin/enable-solr-auth.sh
#
# WHY: Solr ships with NO authentication. Anything that reaches :8983 can read
# every tenant's catalogue and delete every collection. It binds to 127.0.0.1 and
# Apache is the only public door, so today the exposure is "anything on the box"
# -- one misconfigured ProxyPass, one other container, one SSRF in an unrelated
# service, and the index is gone. Defence in depth is the whole point.
#
# 🔴 THIS IS A BREAKING CHANGE, AND THE ORDER BELOW MATTERS.
#
# Solr starts enforcing the moment security.json lands in ZooKeeper. If the API
# is not already carrying credentials, EVERY SEARCH FAILS in that window. So:
#
#   1. put the credentials in the app's .env  (it ignores them while auth is off)
#   2. restart the app                        (now sending auth Solr does not require)
#   3. run this script                        (Solr starts requiring it)
#
# Doing 3 before 1 is a self-inflicted outage. The script refuses to run if it
# cannot see the credentials, which catches the common ordering mistake but NOT
# the case where .env is right and the app was never restarted -- check that
# yourself.

SOLR_HOST="${CSEARCH_SOLR_HOST:-127.0.0.1}"
SOLR_PORT="${CSEARCH_SOLR_PORT:-8983}"
SOLR_USER="${CSEARCH_SOLR_USER:-csearch}"
ZK_HOST="${CSEARCH_ZK_HOST:-127.0.0.1:9983}"
SOLR_HOME="${SOLR_HOME:-/opt/solr-10.0.0}"

if [[ -z "${CSEARCH_SOLR_PASSWORD:-}" ]]; then
  echo "ERROR: CSEARCH_SOLR_PASSWORD is not set." >&2
  echo "Generate one, put it in the app's .env, restart the app, THEN run this." >&2
  echo "  python3 -c 'import secrets; print(secrets.token_urlsafe(32))'" >&2
  exit 1
fi

# Solr's BasicAuthPlugin wants sha256(password + salt), base64, with the salt
# appended. Not a format anyone remembers -- it is generated rather than typed.
read -r HASH SALT <<<"$(python3 - "$CSEARCH_SOLR_PASSWORD" <<'PY'
import base64, hashlib, secrets, sys

password = sys.argv[1].encode()
salt = secrets.token_bytes(32)
# Solr hashes TWICE: sha256(sha256(salt + password)).
digest = hashlib.sha256(hashlib.sha256(salt + password).digest()).digest()
print(base64.b64encode(digest).decode(), base64.b64encode(salt).decode())
PY
)"

cat > /tmp/security.json <<JSON
{
  "authentication": {
    "blockUnknown": true,
    "class": "solr.BasicAuthPlugin",
    "credentials": {"${SOLR_USER}": "${HASH} ${SALT}"},
    "realm": "saral-search",
    "forwardCredentials": false
  },
  "authorization": {
    "class": "solr.RuleBasedAuthorizationPlugin",
    "permissions": [
      {"name": "security-edit", "role": "admin"},
      {"name": "security-read", "role": "admin"},
      {"name": "collection-admin-edit", "role": "admin"},
      {"name": "core-admin-edit", "role": "admin"},
      {"name": "all", "role": "admin"}
    ],
    "user-role": {"${SOLR_USER}": "admin"}
  }
}
JSON

echo "uploading security.json to ZooKeeper (${ZK_HOST})..."
"${SOLR_HOME}/bin/solr" zk cp /tmp/security.json zk:/security.json -z "${ZK_HOST}"
rm -f /tmp/security.json

echo "waiting for Solr to pick it up..."
sleep 5

echo
echo "=== verifying ==="
# Unauthenticated must now be refused. `|| true` because curl exits non-zero on
# some auth failures and the STATUS is what we are asserting on.
code=$(curl -s -o /dev/null -w "%{http_code}" \
  "http://${SOLR_HOST}:${SOLR_PORT}/solr/admin/collections?action=LIST" || true)
echo "  without credentials -> ${code} (expect 401)"

code_auth=$(curl -s -o /dev/null -w "%{http_code}" -u "${SOLR_USER}:${CSEARCH_SOLR_PASSWORD}" \
  "http://${SOLR_HOST}:${SOLR_PORT}/solr/admin/collections?action=LIST" || true)
echo "  with credentials    -> ${code_auth} (expect 200)"

if [[ "$code" != "401" ]]; then
  echo
  echo "🔴 Solr is STILL answering without credentials. Auth is not enforced." >&2
  echo "   Check that security.json actually landed:" >&2
  echo "     ${SOLR_HOME}/bin/solr zk ls /security.json -z ${ZK_HOST}" >&2
  exit 1
fi
if [[ "$code_auth" != "200" ]]; then
  echo
  echo "🔴 Credentials were REJECTED. Solr is now locked and the app cannot reach it." >&2
  echo "   Remove security.json to recover:" >&2
  echo "     ${SOLR_HOME}/bin/solr zk rm /security.json -z ${ZK_HOST}" >&2
  exit 1
fi

cat <<'EOF'

✅ Solr authentication is on.

Confirm the application still works -- a green Solr means nothing if the API is
not carrying the same credentials:

  curl -s localhost:8097/health

`solr: false` there means the app was not restarted with CSEARCH_SOLR_USER and
CSEARCH_SOLR_PASSWORD set. Fix the .env and restart; Solr does not need touching
again.

To ROLL BACK:
  SOLR_HOME/bin/solr zk rm /security.json -z ZK_HOST
EOF
