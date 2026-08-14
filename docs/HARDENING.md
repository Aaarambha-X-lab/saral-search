# Hardening guide — deploying saral-search into your own infrastructure

For the team running this on their own servers. It states what the software does
for you, what it does **not**, and what you have to do yourself.

Where something is genuinely our gap rather than your task, it says so. A
hardening guide that presents every unfinished thing as the reader's homework is
how vendors lose the room.

---

## 0 · What the software gives you, and what it does not

| | Handled by saral-search | Yours |
|---|---|---|
| API authentication | ✅ per-tenant API keys, scoped, revocable | issuing and storing them |
| Merchandiser login | ✅ per-user Django/Wagtail accounts | SSO if you need it (see §6) |
| Tenant isolation | ✅ enforced and tested at two layers | — |
| Audit trail | ✅ append-only, atomic with each change | retention, and DB-level grants (§3) |
| Rate limiting | ✅ per credential | unauthenticated floods (§4) |
| Solr authentication | ⚠️ supported, **OFF by default** | turning it on (§2) |
| TLS | — | yours entirely |
| Backups, DR | — | yours entirely |
| OS and JVM patching | — | yours entirely |
| Network policy | — | yours entirely |

---

## 1 · Network: nothing but the proxy is public

Both services must bind to loopback:

```
Postgres   127.0.0.1:5432
Solr       127.0.0.1:8983     ← and :9983 for embedded ZooKeeper
API        127.0.0.1:8097
```

Only your reverse proxy listens publicly. Verify rather than assume — a bind
address is the kind of thing that changes during an unrelated incident:

```bash
ss -tlnp | grep -E '8983|9983|8097|5432'
```

Anything showing `0.0.0.0` or a public address is exposed **right now**.

🔴 **Embedded ZooKeeper (:9983) is as sensitive as Solr itself.** Whoever reaches
it can rewrite the configset or delete `security.json`, which undoes §2 silently.

---

## 2 · Turn Solr authentication ON

**Solr ships with no authentication at all.** Anything that reaches `:8983` can
read every tenant's catalogue and delete every collection. Loopback binding means
"anything on the box" — one misconfigured proxy rule, one other container, one
SSRF in an unrelated service on the same host.

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'   # generate

# 1. put CSEARCH_SOLR_USER / CSEARCH_SOLR_PASSWORD in the app's .env
# 2. restart the app          (it sends credentials Solr does not yet require)
# 3. CSEARCH_SOLR_PASSWORD='...' ./ops/bin/enable-solr-auth.sh
```

🔴 **The order is not advice.** Solr enforces the moment `security.json` lands in
ZooKeeper. Run step 3 first and **every search fails** until the app is
restarted. The script refuses to run without the password, which catches the
common mistake — but it cannot tell whether you restarted the app, so check
`/health` afterwards.

Rollback is one command, printed by the script.

---

## 3 · Make the audit log append-only *in the database*

The application never updates or deletes an audit row, and a test enforces that
against our source. **That is an application guarantee, not a database one** — it
does not constrain anyone with database access, including a compromised
application.

If your compliance regime needs the stronger property:

```sql
REVOKE UPDATE, DELETE ON audit_log FROM <application_role>;
GRANT  INSERT, SELECT ON audit_log TO   <application_role>;
```

Do the same for `api_keys` if you want key revocation to be irreversible.

⚠️ Test a revocation afterwards. `api_keys` uses UPDATE to set `revoked_at`, so
revoking a key REQUIRES the UPDATE grant on that table — take it away and you
lose the ability to withdraw access, which is worse than what you were guarding
against.

---

## 4 · Rate limiting: what we do not cover

The application rate-limits **per credential**. Two things it does not do:

🔴 **Unauthenticated floods.** Authentication runs first, so a request with a bad
credential is refused before reaching the limiter. Cheap to serve, but unbounded.
Bound it at the proxy:

```apache
# Apache: mod_ratelimit / mod_evasive, or your WAF
<Location "/">
    # e.g. mod_evasive: DOSPageCount / DOSSiteCount / DOSBlockingPeriod
