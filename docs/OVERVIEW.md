# Anvi

**Commerce search built as an Endeca migration instrument.** Parity features exist
so an Endeca deployment can be moved across and *measured* rather than argued
about; the differentiator is semantic retrieval.

Status 2026-08-16 · `master` @ `61007fc` · **1,081 tests** · live on VPS3.

> ⚠️ **What is live and what is merged are not the same thing.** The
> 2026-08-16 work is on `master` and has NOT been deployed. It changes
> `docValues` on existing fields, which cannot be applied to a live
> collection -- see `ops/DEPLOY.md` before pulling.

> Everything in this document is drawn from the code and from measurements taken
> on the running system. Where something does not work, or was not measured, it
> says so. This codebase's recurring failure is the thing that *looks* configured
> and does nothing, so a document that flatters it would be worse than none.

---

## 1 · What it is, and who it is for

An Endeca customer has a working search they cannot leave, because nobody can
prove a replacement behaves the same. So this is built to be *comparable*: the
same concepts (pages, triggers, guided navigation, merchandising rules), and a
harness that measures whether ranking got better or worse.

**Delivery is self-hosted** — the customer runs it in their own VPC. We never
hold their data, which keeps us outside the GDPR/DPDP processor relationship and
makes SOC 2 a later problem rather than a first one.

---

## 2 · The one rule everything else follows

> **Postgres is the source of truth. Solr is a disposable projection.**

Any Solr collection can be rebuilt from Postgres. That is why:

- reindex is **blue/green with verify-before-swap** — a bad build never serves;
- **behavioural events never go into Solr** — a rebuild would undo a GDPR
  erasure, so "we deleted it" would be true for hours and then quietly false.

---

## 3 · Architecture

17 modules. `tests/test_layering.py` enforces the arrows between them, which is
what makes "the rule engine knows nothing about storage" a *checked statement*
rather than a hope.

```
model/       pure data. Imports nothing.
fragments/   owns Postgres. SOURCE OF TRUTH.
index/       owns Solr. The ONLY module that knows Solr syntax exists.
enrich/      e5-small embeddings (hash-gated) + cross-encoder reranker.
feed/        ingestion. Monotonic guard, precedence, orphan replay.
rules/       merchandiser rules + synonyms. Engine-agnostic.
experience/  pages, triggers, cartridges — the Endeca model.
nav/         guided navigation. Pure computation over facet counts.
query/       the 10-stage pipeline.
auth/        API keys, scopes, Principal.
audit/       append-only trail, atomic with each change.
observe/     rate limiting + query telemetry.
events/      behavioural capture + subject rights.
api/         the composition root. FastAPI.
workbench/   Django + Wagtail, MOUNTED INSIDE the API process.
```

Full diagrams: [ARCHITECTURE.md](ARCHITECTURE.md).

### Ingestion

```
PIM / ERP / WMS  →  POST /feed/{domain}  →  monotonic guard  →  precedence  →  Postgres
                                                                                  ↓
                                                      e5-small, hash-gated  →  Solr
```

One domain per request, so a batch can be authorised and attributed per source.
The response **always** carries `dropped_stale`: a source replaying an old export
would otherwise read "accepted" and believe it had updated everything.

### Query — 11 stages, and the order *is* the design

```
parse → synonyms → page → rules → retrieve → rerank → navigate
      → attributes → spell → constraints → present
```

- **synonyms before rules**, so rules read the expanded query.
- **page before rules** — the page is the baseline, rules layer on top.
- **retrieve runs two branches** (lexical edismax + vector kNN) and **fuses in the
  application layer**. Not in Solr: Solr answers `rq={!rerank}` *plus* `sort` by
  keeping the rerank and **silently discarding the sort**.
- **rerank after retrieve**, so it reorders *what was found* rather than changing
  *what was found* — `total`, facet counts and guided navigation all describe the
  match set and survive untouched.
- **spell and constraints both fire only on ZERO results**, and answer different
  questions: the speller asks *did you mean something else?*, the constraint
  stage asks *which of your filters emptied this, and what would relaxing each
  one return?* Only the second helps an agent that filtered on size 10.

⚠️ This list said **9 stages** until 2026-08-16, and the capability manifest's own
docstring cites "the pipeline has 9 stages -- it has 10" as its founding example
of prose drifting from code. The document in which that was found kept the error
for a further day. Regenerate claims; do not retype them.

