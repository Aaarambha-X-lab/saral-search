# Behavioural capture — the decision Tier 2 is blocked on

**Status: OPEN.** Raised 2026-08-16. Needs Ajay.

Three of Tier 2's four features are functions of one input we do not collect.
This document exists because a decision nobody wrote down is a decision that gets
re-litigated, and because the fallback if the answer is *no* is materially
different work.

---

## What is blocked

| Feature | Without behavioural events |
|---|---|
| **Learning to rank** | 🔴 **Not possible.** A model trained on synthetic clicks is a model of nothing — the same reason LTR was deferred in the first place |
| **Personalization** | 🟡 Segments only, which already exists. No affinity, no session signal |
| **Recommendations** | 🟡 Catalogue structure only — same category, shared attributes, variant siblings, bundle components. Weaker than co-purchase, and it must be **labelled as such** in the workbench rather than presented as behavioural |
| **Revenue analytics** | 🔴 No conversion, no attribution. Query Health can show traffic and failure; it cannot show what sold |

Not blocked, and already underway: the **Endeca importer** (Tier 2 Phase 4).

---

## What already exists

The capture layer is **built, tested, and off**. It is not a thing to write; it
is a switch, and the switch has legal consequences.

- Off unless `CSEARCH_EVENT_PEPPER` is set
- **Consent is an input with no default** — `unknown` is treated as denied,
  because consent is opt-in under GDPR and India's DPDP Act and silence is not
  permission
- `subject_id = HMAC(pepper, tenant‖raw)`, so the raw identifier is never stored
- DSAR export and erase are real operations, taking the identifier in the
  **body** (a URL path would log it)
- Events never reach Solr, enforced by a test — a rebuild would otherwise
  silently undo an erasure
- Retention enforced by `ops/bin/purge-query-log.py` from cron, not by a policy
  document

---

## The questions

**1 · Do we run a DPIA and turn capture on for a design-partner tenant?**

`docs/PRIVACY.md` states that Anvi processes **no personal data by default**, and
that the customer holding all data is what makes us **not a processor** under
GDPR or DPDP. Turning capture on does not change who the controller is — the data
still never leaves the customer's infrastructure — but it does mean the
deployment now processes personal data, and the customer needs to have decided
that deliberately.

⚠️ **Pseudonymisation is not anonymisation.** A pseudonymised record remains
personal data. It reduces risk and contains breaches; it does not remove
obligations.

**2 · Which tenant, and with what consent surface?**

Consent is stated per event by the storefront. Someone has to build that surface
and decide what a shopper is told. A design partner is better than a general
rollout: one tenant, one conversation, one DPIA.

**3 · What retention period?**

It sets the training window, so it sets what LTR can ever learn. Too short and
there is no model; too long and the retention argument gets harder.

**4 · What is the pepper rotation policy?**

🔴 **Decide this before the first event, not after.** Rotating the pepper
**orphans every existing row and breaks erasure for them** — a subject whose
identifier hashed under the old pepper can no longer be found, so a DSAR erasure
silently misses their data.

---

## Volume thresholds, so the answer is not "yes" and then disappointment

Turning capture on is the start of a wait, not the start of a feature.

| Feature | Needs | Below it |
|---|---|---|
| Recommendations | **10,000 sessions** with 2+ product views | Co-occurrence is noise; the catalogue-structure fallback is genuinely better |
| Learning to rank | **100,000 judged impressions** across 5,000+ distinct queries | The model memorises head queries and degrades the tail, which is where search earns its keep |

**Do not build the aggregation layer before there is traffic.** A recommender
measured on 200 sessions will beat most-popular by chance and then lose in
production.

---

## If the answer is no

That is a legitimate answer and the product survives it. Tier 2 reduces to:

1. **Endeca importer** — unaffected, already underway, and the item with the
   clearest commercial case.
2. **Catalogue-structure recommendations**, labelled honestly.
3. **Personalization stays segment-based**, which already works.
4. **LTR is dropped from the roadmap**, and the product document says why rather
   than listing it as "coming".

That last point matters: an unbuildable item left on a roadmap is a promise, and
the whole positioning rests on saying what is not built.

---

## Decision

*To be completed by Ajay.*

| | |
|---|---|
| Answer | |
| Tenant | |
| Consent surface | |
| Retention | |
| Pepper rotation | |
| Date | |