</Location>
```

🔴 **Multiple workers multiply the limit.** Our limiter keeps counters in
process memory, so `--workers 4` permits four times the configured rate and a
restart forgives everyone. Either run one worker, or set the limit to
`intended ÷ workers` and accept the imprecision, or put the limit at the proxy.

This is our gap, not yours. A shared counter is the fix and it is not built.

---

## 5 · Secrets: what exists, and how to rotate each

| Secret | Where | Rotation |
|---|---|---|
| **API keys** | `api_keys` table (hashed) | `ops/bin/apikey.py issue` → update the caller → `revoke` the old. Zero downtime: both work in between. |
| **`WORKBENCH_SECRET_KEY`** | app `.env` | Change and restart. ⚠️ **Logs every merchandiser out** — sessions are signed with it. |
| **Solr password** | app `.env` + ZooKeeper | Update `.env`, restart the app, re-run `enable-solr-auth.sh`. |
| **Postgres password** | app `.env` | Standard `ALTER ROLE`, then `.env`, then restart. |
| **Proxy basic-auth** | `htpasswd` file | `htpasswd -b`. Shared secret — everyone must be told. |

🔴 **`WORKBENCH_SECRET_KEY` has a PUBLIC DEFAULT in our source.** If it is unset,
Django signs session cookies with a value anyone reading the repository knows,
and those cookies are forgeable. The app logs an error when it is unset outside
dev — **check for that line rather than trusting it was set**:

```bash
journalctl -u saral-search-api | grep -i 'WORKBENCH_SECRET_KEY'
```

Rotate every one of these **on handover** — a credential that was ever known to a
departing supplier is not a credential.

---

## 6 · Merchandiser access

Logins are per-user Django accounts. A login with no `WorkbenchProfile` is
refused (403) rather than defaulted to a tenant, so provisioning is deliberate.

⚠️ **No SSO yet.** OIDC against your IdP is designed but not built, so offboarding
a merchandiser means disabling their account here as well as in your directory.
If that is a blocker, say so — it is item 1b and the seam for it already exists.

⚠️ **No approval workflow.** Anyone with a workbench login can publish to
production. The audit trail records who did what; it does not prevent anything.

---

## 7 · Verify, do not assume

Run these after any deployment. Each one has failed somewhere real.

```bash
# Schema present -- a missing table produces SILENCE, not an error, because the
# pipeline records stage exceptions in diag and keeps going.
curl -s localhost:8097/health          # missing_tables must be []

# Auth actually enforced.
curl -s -o /dev/null -w '%{http_code}\n' -XPOST localhost:8097/search \
  -H 'content-type: application/json' -d '{"q":"x"}'        # expect 401

# The old placeholder header is dead.
curl -s -o /dev/null -w '%{http_code}\n' -XPOST localhost:8097/search \
  -H 'content-type: application/json' -H 'X-Tenant-Id: acme' -d '{"q":"x"}'   # expect 401

# Solr refuses anonymous access (after §2).
curl -s -o /dev/null -w '%{http_code}\n' \
  'localhost:8983/solr/admin/collections?action=LIST'        # expect 401

# The workbench mounted. A FAILED mount does NOT stop search -- by design -- so
# a 200 on /health tells you nothing about it.
journalctl -u saral-search-api | grep -i 'workbench NOT mounted'   # expect nothing
```

---

## 8 · Things we do not do, stated plainly

- **No SSO/OIDC** for merchandisers (§6).
- **No approval workflow** — the audit trail records, it does not gate.
- **No shared-counter rate limiting** (§4).
- **Solr and the JVM are not covered by our CVE scanning.** Our SBOM and
  `pip-audit` cover Python dependencies only. Solr is the largest attack surface
  in this deployment and **you must track its advisories yourself** — this is a
  gap on our side, not a division of labour we are proud of.
- **No encryption at rest.** Use your platform's volume encryption.
- **No WCAG audit** of the workbench UI. If accessibility is a procurement
  requirement, treat it as unverified.