### Personalisation — one mechanism, not two

The segment is part of the page **trigger**, so personalisation *is* page
resolution:

```
mens>shoes@test_a     ← most specific
mens>shoes@
mens@test_a
mens@
@  (default)          ← first LIVE page wins
```

Two rules: **depth before breadth**, and **profile before generic at the same
depth only**. The second is what makes A/B testing and personalisation the same
mechanism instead of two subsystems.

Composition happens **within** the winning page, never across pages. That single
sentence is the whole Endeca model.

---

## 4 · The merchandiser workbench

Django + Wagtail **mounted inside** the FastAPI process — one uvicorn, one port,
one systemd unit. Wagtail is an *admin shell*, not an ORM: pages and widgets stay
pydantic, and the widget forms are **generated** from `model_json_schema()`, so
the screens and the API cannot drift.

| Screen | What it answers |
|---|---|
| **S1 Inspector** | "Why is *this* page showing?" — every candidate, with a verdict and what to do about it |
| **S2 Trigger tree** | The nav_state hierarchy; configured vs inherited |
| **S3/S4 Editor** | Lego page editor; the palette offers only what the template allows |
| **S5 Preview** | "On 12 Dec, for segment test_a, at mens>shoes — what renders?" |
| **S6 Schedule** | Overlapping campaigns over time; the tree cannot show time |
| **S7 Query health** | What searches are doing — **leads with the fallback rate** |
| **S8 Synonyms** | The fix for "customers search for trainers and get nothing" |

Screens link into each other deliberately: a failing query in S7 opens S8 with
the query prefilled. *A screen you cannot reach from the screen that found the
problem does not get used.*

---

## 5 · What was measured

On **4,998 real Amazon products with 5,482 human ESCI judgements** — not a judged
set we wrote ourselves.

| Configuration | nDCG@10 | Latency |
|---|---|---|
| lexical only | 0.527 | — |
| vector only | 0.492 | — |
| fusion RRF | 0.533–0.537 | 9.3 ms (laptop) |
| **fusion + rerank@25** | **0.569** | 82.5 ms laptop · **266 ms VPS3** |

- 🔴 **RETRACTED: "vector beats lexical by +0.206."** That was measured against a
  judged set we wrote, full of deliberate vocabulary mismatches — an exam written
  around the candidate. On human judgements vector **loses**.
- 🟢 **Reranking earns its place: +0.035**, three times the gain fusion itself
  earned. It costs ~2.4× latency on production hardware, so it is **opt-in**.
- 🔴 **RRF vs weighted is still undecided** (0.002 apart). Three judged sets have
  failed to separate them.
- ⚠️ The corpus **is** the judged set, so production recall will be lower. These
  numbers rank configurations; they are not a production recall claim.

---

## 6 · Security and compliance

All seven items of [SECURITY.md](SECURITY.md) are built and deployed.

| | |
|---|---|
| **Authentication** | `Authorization: Bearer sk_live_…`. Tenant comes from the key; `X-Tenant-Id` is deleted. Scopes `search`/`admin`, and **admin does not imply search** |
| **Tenant isolation** | Enforced and tested at **two layers** — every HTTP route, and every store method taking a `tenant_id` |
| **Audit trail** | Append-only, written **inside the changing store's transaction**. Actor required, no default |
| **Rate limiting** | Token bucket per credential, 429 + `Retry-After` |
| **Solr auth** | **ON in production** — anonymous `:8983` returns 401 |
| **Supply chain** | CycloneDX SBOM, `pip-audit` on push **and weekly**, stated patch SLA |
| **Behavioural data** | Consent-gated, HMAC pseudonymisation, DSAR export/erase, bounded retention. **OFF unless a pepper is set** |

Two contrasting guarantees, deliberately opposite:

- `audit_log` is **evidence** — atomic with its change. A write that cannot be
  recorded must not happen.
- `query_log` and `events` are **telemetry** — they must never fail a shopper's
  search.

Customer-facing detail: [HARDENING.md](HARDENING.md) · [PRIVACY.md](PRIVACY.md).

---

## 7 · Deployment

One process on VPS3, behind Apache.

```
Cloudflare → Apache (Basic auth) → uvicorn :8097
                                    ├─ /            search console
                                    ├─ /search …    API
                                    └─ /workbench/  Wagtail (ASGI mount)
Solr  127.0.0.1:8983   (auth ON)
Postgres  saral_search
```

