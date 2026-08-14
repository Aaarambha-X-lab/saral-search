# Security & compliance — what productising this actually requires

Status: **gap analysis, 2026-08-13 (`1375cc5`).** Every claim below was checked against the code, not
recalled. Nothing here is a certification; it is the engineering work that has to exist before an
auditor or a customer's security team is worth calling.

## D0 — Delivery model: SELF-HOSTED, into the customer's VPC (Ajay, 2026-08-13)

We sell software; the customer runs it on their own infrastructure. This is the natural shape for
Endeca migration buyers, who already run their commerce stack themselves.

**It changes who carries what:**

| | Us | Customer |
|---|---|---|
| Hosting, backups, DR, uptime | — | ✅ |
| Access control, network, TLS | — | ✅ |
| SOC 2 / ISO scope for the running system | — | ✅ |
| Secure SDLC, SBOM, CVE response | ✅ | — |
| Signed releases, supported-version policy | ✅ | — |
| Hardening + deployment guide | ✅ | — |
| **Building the controls they need to comply** | ✅ | — |

**We do not become a GDPR/DPDP processor**, because we never hold their data — provided we take no
telemetry and have no production access. That is a real commercial advantage and it is worth
protecting deliberately: the moment we add phone-home analytics or a support tunnel, it goes away.

🔴 **SOC 2 Type II is therefore NOT the first thing to buy.** What a customer's security team will
actually send is a **SIG or CAIQ questionnaire** plus a pen-test report. Optimise for answering
those.

## D1 — Event capture is coming, so personal data is coming (Ajay, 2026-08-13)

Today the document model has **no PII whatsoever** — no `email`, `user_id`, `ip_address`, `phone`.
It is a product catalogue. Verified by grep, not assumed.

Behavioural personalisation changes that: clicks and impressions are personal data the moment they
are tied to a person or a device, and ranking off them is **profiling** (GDPR Art. 22, and India's
DPDP Act 2023).

✅ **Built 2026-08-14 with all six controls in from the start** — see `docs/PRIVACY.md`.
🔴 **These had to be in the design from day one.** Retro-fitting them costs several times
more, because by then the data is already in two stores with no way to find one person's rows.

| Requirement | What it means in this codebase |
|---|---|
| **No raw PII in Solr** | Solr is a *disposable projection* rebuilt from Postgres, and it has no auth. A pseudonymous `subject_id` may be indexed; an email must never be. |
| **Deletion by subject** | Postgres AND Solr. A DSAR delete that leaves the Solr projection intact has not deleted anything, and the next reindex would not restore it either — it must be a real operation, not a rebuild. |
| **Export by subject** | Machine-readable, per subject. |
| **Retention + auto-purge** | Configurable by the customer, enforced by a job, not by a policy document. |
| **Consent as an INPUT** | The caller states whether tracking is permitted. The system must work fully with it absent — no consent means no event row, not a degraded search. |
| **Pseudonymisation at the boundary** | Map to `subject_id` at ingest. Nothing downstream should ever see the real identifier. |

The architecture document's data-flow diagrams are the first artefact of a DPIA; keep them accurate
for that reason as much as for engineering.

---

## 1 · Blockers — these prevent a sale, not merely an audit

Ranked, with status as of 2026-08-13. The original finding is kept under each one: what was wrong
matters as much as what is fixed, and a document that erases its own history stops being evidence.

### 1.1 ✅ FIXED — authentication (`7e25e30`, deployed)

