#!/usr/bin/env python3
"""The shared context every behavioural consult sends.

One copy, because five consults that describe the product slightly differently
get five answers that cannot be compared. Everything here is MEASURED or read
off the running system -- no rounded-up numbers, no aspirational claims. Where
something was retracted, the retraction is included: a consultant who is told
only the good numbers gives advice for a product that does not exist.
"""

CONTEXT = r"""
================================================================================
PART A — THE PRODUCT
================================================================================

Name: **Anvi** (internal repo `saral-search`, python package `csearch`).
It is a **commerce search platform** built on Solr 10, sold to mid-size and
enterprise retailers.

Two things it is, precisely:

1. **An Endeca migration instrument.** Oracle Endeca is end-of-life and a large
   installed base of retailers is stuck on it. Anvi implements the parity
   features -- match modes, a ranking stack, merchandiser rules, guided
   navigation, dynamic landing pages triggered by navigation state -- so an
   Endeca deployment can be moved across and MEASURED rather than argued about.
2. **A cross-lingual semantic search engine.** A Spanish query finds an English
   product. Multilingual-e5-small under ONNX Runtime, 384-dim vectors, Solr
   DenseVectorField, fused with the lexical branch.

Positioning that constrains everything below: **Anvi runs INSIDE the customer's
infrastructure and no data leaves it.** Single-tenant or multi-tenant, but always
the customer's hardware or cloud account. There is no Anvi-operated SaaS, no
central data lake, no cross-customer model. That is deliberate -- it is the main
differentiator against Coveo/Algolia/Bloomreach, all of which are SaaS and all of
which pool usage data centrally.

The competitor to beat is **Coveo**. Their ML tier is: ART (automatic relevance
tuning from clicks), IAPR (in-product recommendations), DNE (dynamic navigation
experience -- facet ordering from behaviour), RGA (relevance-generative
answering), SE (smart snippets), plus query suggestions. ALL of it is fed by a
central usage-analytics pipeline. Anvi cannot copy that architecture and must
not pretend to.

Current commercial stage: **pre-first-customer.** No design partner signed. No
real shopper traffic has ever hit this system. Everything measured below is on a
public research corpus.

================================================================================
PART B — ARCHITECTURE AS BUILT (this is real, not planned)
================================================================================

19 python modules with ENFORCED layering (`tests/test_layering.py` fails the
build on a forbidden import):

  auth/       API keys -> Principal. Bearer `sk_live_<key_id>_<secret>`. The
              tenant comes from the KEY; there is no request input that can
              change it. Scopes `search` and `admin`; admin does NOT imply
              search.
  audit/      append-only trail, written INSIDE the changing store's
              transaction so a change and its record commit together.
  model/      pure data, imports nothing.
  fragments/  owns Postgres. SOURCE OF TRUTH.
  enrich/     enrichment DAG, e5-small under ONNX Runtime, hash-gated.
  index/      owns Solr. The ONLY module that knows Solr syntax exists.
              Solr is a DISPOSABLE PROJECTION of Postgres.
  rules/      merchandiser rules + synonyms, engine-agnostic.
  nav/        guided navigation, pure computation over facet counts.
  feed/       ingestion, monotonic guard, orphan replay, blue/green reindex
              with verify-before-swap.
  query/      the pipeline, ELEVEN stages, order owned by core:
              parse -> synonyms -> page -> rules -> retrieve -> rerank ->
              navigate -> attributes -> spell -> constraints -> present
  api/        composition root, FastAPI.
  capability/ per-tenant feature gating (see PART C).
  workbench/  merchandiser UI. Django + Wagtail MOUNTED INSIDE the FastAPI app
              at /workbench. Same process, same port.
  registry/   attribute type ledger, first-seen-wins per tenant.
  experience/ dynamic landing pages triggered by (page_type, nav_state,
              profile) with effective date ranges and draft/active status.

**1423 tests, TDD against live Postgres 17 and Solr 10, NO MOCKS.** That policy
found roughly 14 real defects that mocks would have hidden.

Deployed: VPS3, Ubuntu 24.04, **4 cores, 15 GB RAM, NO GPU.** Solr heap 2g. One
uvicorn worker. Postgres local. Apache Basic auth is the only public door.
Live at search.aarambhax.net with 4,998 products.

================================================================================
PART C — THE CAPABILITY FRAMEWORK (shipped 2026-08-18, relevant to your answer)
================================================================================

Every optional feature is a declared Capability, and what a tenant actually gets
is resolved at request time:

    effective = deployment ∩ tenant ∩ runtime ∩ privacy ∩ health

evaluated in that order, stopping at the FIRST failure so the reason reported is
the most actionable. Eight capabilities are declared: cms, rules, semantic,
rerank, signals, recommend, personalize, migrate.

Properties that matter for your answer:

  * The pipeline is BUILT PER TENANT from the resolution. An unfilled optional
    slot is OMITTED, not stubbed. Two tenants in one process get different
    pipelines.
  * A disabled capability's routes answer **404**, not 501 -- 501 would confirm
    the software contains the feature and disclose the roadmap to an
    unauthenticated prober. 503 is reserved for on-but-broken.
  * `validate_activation` NEVER auto-cascades. Enabling `personalize` while
    `signals` is off RAISES, rather than switching behavioural capture on as a
    side effect of an unrelated request.
  * `signals` and `personalize` are declared `privacy_sensitive`, and the CLI
    REFUSES to enable them without `--acknowledge-dpia`, which records who
    acknowledged and when.
  * The database stores only BOOLEANS naming declared entries. A source scan
    forbids resolving a name from a DB value to a callable -- otherwise Postgres
    write access becomes code execution.

So: the gating for behavioural features is BUILT AND ENFORCED. What is missing
is the decision to turn it on, and everything downstream of it.

================================================================================
PART D — WHAT BEHAVIOURAL CAPTURE ALREADY EXISTS (built, OFF in production)
================================================================================

  * An `events` table exists in Postgres.
  * **Consent is an INPUT with NO DEFAULT.** `unknown` is treated as denied. The
    storefront must state consent per event.
  * `subject_id = HMAC(pepper, tenant_id ‖ raw_identifier)`. The raw identifier
    is NEVER stored.
  * The whole thing is OFF without `CSEARCH_EVENT_PEPPER`, which is unset in
    production.
  * DSAR export and erase take the identifier in the REQUEST BODY -- a URL path
    would put a personal identifier in access logs.
  * **Events NEVER reach Solr**, and a test enforces it. A Solr rebuild would
    otherwise undo an erasure.
  * `query_log` is BEST EFFORT (telemetry must never fail a shopper's search)
    while `audit_log` is ATOMIC (evidence must never be lost). `query_log` has
    NO user, session or IP column and a test enforces that; free-text queries
    can still contain PII, so a cron job enforces retention.

Privacy position stated to customers in docs/PRIVACY.md: Anvi processes **no
personal data by default**, and the customer holding all data is what makes Anvi
**not a processor** under GDPR or DPDP. Turning capture on does not change who
the controller is -- data still never leaves the customer -- but the deployment
now processes personal data and the customer must have decided that deliberately.

⚠️ Known and accepted: **pseudonymisation is NOT anonymisation.** A pseudonymised
record remains personal data; it reduces risk and contains breaches, it does not
remove obligations.

🔴 Known trap: **rotating the pepper ORPHANS every existing row and breaks
erasure for them.** A subject whose identifier hashed under the old pepper can no
longer be found, so a DSAR erasure silently misses their data.

================================================================================
PART E — WHAT IS MEASURED (and what was RETRACTED)
================================================================================

Corpus: **4,998 real Amazon products (ESCI, Apache-2.0) with 5,482 HUMAN
relevance judgements.** Not synthetic.

nDCG@10:
    lexical only      0.527
    vector only       0.492      <- vector LOSES to lexical
    fusion RRF        0.537      <- best
    fusion weighted   0.535

🔴 **RETRACTED: "vector beats lexical by +0.206."** That was measured against a
judged set we wrote ourselves, full of deliberate vocabulary mismatches -- an exam
written around the candidate. On human judgements vector loses by 0.035. This is
the single most important lesson in the project's history and it should shape how
you answer: **we have repeatedly fooled ourselves with evaluation sets that could
not discriminate.**

Recall@50, grade >= 2:
    lexical `all` (mm=100%)   0.133    <- was the DEFAULT; returned ZERO documents
                                          for 133 of 191 real queries (70%)
    lexical `all_partial`     0.494    <- now the default
    lexical `any`             0.613
    vector                    0.575
    fusion RRF                0.645

Cross-encoder reranking (ms-marco-MiniLM-L6, English-trained):
    nDCG@10 0.533 -> 0.569 (**+0.035**), 3x the gain fusion earned.
    Cost on this 4-core no-GPU box: **112ms -> 266ms**.
    Pinned docs are NOT reranked and not even scored -- a model reordering a
    merchandiser's pin would silently overrule them.

Cross-lingual, measured: "ventilador de techo" (Spanish, ceiling fan) against an
English-titled catalogue. `title_en:ventilador` matches 0 documents, so any hit
is genuinely crossing languages. Vector-first moved the first real ceiling fan
from rank 26 -> rank 6; adding rerank moved it 6 -> 2.

Throughput measured on the real box: **embedder 29.4 docs/s** on realistic
mixed-length text (a uniform-length fixture gave 612 docs/s -- 20x wrong). So a
400,000-product catalogue takes ~3.8 hours to embed.

Also measured: **a nonsense query returns 207 results with `fell_back=yes`.** The
strict pass finds nothing and the pipeline loosens. So ZERO-RESULT QUERIES ARE
RARE BECAUSE THE FALLBACK HIDES THEM. Query Health leads with FALLBACK RATE, not
zero-result count.

================================================================================
PART E2 — WHAT SHIPPED SINCE (2026-08-20/21), so you do not re-propose it
================================================================================

**Behavioural Phase 0 is BUILT and DEPLOYED. Capture is still OFF.**

  * `subject_ledger` -- identifier maps to a RANDOM uuid; events carry only the
    uuid. Lookup key is HMAC(pepper, tenant‖raw), NOT a bare hash. Erasure
    deletes the ledger row and the history becomes permanently unlinkable.
    Rotation is LAZY because bulk re-keying is impossible -- the ledger
    deliberately does not store raw identifiers.
  * `query_impressions` -- written AT QUERY TIME: rendered doc_ids IN ORDER,
    per-document features (lexical score+rank, vector score+rank, rerank score),
    which rules fired, which docs were pinned, model version, match mode,
    fallback flag. Gated on the `signals` capability being EFFECTIVE.
  * `query_id` on every search response, so a click can name its impression.
    There was NO query_id anywhere before this.
  * PII REDACTION on the query_log write path. Measured: 0 false positives over
    26,416 real shopper queries.
  * `events` AND `query_impressions` are RANGE-partitioned by month; retention
    is DROP TABLE. A cron provisions 3 months ahead.
  * MEASURED on VPS3 (the real 4-core box): LightGBM 100 rounds over 500k rows
    = 4.4s, 184MB peak. ONNX scoring 50 docs, 15 trees = 0.013ms p50. So the
    compute envelope for LTR is NOT a constraint.

================================================================================
PART F — THE FOUR FEATURES THAT ARE BLOCKED, AND WHY
================================================================================

| Feature | Status without behavioural events |
|---|---|
| **Learning to rank** | NOT POSSIBLE. A model trained on synthetic clicks is a model of nothing -- which is exactly why LTR was deferred originally. |
| **Personalization** | Segments only, which already exists (a `profile` field on the query, a shopper segment supplied by the storefront). No affinity, no session signal. |
| **Recommendations** | Catalogue STRUCTURE only -- same category, shared attributes, variant siblings, bundle components. Weaker than co-purchase, and it must be LABELLED as structural in the workbench rather than presented as behavioural. |
| **Revenue analytics** | No conversion, no attribution. Query Health can show traffic and failure; it cannot show what sold. |

Deliberately NOT built, and the reasons still stand:
  * LTR -- needs real click traffic.
  * Voice -- needs ASR, an external service and a privacy decision.
  * Image search -- `image_vector` and the orchestrator are ready, but e5-small
    is text-only; a CLIP-class model produces a DIFFERENT vector space, so
    `image_vector` cannot be compared against `text_vector` without a shared
    encoder.
"""