```bash
git fetch && git merge --ff-only origin/master
.venv/bin/python manage.py migrate && manage.py collectstatic --noinput
./ops/bin/init-workbench.sh
systemctl restart saral-search-api
```

⚠️ **A failed workbench mount does NOT stop search** — by design. So a 200 on
`/health` says nothing about it; check
`journalctl -u saral-search-api | grep "workbench NOT mounted"`.

⚠️ **The first request after a restart loads ~540 MB of ONNX models** and can take
well over 15 s. Health checks with a short timeout will fail during that window —
measured: first call timed out at 15 s, warm calls answer in **48 ms**. Any
monitoring or deploy gate needs a startup grace period.

---

## 8 · Findings and recommendations

These came out of running the system, not from reading it.

### 8.1 🟢 RESOLVED 2026-08-15 · cross-lingual retrieval works, and the bug was ours

> **This finding was wrong about the cause, and is kept because being wrong in
> public is the point of the document.** The symptom was real; the diagnosis
> ("the model matches the morpheme") was not.

The headline differentiator is cross-lingual semantic search. **English semantic
retrieval is genuinely good** — `"quiet fan for bathroom"` returns *"Broan Very
Quiet Ceiling Bathroom Exhaust Fan"* without those exact words.

**Spanish → English appeared not to.** `"ventilador de techo"` returned air
vents, a pool toy and a VTech board.

🟢 **The cause was ours, not the model's.** When the strict lexical pass found
nothing the pipeline loosened to match-any, which matches the Spanish
preposition **"de"** — present in nearly every Spanish title in the corpus —
pulling in 38 arbitrary products at fusion weight 1.0 against the vector
branch's 0.4. They won.

Trying the vector branch **before** loosening moved the first real ventilation
fan from **rank 26 to rank 6**, with `title_en:ventilador` matching **zero**
documents — so it genuinely crossed languages. With `rerank=true` it reaches
rank 2. Pinned by `tests/query/test_vector_tried_before_fallback.py`, which
fails if the order is tidied back.

Two distinct causes, which need separating before either is "fixed":

1. **The data may not support the test.** Zero documents contain `ventilador`;
   the ESCI subset has no Spanish fan products. This may not be a fair test.
2. **The fallback poisons fusion.** When the strict lexical pass finds nothing,
   the pipeline loosens and injects ~1,800 irrelevant documents into RRF, which
   drowns the vector branch's decent results. Vector-only put a real *Panasonic
   Ventilation Fan* in the top 5; through the API it was nowhere.

**Recommendation:** measure (2) first — it is a code decision and cheap to test.
Hypothesis: *when a vector branch is present and the strict lexical pass returns
zero, do not fall back; let the vector branch stand alone.* Then reload a corpus
with real multilingual coverage to settle (1). Do not claim the differentiator in
a demo until one of these is closed.

### 8.2 🔴 Failures come back *wrong*, not *empty*

Measured in production: a nonsense query returned **207 results** with
`fell_back: yes`. With `all_partial` plus fallback, a failing query rarely comes
back empty — it comes back full of the wrong things, which is worse, because
nobody reports it as broken.

This is why **S7 leads with the fallback rate** rather than the zero-result count
the spec was written around. Same root cause as 8.1.

### 8.3 🟠 Reranking under-delivers if `rows` is small

The rerank pool **is** `rows`. The default (24) matches the measured depth (25),
so the default is honest — but a caller asking for `rows=10` silently gets far
less than +0.035. `diag.rerank.shallow_pool` now says so.

### 8.4 🟠 Repository security settings are off

Checked on the GitHub API: **secret scanning, push protection and Dependabot
security updates are all disabled.** Cheap to turn on, and directly relevant to
the supply-chain posture in §6.

### 8.5 Operational

- `init-db.sh` **and** `init-workbench.sh` must both run after any test run — the
  test fixture drops the schema, and one test flushes Django's tables.
- Solr and the JVM are **not** covered by our CVE scanning. They are the largest
  attack surface in the deployment. This is our gap, not the customer's.

---

## 9 · What is deliberately not built

