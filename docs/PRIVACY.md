# Behavioural capture — what is collected, and the controls over it

For the Data Protection Officer, the auditor, and whoever answers a subject
request. Written 2026-08-14, when event capture was built.

🔴 **This is the feature that turns saral-search from "processes no personal
data" into "processes personal data on the customer's behalf".** Read §1 before
enabling it.

---

## 0 · It is OFF unless you turn it on

No pepper configured → **nothing is captured**. Deployment-level opt-in, on top of
the per-shopper consent gate, so a customer who has not yet thought about consent
does not begin collecting behaviour because they upgraded.

```
CSEARCH_EVENT_PEPPER=<32+ random bytes>    # absent = capture disabled
CSEARCH_EVENT_RETENTION_DAYS=180
```

---

## 1 · Roles: you are the controller, we are not the processor

Self-hosted. The data never reaches us — we have no access to your deployment and
take no telemetry from it. **You are the Data Fiduciary (DPDP) / Controller
(GDPR).** We supply the controls; you operate them and hold the lawful basis.

🔴 **Pseudonymisation is NOT anonymisation.** Under GDPR Recital 26 and DPDP, a
pseudonymised record is **still personal data**: the mapping exists, so the person
remains identifiable to whoever holds the pepper. What it buys is risk reduction
and breach containment — **not** exemption from DSARs, DPIAs or retention duties.

Anyone who reads "we hash the user id" and concludes the rules no longer apply
has read it wrong. That is why `/privacy/export` and `/privacy/erase` exist.

---

## 2 · What is collected

| Field | Note |
|---|---|
| `subject_id` | HMAC-SHA256 of your identifier. **The raw value is never stored.** |
| `event_type` | `search` · `impression` · `click` · `add_to_cart` |
| `query` | free text — **can contain whatever the shopper typed**, including their own name |
| `doc_id`, `position` | which product, at which rank |
| `at`, `tenant_id`, `site_id` | |

**Not collected, and structurally impossible without a schema change someone has
to review:** name, email, IP address, cookie id, device fingerprint, location.

---

## 3 · Consent is an input, and silence is not permission

Your storefront states it on every event, because your storefront holds the
consent banner and the lawful basis. We are not in a position to infer it.

| `consent` | Effect |
|---|---|
| `granted` | recorded |
| `denied` | **nothing recorded** |
| `unknown` | **nothing recorded** — treated as denied |

Consent has **no default**. A default of *granted* would collect without
permission; a default of *denied* would silently discard real data and look like
a bug.

Refusal is a normal `{"recorded": false}` response, not an error — raising would
tempt a storefront to stop sending consent rather than handle an exception. The
honest boolean also lets you *verify* your consent plumbing works instead of
assuming it.

**Search is unaffected either way.** No consent never means a degraded result.

---

## 4 · Pseudonymisation, and the pepper

```
subject_id = HMAC-SHA256(key=PEPPER, msg=tenant_id ‖ raw_subject)
```

- **HMAC with a secret, not a bare hash.** `sha256(email)` is trivially reversed
  by hashing candidates until one matches — email addresses and sequential user
  ids are small spaces. The pepper makes that infeasible, so it **must live
  outside the database**: a dump alone cannot be walked back to people.
- **Scoped per tenant**, so the same person at two of our customers gets two
  unrelated ids. Without it, one breach would let someone correlate shoppers
  across every deployment.
- **Deterministic**, which is a requirement rather than a convenience: a DSAR
  names a person, and answering it means recomputing their `subject_id`. A random
  per-session id would make erasure impossible — a compliance failure dressed up
  as a privacy feature.

🔴 **Rotating the pepper ORPHANS existing data.** The same person hashes
differently afterwards, so their older rows can no longer be found by their
identifier and **erasure silently stops working for them**. Retention is the only
thing that eventually removes those rows. If you must rotate, either erase the
table first or accept that everything older is unreachable — and say so in your
records of processing.

---

## 5 · Answering a subject request

```bash
# Access (GDPR Art. 15 / DPDP)
curl -XPOST https://…/privacy/export -H 'authorization: Bearer <admin key>' \
     -H 'content-type: application/json' -d '{"subject":"<your id for them>"}'

# Erasure (GDPR Art. 17 / DPDP)
curl -XPOST https://…/privacy/erase  -H 'authorization: Bearer <admin key>' \
     -H 'content-type: application/json' -d '{"subject":"<your id for them>"}'
```

- The identifier goes in the **body, never the URL**. A path parameter would be
  written into your proxy access log, the application log and any trace — so
  answering a privacy request would itself scatter the identifier across systems
  with their own retention.
- Erasure is a real `DELETE`, not a soft flag. A soft-deleted row is still
  personal data under every regime that has an opinion.
- Both are tenant-scoped and `admin`-scoped, and tested to not cross tenants.

⚠️ **This covers behavioural events only.** Your storefront, order system and CRM
hold their own copies of the same person; a complete DSAR response is yours to
assemble.

---

## 6 · Retention

`CSEARCH_EVENT_RETENTION_DAYS` (default 180), enforced by a job you must schedule:

```cron
17 3 * * *  cd /opt/saral-search && set -a && . ./.env && set +a && \
            .venv/bin/python ops/bin/purge-events.py
17 3 * * *  … ops/bin/purge-query-log.py
```

🔴 **If you do not schedule it, nothing is deleted.** Retention that is not
enforced by something that RUNS is a sentence in a document, and it is the first
control an auditor tests.

`query_log` needs the same treatment: it holds no identifier, but free-text
queries can still contain personal data.

---

## 7 · Where the data does NOT go

**Never into Solr.** Solr is a disposable projection rebuilt from Postgres by a
blue/green reindex — so if events lived there, an erasure would be undone by the
next rebuild. "We deleted it" would be true for a few hours and then quietly
false. A test asserts the `index` module never imports the events module.

When a reranker eventually learns from behaviour it must consume the **aggregate**
(`click_through_rates`: per-document impressions, clicks, CTR), which carries no
`subject_id` at all — so a model cannot memorise an individual.

---

## 8 · What is still missing

- **No DPIA.** GDPR Art. 35 likely requires one before behavioural profiling. The
  architecture data-flow diagrams and this document are inputs to it, not a
  substitute.
- **No consent receipt.** We record *that* consent was asserted, not evidence of
  it. Your storefront must retain the proof.
- **No automated DSAR across your other systems** (§5).
- **No differential privacy or k-anonymity** on the aggregates. A document clicked
  by exactly one shopper is, in principle, re-identifiable by someone who knows
  that person's behaviour.
- **No opt-out propagation.** If a shopper withdraws consent you must stop sending
  events *and* call `/privacy/erase`; withdrawal does not retroactively delete.