*Was:* `X-Tenant-Id` was a plain header. Anyone past Apache could read and write **any tenant's**
catalogue, rules, synonyms and pages, and that filter had already failed once (trap #8).

*Now:* `Authorization: Bearer sk_live_...`. The tenant comes from the credential and there is no
input that can change it; `X-Tenant-Id` is deleted, not deprecated. Scopes `search`/`admin`, with
`admin` deliberately NOT implying `search`. Verified on production: old header → 401.

### 1.2 🟠 PARTLY FIXED — shared credentials

*Was:* Apache Basic auth is one shared password, so no per-user identity and no offboarding.

*Now:* API callers hold individually revocable, per-tenant keys, and the workbench has per-user
Django logins. **Apache Basic auth is still a shared password in front of both** — that is item 1b
(OIDC) plus a decision about whether the outer layer stays at all.

Apache Basic auth is one shared password (`/etc/apache2/.saral-search-htpasswd`). No per-user
identity means no "who changed this", and offboarding one person means rotating everyone.

### 1.3 ✅ FIXED — audit trail (`5547897`, deployed)

*Was:* `PostgresPageStore.put` simply overwrote; no record of who changed what, or when.

*Now:* append-only `audit_log` covering pages, rules, synonyms and API key issue/revoke, with the
row written **inside the changing store's transaction** so a change and its record commit together.
The actor is required with no default. The trail never records `key_hash`.

### 1.4 🟠 SUPPORTED, but OFF by default — Solr authentication

*Was:* Solr had no authentication and the adapter could not send any.

*Now:* `SolrAdapter` carries HTTP basic auth from `CSEARCH_SOLR_USER`/`CSEARCH_SOLR_PASSWORD`, and
`ops/bin/enable-solr-auth.sh` installs `security.json` with `blockUnknown: true`.

⚠️ **It is OFF unless someone turns it on**, and that is a deliberate trade: requiring credentials
would mean every contributor configures a password to run the tests. So this is now a
*hardening-guide step* rather than a missing capability — which is a genuinely weaker guarantee than
"secure by default", and `docs/HARDENING.md` §2 says so.

### 1.5 🟠 STILL OPEN — no rate limiting (item #5)

No CORS policy, no rate limiter, no request logging. The entire catalogue can be enumerated through
`/search` — now requiring a valid key, which bounds *who* can do it but not *how fast* — and there is
still nothing to notice it happening.

### 1.6 🟠 PARTLY FIXED — secrets hygiene

- `WORKBENCH_SECRET_KEY` has a **public default in the repo**. It now logs an error when unset
  outside dev, but a self-hosted customer who ignores that log is signing session cookies with a key
  printed in our source.
- On VPS3, `tools/load_esci.py` carries a database password as a tracked-modified file.
- A rotation procedure now exists for every secret — `docs/HARDENING.md` §5, including which ones
  cause an outage or log everyone out when rotated.
- ⚠️ Still true: the `WORKBENCH_SECRET_KEY` default is public in our source, and on VPS3
  `tools/load_esci.py` carries a database password as a tracked-modified file.

### 1.7 ✅ FIXED — dependency and CVE process (see §5)

*Was:* no SBOM, no scanning, no patch commitment, after the workbench added ~10 transitive
dependencies including Pillow.

*Now:* CycloneDX SBOM (66 runtime components), `pip-audit` on every push **and weekly**, and a stated
patch SLA. Currently zero known vulnerabilities. ⚠️ Solr and the JVM are **not** covered — see §5.

---

## 2 · Which standards apply, and which do not

| Standard | Applies? | Why |
|---|---|---|
| **OWASP ASVS L2** | ✅ **Start here** | The engineering baseline every other framework asks you to demonstrate. Cheapest, most useful first move. |
| **SIG / CAIQ questionnaire** | ✅ | Not a certification — the thing customers actually send. Answerable once §1 is closed. |
| **Pen-test report** | ✅ | Expected for self-hosted enterprise software. Do it after §1, not before; you already know what it would find. |
| **SBOM (CycloneDX/SPDX)** | ✅ | Table stakes for shipping software into someone's VPC. |
| **ISO/IEC 27001** | 🟡 later | Aimed at *our* ISMS. Matters when we host or handle customer data. Self-hosted delays it. |
| **SOC 2 Type II** | 🟡 later | Same. If we never hold their data, its scope is small — do not start a 6–12 month programme before there is a customer asking. |
| **India DPDP Act 2023** | 🟡 on event capture | Customer is the Data Fiduciary. We must *ship the controls* they need. |
| **GDPR** | 🟡 on event capture | Same, plus Art. 22 profiling and a DPIA once ranking is behavioural. |
| **WCAG 2.2 AA** | 🟡 | Appears in enterprise and public-sector RFPs. ⚠️ The workbench UI has **never been checked** — no contrast audit, no keyboard-only pass, and the drag-and-drop editor is exactly the pattern that fails. |
| **PCI DSS** | ❌ **No** | No cardholder data is touched anywhere. Do not spend a rupee here. |
| **HIPAA** | ❌ No | No health data. |

---

## 3 · Order of work

Sequenced so each step is worth doing even if the next never happens.

| # | Work | Why here |
|---|---|---|
| 1 | ✅ **Real authentication on the API** — DONE — verified token claim, tenant from the claim, `X-Tenant-Id` deleted | Everything else is decoration until this exists. Nothing can be sold before it. |
| 2 | ✅ **Audit trail** — DONE, on pages, rules, synonyms, API keys — who, when, what, immutable | Cheap now, extremely expensive to backfill. Asked for in every questionnaire. |
| 3 | ✅ **Tenant isolation as a tested boundary** — DONE — a test that a token for tenant A cannot reach tenant B on *every* endpoint | It has failed once. A property, not an example. |
| 4 | ✅ **SBOM + CVE scanning in CI**, supported-version policy — DONE, see §5 | Self-hosted buyers ask this second. |
| 5 | ✅ **Rate limiting + request logging** — DONE, see §6 | Also the foundation for Query Health, so it pays twice. |
| 6 | ✅ **Solr auth**, secret rotation, hardening guide — DONE, see `docs/HARDENING.md` | Defence in depth; the customer will deploy it differently than we do. |
| 7 | ✅ **Event capture with the privacy controls built in** — DONE, see `docs/PRIVACY.md` | Started only after 1–3, so the personal data landed in a system that already had identity, audit and a tested tenant boundary. |
| 8 | Pen-test → SIG/CAIQ answers → ISO/SOC 2 if a customer requires it | Only worth money once the above is true. |

---

## 4 · Honest limits of this document

I can build items 1–7 and produce the SBOM, the hardening guide and the questionnaire answers.

I cannot certify anything. SOC 2 and ISO 27001 need an accredited auditor; DPDP and GDPR positions
need a lawyer, particularly the controller/processor question in §D0 — that one is a *contractual*
determination and should not rest on an engineer's reading, including mine.


---

## 5 · Supply chain: SBOM, scanning and the patch commitment

Added 2026-08-13. `./ops/bin/sbom.sh` locally; `.github/workflows/security.yml` in CI.

### What is produced

| | |
|---|---|
| **SBOM** | CycloneDX 1.6 JSON, **66 runtime components**, published as a build artefact and retained 90 days |
| **Scanner** | `pip-audit` against the OSV database |
| **Current state** | **No known vulnerabilities** (checked 2026-08-13) |

**Runtime dependencies only.** `pytest` and `ruff` do not run on a customer's
infrastructure, so auditing them produces findings nobody can act on — and that is
how everyone learns to ignore the report, which is how a real finding gets missed.
A dev-dependency CVE is still a supply-chain risk to *us*, but it threatens our
build rather than their deployment, and it does not belong in the artefact handed
to a customer.

### The schedule is the point, not the push trigger

A scan that runs only on commit tells us about the code we just wrote.
Vulnerabilities are disclosed **after** a release: the version a customer is
running today was clean the day it shipped and may not be clean now. We sell
self-hosted software, so nobody upgrades it for them.

- **Commit-time scanning** stops us shipping a known-vulnerable dependency.
- **Scheduled scanning** (Mondays 06:00 UTC) is how we find out we already did.

Weekly rather than daily, deliberately: a report nobody reads is worse than no
report, and daily noise is how that happens.

### Supported versions and patch SLA

This is the commitment a self-hosted buyer is actually asking for. **It is a
proposal until someone can staff it** — an SLA we miss is worse than one we never
offered.

| Severity (CVSS v3.1) | Target |
|---|---|
| Critical (9.0–10.0), exploitable in our configuration | patch release within **72 hours** of a fix being available upstream |
| High (7.0–8.9) | within **7 days** |
| Medium (4.0–6.9) | next scheduled release |
| Low, or not reachable in our configuration | documented, not patched out of band |

"Exploitable in our configuration" is doing real work in that table. Most
dependency CVEs are not reachable from how we use the library, and shipping an
emergency release for an unreachable one spends the customer's change-management
budget on nothing. **The reachability assessment must be written down per CVE**,
because "we decided it did not apply" is not an answer six months later.

- **Supported versions:** the current minor and the one before it.
- **Notification:** customers on a supported version are told about Critical and
  High findings whether or not a patch is ready, because they may need a
  mitigation before a fix exists.

### What this does NOT cover

- **Solr and the JVM.** They are the largest attack surface in the deployment and
  are not Python packages, so `pip-audit` never sees them. A Solr CVE needs a
  separate watch. This is currently a **gap**, not a decision.
- **The base image / OS packages.** The customer's, in a self-hosted deployment —
  but the hardening guide must say so explicitly rather than leave it implied.
- **Our own code.** An SBOM says nothing about the vulnerabilities we wrote. That
  is what the pen-test is for.


---

## 6 · Rate limiting and telemetry — including what they do NOT cover

Added 2026-08-13.

### Rate limiting

A **token bucket per credential**, checked on every scoped endpoint, returning
**429 with `Retry-After`**. Default 600/minute (`CSEARCH_RATE_LIMIT_PER_MINUTE`);
`0` means unlimited, stated explicitly because reading `0` as "block everything"
would turn a typo into a total outage.

Keyed by `key_id`, **not by IP**. A storefront sits behind its own servers, so an
IP limit would either throttle a whole customer as a single caller or be set so
high it limits nothing.

A bucket rather than a fixed window: a fixed window lets a caller spend its whole
allowance in the last second of one window and again in the first second of the
next — twice the intended rate at the worst moment.

🔴 **Gap 1: the limiter is IN-PROCESS.** Counters live in one process's memory,
so **N uvicorn workers permit N times the configured rate**, and a restart
forgives everyone. VPS3 runs `--workers 1`, which is the only reason this is
honest today; nothing will warn you if that changes. The fix when it matters is a
shared counter (Redis), not a larger number here.

🔴 **Gap 2: unauthenticated floods are NOT rate limited.** Authentication runs
first, so a request with a bad credential is refused before it reaches the
limiter — cheap to serve, but unbounded. Bounding it belongs at the proxy
(`mod_ratelimit`/`mod_evasive` or the customer's WAF), which makes it a
**hardening-guide item (#6)**, not an application one. It is a gap either way
until that guide exists.

### Query telemetry

`query_log` records the query, match mode, whether the strict pass fell back,
result count, the page that served it, latency and the **credential**. It is the
foundation for Query Health (screens spec S7) — zero-result queries measured
against real traffic were 133 of 191 before the match-mode default was fixed.

**Best effort, and deliberately the opposite of the audit trail:**

| | Guarantee | Why |
|---|---|---|
| `audit_log` | **Atomic** with the change it records | It is *evidence*. A write that cannot be recorded must not happen. |
| `query_log` | **Never fails the request** | It is *telemetry*. A shopper's search must not fail because a log table is full. |

Conflating them yields one of two wrong systems: an audit that silently loses
records, or a search that goes down when a log table does.

### Privacy stance

Recorded: query text, counts, latency, `key_id`.
**Not recorded, and structurally impossible without a reviewed schema change:**
user id, session id, IP address, cookie. A test asserts those columns do not
exist, so nobody can quietly start linking queries to people.

🔴 **Measured on production the moment this shipped, and it changes S7's design:**
`"zzz-no-such-thing-anywhere"` returned **207 results with `fell_back=yes`**. The strict pass found
nothing, the pipeline loosened, and a nonsense query came back full of irrelevant products.

So **zero-result queries will be RARE precisely because the fallback hides them.** Query Health was
specced around a zero-result count (133 of 191, measured before the match-mode fix); on the current
default the more honest signal is `fell_back = yes` — queries that only "worked" because the system
stopped being strict. Both columns exist; S7 should lead with the fallback rate, not the zero count.

⚠️ **Free-text queries can still contain personal data.** People search their own
name, an order number, occasionally an email. That is why retention is bounded
and `ops/bin/purge-query-log.py` is a real operation run from cron — an
unenforced retention policy is the finding an auditor writes up, and the thing a
DSAR cannot be answered against.
