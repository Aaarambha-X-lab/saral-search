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

🔴 **These must be in the event-capture design from day one.** Retro-fitting them costs several times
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

Ranked. Each one is verified in the code today.

### 1.1 🔴 There is no authentication at all

`X-Tenant-Id` is a plain header (`api/app.py`). Anyone who gets past Apache can read and write **any
tenant's** catalogue, rules, synonyms and pages. Tenant isolation is a query filter, not a boundary
— and that filter has already failed once: two tenants sharing a `site_id` saw each other's products
until 2026-08-12 (trap #8), and the tenancy tests missed it because they covered *rules* and not
*products*.

The workbench's Django session (`WorkbenchProfile`) is the first non-spoofable identity in the repo.
**The API needs the same treatment: a verified token claim, not a header.**

### 1.2 🔴 Shared credentials, so no identity and no audit

Apache Basic auth is one shared password (`/etc/apache2/.saral-search-htpasswd`). No per-user
identity means no "who changed this", and offboarding one person means rotating everyone.

### 1.3 🔴 No audit trail

`PostgresPageStore.put` overwrites. There is no record of who changed a page, a rule or a synonym,
or when. This is non-negotiable for SOC 2 CC7 and ISO A.12.4, and it is the first thing a
merchandising customer asks after their first accidental deletion.

Wagtail brings the machinery; nothing is wired to it.

### 1.4 🔴 Solr has no authentication

Anything reaching `:8983` can delete every collection. It binds to `127.0.0.1` and Apache is the
sole door — one misconfigured `ProxyPass` or one container on the same host, and the index is gone.
Defence in depth is missing, and a self-hosted customer *will* run it differently than we do.

### 1.5 🟠 No rate limiting

Verified: no CORS policy, no rate limiter, no request logging. The entire catalogue can be
enumerated through `/search`, and there is nothing to notice it happening.

### 1.6 🟠 Secrets hygiene

- `WORKBENCH_SECRET_KEY` has a **public default in the repo**. It now logs an error when unset
  outside dev, but a self-hosted customer who ignores that log is signing session cookies with a key
  printed in our source.
- On VPS3, `tools/load_esci.py` carries a database password as a tracked-modified file.
- No secret rotation procedure exists.

### 1.7 🟠 No dependency or CVE process

The workbench added roughly ten transitive dependencies including Pillow, which has a long CVE
history. For self-hosted software this is the single most-asked question after auth: **what is your
SBOM, and how fast do you ship a patch?**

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
| 1 | **Real authentication on the API** — verified token claim, tenant from the claim, `X-Tenant-Id` deleted | Everything else is decoration until this exists. Nothing can be sold before it. |
| 2 | **Audit trail** on pages, rules, synonyms — who, when, what, immutable | Cheap now, extremely expensive to backfill. Asked for in every questionnaire. |
| 3 | **Tenant isolation as a tested boundary** — a test that a token for tenant A cannot reach tenant B on *every* endpoint | It has failed once. A property, not an example. |
| 4 | **SBOM + CVE scanning in CI**, supported-version policy | Self-hosted buyers ask this second. |
| 5 | **Rate limiting + request logging** | Also the foundation for Query Health, so it pays twice. |
| 6 | **Solr auth**, secret rotation, hardening guide | Defence in depth; the customer will deploy it differently than we do. |
| 7 | **Event capture, designed with §D1 built in** | Do not start before 1–3, or the personal data lands in a system with no identity and no audit. |
| 8 | Pen-test → SIG/CAIQ answers → ISO/SOC 2 if a customer requires it | Only worth money once the above is true. |

---

## 4 · Honest limits of this document

I can build items 1–7 and produce the SBOM, the hardening guide and the questionnaire answers.

I cannot certify anything. SOC 2 and ISO 27001 need an accredited auditor; DPDP and GDPR positions
need a lawyer, particularly the controller/processor question in §D0 — that one is a *contractual*
determination and should not rest on an engineer's reading, including mine.