| | Why |
|---|---|
| **Learning to Rank** | Needs real click traffic. A model trained on synthetic clicks is a model of nothing |
| **SSO / OIDC** | Designed, not built. Offboarding needs disabling the account here too |
| **Approval workflow** | The audit trail records; it does not gate |
| **Rules UI** | Deliberate — pin/bury/boost are widget types now, so a rules UI would teach a model we are removing |
| **Image search** | e5-small is text-only; a CLIP-class model is a *different vector space* |
| **Shared-counter rate limiting** | In-process today, so N workers multiply the limit |
| **DPIA · WCAG audit · encryption at rest** | Not started. 🔴 The DPIA now BLOCKS four features — see §10 |
| **Recommendations · personalization beyond segments** | Blocked on the same behavioural data as LTR |
| **Conversational answers** | No LLM in the request path. `GET /capabilities` and the agent tools make us usable by someone else's, which is the cheaper half |
| **Platform connectors** | The adapter contract is stable; no ATG, WCS, Shopify or SFCC connector exists. The Endeca **configuration** importer does, at 80% coverage on documented fixtures |
| **Failover** | Two nodes provably agree (`ops/HA.md`); routing between them is the customer's proxy |
| ~~**Product-level effectivity**~~ | 🟢 **ENFORCED — this row was WRONG until 2026-08-18.** `RetrievalPlan.include_out_of_window` defaults to `False` (`model/plan.py:146`) and `SolrAdapter` emits `-effective_from:[NOW TO *]` and `-effective_to:[* TO NOW]` (`index/solr.py:411-412`). The ranges are NEGATIVE on purpose: the positive form would drop every product that never set a window, treating "unmarked" as "expired". Pinned by `tests/query/test_effectivity.py` (7 tests). ⚠️ The false claim reached a design consult on 2026-08-18 and produced a recommendation to implement the positive form — i.e. to build the bug the code already avoids |

### Built since this document was first written

Not a changelog — these change what the table above used to say.

| | |
|---|---|
| **Autocomplete** | `GET /suggest`, 0.3–0.5 ms median on 4,998 products, honouring tenant, entitlements and the merchandiser exclusion |
| **Three ingestion lanes** | Lane A at 12 steps, Lane B at `POST /price/{domain}` with a Postgres watermark, Lane C at `POST /relations` on the zero boundary |
| **Attribute registry** | `facetable` / `searchable` / `is_variant_axis` are read for the first time; the hardcoded three-facet default is gone |
| **Capability contract** | `GET /capabilities`, generated by executing the mapper, with value shapes and a list of what is NOT supported |
| **Agent tools** | `GET /mcp/tools`, parameters generated from the contract, no `tenant_id` argument |
| **Agent readiness** | `GET /readiness` — which attribute blocks a citation, ranked by breadth |
| **Negotiable retrieval** | On zero results, which constraint is binding and what relaxing each would return, with real counts |
| **Client filters** | Guided navigation was one-directional: facets were returned with no way to send one back |

---

## 10 · What needs a decision

Not engineering choices — these need a person:

1. **Pen-test** — worth doing now; before §6 it would only have reported what
   SECURITY.md already said.
2. **SIG/CAIQ answers** — answerable truthfully for the first time.
3. 🔴 **Enable behavioural capture** — the one decision blocking work. It gates
   learning-to-rank entirely, personalization beyond segments, behavioural
   recommendations and revenue attribution. The code is ready and the pepper is
   deliberately unset. It needs a DPIA, a design-partner tenant, a consent
   surface, a retention period, and a pepper-rotation policy decided BEFORE the
   first event -- rotating it orphans every existing row and breaks erasure for
   them. Questions and the honest fallback if the answer is *no* are in
   `docs/superpowers/specs/2026-08-16-behavioural-decision.md`.
4. ~~**Cross-lingual**~~ — settled 2026-08-15, see §8.1. The cause was ours.
5. **Which vertical sells first** — it sequences the model gaps in the field
   audit's §E (UoM, review text, contract pricing, compliance). Commercial, not
   technical.
6. **Deploy `master` to VPS3** — merged and NOT deployed. It needs the
   blue/green sequence in `ops/DEPLOY.md`; a pull-and-restart takes the index
   down for writes.

---

### Further reading

[ARCHITECTURE.md](ARCHITECTURE.md) — diagrams and data flow ·
[SECURITY.md](SECURITY.md) — gap analysis and the seven items ·
[HARDENING.md](HARDENING.md) — the self-hosted customer's guide ·
[PRIVACY.md](PRIVACY.md) — behavioural data, consent and subject rights ·
[ENGINEERING_TRAPS.md](ENGINEERING_TRAPS.md) — working hub, including every trap this repo has paid for.
