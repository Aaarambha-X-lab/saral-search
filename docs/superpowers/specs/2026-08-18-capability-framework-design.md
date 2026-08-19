# Capability framework — design

**Date:** 2026-08-18 · **Status:** DRAFT, awaiting review
**Consult:** [`docs/CONSULTS/2026-08-18_capability-framework-gemini.md`](../../CONSULTS/2026-08-18_capability-framework-gemini.md)
(gemini-3.7-flash, 23,304 chars, `finishReason=STOP`)

## §0 · Why this exists

Everything Anvi does is composed as **code**, not as product.

`query/runner.py:9` claims *"Every stage has the same signature. That is what makes
the pipeline configuration rather than code."* That claim is false. The stage list
is a hardcoded Python list in `api/deps.py:327-359`, and the ordering rationale —
bought with three real defects — lives in a docstring.

Consequences, each verified against the code:

| | |
|---|---|
| Nobody outside the team can **see** what the product does without reading `deps.py` |
| Adding or reordering a stage means editing the composition root, so a customer must **fork** |
| **Per-tenant pipelines are impossible**. Coveo's core model is many pipelines, condition-routed |
| `tests/test_layering.py` enforces imports but has **no concept of "this module may be absent"**, so core depends on `rules/` and `experience/` |
| A missing reranker model means the stage **silently does nothing** — `rerank:true` returns HTTP 200 forever and never reranks |

### Scope

**IN:** the capability framework, and the **query** pipeline wired into it. Plus two
schema-correctness items found while designing (R33, R34) that cannot wait.

**OUT (Spec 2):** ingestion lanes, deletion semantics, Stream API. `feed/` is the
module that will run the 400k corpus load; refactoring it at the same time is how
you break your own demo.

**OUT (explicitly):** LTR, personalization models, recommendations beyond
structural, connectors, SSO. All blocked on behavioural capture, which is a
decision not an engineering task.

### 🔴 Budget cap

The consult's §17 is accepted: **34 queries all time, zero behavioural events, no
design partner.** A dynamic plugin engine for 50 hypothetical capabilities is
displacement activity.

**Hard cap: 5 working days.** Build the minimal skeleton with 4 gates, wire the 8
capabilities that already exist, and stop. Any requirement below marked `P2` is
explicitly deferred if the cap is reached.

### Corrections to existing docs

🔴 `docs/OVERVIEW.md §9` states *"`effective_from`/`effective_to` are POPULATED and
enforced by NOTHING, so an expired product is still returned."* **This is stale and
wrong.** Verified: `model/plan.py:146` defaults `include_out_of_window=False`, and
`index/solr.py:403-412` emits `-effective_from:[NOW TO *]` and
`-effective_to:[* TO NOW]`. `tests/query/test_effectivity.py` covers it. The
negative-range form is deliberate — the positive form would drop every product that
never set a window. **Fix the doc as R40.**

---

## §1 · Requirement inventory — 40 requirements

Every row below is specified in full later in this document. No row is summarised
away. Count: **40**, of which **34 are P1** (inside the 5-day cap) and **6 are P2**
(R29, R30, R31, R32, R38, R39).

⚠️ 34 P1 requirements in 5 days is aggressive. If the cap binds, the order of
sacrifice is: R34 (schema report — the detection in R33 is what matters), then R23
(`/architecture` — no customer has asked for it yet), then R4 (slot predicates —
one real case, and the speller is currently harmless on an empty query). Do NOT
sacrifice R6, R7, R11, R25 or R33: each closes a silent-failure or privacy hole,
which is the entire justification for the work.

| # | Requirement | Group | Pri |
|---|---|---|---|
| R1 | `Capability` declaration type, frozen | A model | P1 |
| R2 | Capability registry is an immutable in-code map; DB stores booleans only | A model | P1 |
| R3 | Core owns the pipeline skeleton with named slots | A model | P1 |
| R4 | Slot execution predicates (`run_if`) | A model | P1 |
| R5 | `requires` dependency graph, acyclic | A model | P1 |
| R6 | NO auto-cascade: enabling a capability whose prerequisite is off FAILS | A model | P1 |
| R7 | `privacy_sensitive` flag with explicit acknowledgement gate | A model | P1 |
| R8 | The eight existing capabilities declared | A model | P1 |
| R9 | Deployment gate (env) | B gates | P1 |
| R10 | Tenant gate (Postgres `tenant_capability`) | B gates | P1 |
| R11 | Runtime gate (static probes) | B gates | P1 |
| R12 | Health gate (circuit breaker) | B gates | P1 |
| R13 | Deterministic gate evaluation order | B gates | P1 |
| R14 | Structured suppression logging, rate-limited | B gates | P1 |
| R15 | `PipelineKey(tenant_id, pipeline)` with `pipeline="default"` | B gates | P1 |
| R16 | Pipeline composed from the resolved set | C compose | P1 |
| R17 | Empty slot is skipped, not stubbed | C compose | P1 |
| R18 | `deps.py` reduced to a thin assembler | C compose | P1 |
| R19 | Ordering rationale moves into the skeleton, not lost | C compose | P1 |
| R20 | Disabled capability endpoint → **404** | D contract | P1 |
| R21 | Enabled-but-runtime-unmet → **503** | D contract | P1 |
| R22 | `GET /capabilities` scoped by caller | D contract | P1 |
| R23 | `GET /architecture` attestation manifest | D contract | P1 |
| R24 | Per-request diag names active capabilities | D contract | P1 |
| R25 | `test_layering.py`: core MUST NOT import optional | E enforce | P1 |
| R26 | Every route claimed by core or exactly one capability | E enforce | P1 |
| R27 | `capability/contract.py` derives from the resolved set | E enforce | P1 |
| R28 | `tenant_capability` writable ONLY via CLI | F change | P1 |
| R29 | Append-only config revisions | F change | P2 |
| R30 | Pointer activation + one-call rollback | F change | P2 |
| R31 | `?preview_revision=` for merchandiser preview | F change | P2 |
| R32 | Config export/import bundle | F change | P2 |
| R33 | 🔴 Cross-document attribute type-conflict detection | G schema | P1 |
| R34 | Schema discovery report from pushed data | G schema | P1 |
| R35 | `@spec_assertion` decorator | I test | P1 |
| R36 | Evidence artifact, CI-generated | I test | P1 |
| R37 | Functional test catalogue (the discriminating tests) | I test | P1 |
| R38 | `csearch doctor` first-run verification | F change | P2 |
| R39 | `analytics_export` capability declared but unimplemented | A model | P2 |
| R40 | Fix stale `OVERVIEW.md §9` effectivity claim | docs | P1 |

Deferred to Spec 2, recorded here so they are not lost: deletion semantics
(tombstone claims), Stream API full-catalog replace, ingestion resource bounds for
the 400k load, `catalog_versioning` as an addressable capability.

---

## §2 · Group A — the capability model

### R1 · `Capability` declaration type

```python
# src/csearch/capability/declare.py
@dataclass(frozen=True)
class Capability:
    name: str
    slots: tuple[str, ...]              # which skeleton slots it may fill
    endpoints: tuple[str, ...]          # routes it owns
    requires: tuple[str, ...] = ()
    needs_runtime: tuple[str, ...] = () # probe names, see R11
    privacy_sensitive: bool = False     # see R7
```

Frozen because a capability is a fact about the code, not runtime state.

**TDD:** `test_capability_is_immutable` — mutating any field raises
`FrozenInstanceError`.

### R2 · Registry is in-code; the DB stores booleans only

**Requirement.** `CAPABILITIES: Mapping[str, Capability]` is a module-level constant.
The database stores **only** `(tenant_id, capability_name, enabled)`. Nothing
constructs a `Capability`, imports a module, or resolves a callable from a database
value.

**Why (security).** If capability resolution resolved code by name from
`tenant_capability`, then Postgres write access would become **remote code
execution**. The consult flagged this as the framework's primary new attack surface.

**Solution.** Resolution reads a name from the DB and looks it up in the in-code
map. An unknown name is **ignored and logged**, never resolved to anything callable.

**TDD:**
- `test_unknown_capability_name_in_db_is_ignored` — insert a row whose
  `capability_name` is a dotted path to a dangerous standard-library callable,
  assert resolution ignores it, logs it, and the effective set is unchanged.
- `test_resolution_performs_no_dynamic_lookup` — scan
  `src/csearch/capability/` and fail on `importlib`, `__import__`, `eval`, `exec`,
  or a `getattr` whose second argument is not a literal. Same shape as the existing
  `tests/audit/test_append_only.py` source scan.

### R3 · Core owns the skeleton

**Requirement.** The pipeline skeleton is a constant in core. A capability declares
which slot it *may* fill; it cannot declare position.

```
parse → [synonyms] → [page] → [rules] → retrieve → [rerank]
      → navigate → attributes → [spell] → constraints → present
```

ELEVEN stages, captured from the running composition root on 2026-08-18. Neither
document in the repo agreed: `Services.pipeline`'s docstring names seven and
`CLAUDE.md` said ten.

Bracketed = capability slot. Unbracketed = core, always present.

**Why.** Three of these orderings were bought with real defects (§0). Scattering
that knowledge across capability declarations guarantees someone eventually plugs
one into the wrong place.

⚠️ `redirects` is **not** a slot. It is already implemented inside `rules/`
(`rules/engine.py:66`, `model/context.py:78`) and already short-circuits, so it
belongs to the `rules` capability and needs no position of its own. An earlier draft
of this diagram invented a slot for it; `capability/declare.py` matches the running
pipeline instead. There is also no `personalize` slot yet — that capability has no
implementation, so inventing a position for it would put an empty slot in the
skeleton with nothing able to fill it.

**TDD:** `test_capability_cannot_declare_a_slot_core_does_not_own` — a capability
naming slot `"nonexistent"` fails registry validation at import time.

### R4 · Slot execution predicates

**Requirement.** Each slot may carry `run_if(ctx) -> bool`. Core enforces topology;
stages set context flags.

**Why (the one real case).** A rule that converts `nike` into a brand constraint and
blanks the text term makes downstream spelling correction not just useless but
corrupting. With a fixed skeleton and no predicate, the speller would run on an
empty query.

**Solution.** `RulesStage` sets `ctx.skip_spell = True` when it produces a
high-confidence exact binding. The `spell` slot declares
`run_if=lambda ctx: not ctx.skip_spell`.

**TDD:** `test_exact_brand_binding_skips_the_speller` — assert `diag.stages` does
**not** contain `spell`, and that it **does** on the same query without the rule.
The negative half is what makes it discriminating.

### R5 · `requires` graph, acyclic

**TDD:** `test_capability_graph_is_acyclic` — topological sort over `CAPABILITIES`;
a cycle fails at import.

### R6 · NO auto-cascade

**Requirement.** Enabling `recommend` while `signals` is off **raises
`CapabilityDependencyError`**. It must never auto-enable `signals`.

**Why.** This is the failure mode we most fear. `signals` is behavioural capture —
a **privacy decision requiring a DPIA, a consent surface, a retention period and a
pepper-rotation policy**, all of which must be decided BEFORE the first event
because rotating the pepper orphans existing rows and breaks erasure for them. A
config toggle must not be able to start collecting personal data as a side effect.

**TDD:** `test_enabling_recommend_without_signals_raises_and_does_not_enable_signals`
— assert the exception, **and** assert `signals` is still absent from the effective
set afterwards. Asserting only the exception would pass even if the cascade ran
first.

### R7 · `privacy_sensitive` acknowledgement gate

**Requirement.** A capability with `privacy_sensitive=True` requires **all three**
before it resolves as effective:

1. `CSEARCH_EVENT_PEPPER` set in the environment (no default, as today)
2. A tenant row `behavioural_consent_acknowledged = true`
3. An explicit `acknowledge_dpia=True` argument at the CLI that writes it

Missing any one → `unavailable`, `reason="privacy_unmet"`.

**TDD:** `test_signals_stays_unavailable_with_pepper_but_no_acknowledgement` and the
symmetric `test_signals_stays_unavailable_with_acknowledgement_but_no_pepper`. Both
directions, because a single test passes if either check is missing.

### R8 · The eight capabilities

| name | module | slots | endpoints | requires | needs_runtime | privacy |
|---|---|---|---|---|---|---|
| `cms` | `experience/`, `workbench/` | `page` | `/workbench/*`, `/pages*` | — | — | no |
| `rules` | `rules/` | `rules`, `redirects` | `/rules/*`, `/synonyms*` | — | — | no |
| `semantic` | `enrich/embedder` | *(retrieve branch)* | — | — | `embedder_model` | no |
| `rerank` | `enrich/reranker` | `rerank` | — | — | `reranker_model` | no |
| `signals` | `events/` | — | `/events`, `/privacy/*` | — | `event_pepper` | **yes** |
| `recommend` | `recommend/` | — | `/recommend/*` | — | — | no |
| `personalize` | *(none yet)* | `personalize` | — | `signals` | — | **yes** |
| `migrate` | `migrate/` | — | *(none yet)* | — | — | no |

⚠️ `recommend/` today is **structural only** and needs no `signals` to run. Declaring
`requires=("signals",)` would break a working endpoint, so it is declared with
`requires=()`. A second capability `recommend_behavioural` with
`requires=("signals",)` arrives when there is behaviour to learn from. Open
question §7.1.

**TDD:** `test_every_declared_endpoint_exists_in_the_app_route_table` — driven by
the app's own routes, the same technique as
`tests/api/test_isolation_boundary.py`. A typo'd endpoint pattern fails the build.

### R39 · `analytics_export` declared, unimplemented — P2

The consult's one correct "missing capability": batch egress of search events to
S3/BigQuery for offline attribution. Enterprises will not deploy without it.
Declared now with no implementation so `/capabilities` lists it under `unsupported`
truthfully; built after Spec 2.

---

## §3 · Group B — resolution

### R9-R12 · Four gates

```
effective = deployment ∩ tenant ∩ runtime ∩ health
```

| Gate | Source | Answers | Changes on |
|---|---|---|---|
| **deployment** | `CSEARCH_CAPABILITIES` env, absent = all declared | what this install may run | restart |
| **tenant** | Postgres `tenant_capability` | what this tenant bought | CLI write |
| **runtime** | static probes | can it actually run | process start + on demand |
| **health** | rolling metrics | should it run right now | continuously |

### R11 · Runtime probes

| Probe | Check |
|---|---|
| `embedder_model` | ONNX file present AND a real forward pass produces a 384-dim vector |
| `reranker_model` | cross-encoder file present AND scores a known pair |
| `event_pepper` | env var set and non-empty |

⚠️ A probe must **execute**, not stat a file. The repo's history is explicit that a
present-but-broken artifact reads as healthy: a 2-element vector fixture hid a 414
on every semantic query behind 77 green tests.

**TDD:** `test_reranker_probe_fails_on_a_present_but_corrupt_model` — write a
zero-byte file at the model path, assert the probe returns unavailable with
`reason="runtime"`, and assert `/search` with `rerank:true` returns **503**, not 200.

### R12 · Health gate — circuit breaker

**Requirement.** When the trip condition holds over a 60s window, `rerank` and
`semantic` trip to `unavailable` with `reason="health"`, and recover when the window
clears.

The trip condition is **p95 pipeline latency > 400ms as the primary signal, with
rolling CPU > 85% as a floor** — resolved from open question §7.2. Latency is the
truer measure of the harm we are preventing; CPU catches the case where another
tenant or another process on the box is the cause, which latency alone would blame
on us. Both thresholds are configuration, not constants.

**Why (numeric).** VPS3 is 4 cores with no GPU. Measured cost of reranking is
**112ms → 266ms**. Under concurrency the cross-encoder is the queueing bottleneck,
and an unbounded queue on 4 cores is a total outage rather than a degradation.

**TDD:** `test_rerank_trips_under_synthetic_load_and_recovers` — drive the metric
window directly (injected clock and metric source, no sleeping), assert `rerank`
leaves the effective set, assert `/search` still returns **200 with results**
(degraded, not failed), assert `diag` names the trip, then assert recovery.

⚠️ The "still 200 with results" assertion is the point. A circuit breaker that
turns a slow search into a failed search is worse than the queue.

### R13 · Deterministic evaluation order

Evaluated top-down, first failure wins, so the reported reason is the most
actionable: `deployment` → `tenant` → `runtime` → `health`.

**TDD:** `test_gate_reason_is_the_first_failure_not_the_last` — a capability failing
both `tenant` and `runtime` reports `tenant`.

### R14 · Suppression logging, rate-limited

```json
{"event": "capability_suppressed", "capability": "rerank", "tenant": "acme",
 "requested": true, "gate_failed": "health",
 "detail": "cpu 89% > 85% over 60s"}
```

Cached 60s per `(capability, tenant, gate)` so a tripped breaker cannot produce a
log storm — which on this box would itself be a load source.

**TDD:** `test_suppression_log_is_emitted_once_per_60s_window`.

### R15 · `PipelineKey(tenant_id, pipeline)`

**Requirement.** Every resolution signature takes
`PipelineKey(tenant_id: str, pipeline: str = "default")`. Phase 1 always passes
`"default"`. The `tenant_capability` primary key is `(tenant_id, pipeline, name)`.

🔴 **The field is `pipeline`, NOT `profile`.** `QueryInput.profile` already exists
(`model/context.py:29`) and means something completely different — *"a user segment
RECEIVED from the commerce platform, never computed here"*. Reusing the name would
conflate a shopper segment with a pipeline selector, and the two have opposite
trust properties: a segment is client-supplied data, a pipeline selector is an
entitlement. Caught during planning; renamed before any code was written.

**Why.** Coveo routes per *pipeline* by condition — strictly finer than per-tenant.
Carrying `pipeline` in the key and the schema from day one costs nothing and removes
the migration entirely. In commerce this pays off almost immediately: a **PLP
(category listing) needs different ranking from a search box** — different intent,
different signals — and that is a `pipeline`, not a tenant.

**TDD:** `test_pipeline_is_part_of_the_capability_primary_key` — enabling a
capability for `(acme, "b2b")` leaves `(acme, "default")` unchanged.

### R10 · `tenant_capability` table

```sql
CREATE TABLE tenant_capability (
  tenant_id   TEXT NOT NULL,
  pipeline    TEXT NOT NULL DEFAULT 'default',
  name        TEXT NOT NULL,
  enabled     BOOLEAN NOT NULL DEFAULT false,
  updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_by  TEXT NOT NULL,
  PRIMARY KEY (tenant_id, pipeline, name)
);
CREATE TABLE tenant_privacy_ack (
  tenant_id       TEXT PRIMARY KEY,
  capability      TEXT NOT NULL,
  acknowledged_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  acknowledged_by TEXT NOT NULL
);
```

⚠️ **There is no tenant table today.** Tenant identity comes only from
`api_keys.tenant_id`. This makes "tenant" first-class for the first time, which is
a bigger change than it looks — reuse `fragments.schema.metadata` as
`rules/schema.py` and `registry/schema.py` do, or the `db` fixture leaves the table
uncreated with no error until first query (trap #12).

---

## §4 · Group C — composition

### R16-R19

**R16.** `build_pipeline(key: PipelineKey) -> PipelineRunner` walks the skeleton in
order, and for each slot asks the resolved capability set for a provider.

**R17.** An unfilled slot is **omitted from the stage list**, not filled with a
no-op. A no-op stage appears in `diag.stages` with `ms: 0.0` and reads as "it ran
and did nothing", which is indistinguishable from the silent-failure class this
whole framework exists to eliminate.

**TDD:** `test_disabled_capability_leaves_no_stage_entry_in_diag` — assert the stage
name is **absent** from `diag.stages`, not present-with-zero.

**R18.** `api/deps.py:315-359` shrinks to constructing providers and delegating.
The 45-line docstring holding the ordering rationale moves to the skeleton constant.

**R19.** The three defect-bought orderings are preserved **as comments on the
skeleton constant plus their existing pinning tests**:
`tests/query/test_vector_tried_before_fallback.py` and the synonyms/rules and
page/rules orderings. If a test does not exist for one, it is written before the
move.

⚠️ **The refactor risk is here.** Moving a hardcoded list into a builder can
silently reorder. Mitigation: `test_default_pipeline_matches_the_frozen_order`
asserts the exact stage-name sequence for an all-capabilities-on deployment against
a literal list captured **before** the refactor.

---

## §5 · Group D — degradation contract

### R20 · Disabled → 404, not 501

**Why.** `501 Not Implemented` confirms the software *contains* the feature,
disclosing the codebase and roadmap to an unauthenticated prober. `404` hides its
existence on that deployment. This overrides the draft design, which proposed 501.

### R21 · Enabled-but-unmet → 503

Distinguishing 404 from 503 is correct: 404 says "not here", 503 says "here and
broken", and only the second is an operator's problem.

### R22 · `GET /capabilities` scoped by caller

| Caller | Sees |
|---|---|
| unauthenticated | `401`. Zero data |
| `search` scope | active capability **names** only |
| `admin` scope | full gate resolution, reasons, probe detail |

**TDD:** `test_capabilities_reveals_nothing_to_an_unauthenticated_caller` and
`test_search_scope_sees_names_but_not_gate_reasons`. The second matters: leaking
`"model not found at /opt/models/..."` to a storefront key discloses filesystem
layout.

### R23 · `GET /architecture`

Not a dashboard — a **machine-readable attestation** for procurement and audit.
Contains: code commit, schema migration version, active capability graph, ordered
pipeline topology with the concrete provider per slot, isolation assertions, and
**model provenance** (name, quant format, SHA-256, execution provider).

### R24 · Per-request diag

`diag` gains `capabilities: {"effective": [...], "suppressed": [{...}]}` so a
support question is answered from the response, not from the server.

---

## §6 · Groups E, G, I

### R25 · Core must not import optional

Extend `tests/test_layering.py` with a `CORE` set and an `OPTIONAL` set; any import
from core into optional fails. This is the requirement that makes "pluggable" a
checked property rather than an intention.

⚠️ It will fail immediately: core currently reaches into `rules/` and `experience/`.
That is the actual work — the Stage protocol is the seam, so the fix is that core
holds the slot and never the provider.

### R26 · Every route claimed exactly once

Driven by the app route table. A route claimed by no capability and not marked core
fails the build; a route claimed by two fails. Same technique as the existing
isolation-boundary test, which already forces a decision on every new endpoint.

### R27 · `capability/contract.py` derives from the resolved set

`QUERY_MODES` and `UNSUPPORTED` are currently hand-written, while that module's own
docstring claims *"nothing here is hand-written, which is the entire claim."* After
this change both derive from the resolved set and the claim becomes true.

**TDD:** `test_contract_query_modes_match_the_resolved_capability_set` — turn
`semantic` off, assert `"hybrid"` and `"semantic"` disappear from `QUERY_MODES`.

### R33 · 🔴 Cross-document attribute type conflict

**The bug.** `index/mapping.py:90-97` `_attr_field()` types an attribute by the
Python value of **that document**:

```
doc1: size = 10      → attr_i_size
doc2: size = "10.5"  → attr_s_size     ← same attribute, TWO Solr fields
```

One attribute splits across two fields. The facet shows half the catalogue, a range
filter matches half the documents, and **nothing errors**. On a 400k push this
corrupts quietly.

**Solution.** A per-tenant observed-type ledger. First occurrence of an attribute
records its resolved Solr type; a later document whose value implies a different
type is a **conflict**: the document is accepted, the attribute is projected to the
**first-seen** field with a coercion attempt, and the conflict is recorded and
surfaced (R34). Coercion failure parks the attribute, not the document — losing a
product because one attribute disagreed would be worse.

**TDD:** `test_same_attribute_with_int_then_string_does_not_create_two_fields` —
push both documents, then ask the **live Solr schema** which `attr_*_size` fields
exist and assert exactly one. Asserting on the mapper's return value alone would
pass while Solr held two fields.

### R34 · Schema discovery report

`GET /schema/discovered` — derived from what was actually pushed: attribute →
resolved Solr type, document coverage %, distinct-value count, facet-candidacy score
(reuse `registry/recommend.py`), and **conflicts from R33**. Also lists attributes
present in the canonical document that never reach the index, which
`docs/CAPABILITIES.md` already admits happens with *"the code gives no sign of it."*

This is the answer to "find out schema design using API-based index": push data, and
the system states the schema it inferred and where it disagreed with itself.

### R35-R37 · Testing and evidence

**R35.** `@spec_assertion(capability=..., requirement="R12", assertion="...")`
decorates every functional test. A requirement in this document with no decorated
test fails a coverage check.

**R36.** The suite emits `artifacts/test_evidence.json`: git sha, timestamp, and per
assertion its requirement id, capability, prose statement, status, and **captured
evidence values** — measured latency delta, resulting document order, the actual
Solr query emitted. Not "PASSED", but *what was observed*. Served by R23.

**R37 · The functional test catalogue.** Not endpoint-200 checks. Each of these
passes a naive suite:

| # | Test | The failure it catches |
|---|---|---|
| T1 | **Phantom rerank** — fixture where lexical order is `[A,B,C]` but `C` has a far superior cross-encoder score. Assert `rerank:true` gives `[C,A,B]` **and** `rerank:false` gives `[A,B,C]` | Rerank stage "runs", returns 200, and emits default Solr order |
| T2 | **Disabled capability leaves no trace** — assert stage absent from `diag`, endpoint 404, `/capabilities` omits it. Three assertions, one cause | A no-op stage that looks like it ran |
| T3 | **Cross-tenant rule leakage under identical queries** — same query string, two tenants, assert tenant B's emitted Solr query contains zero boosts from tenant A's rules | Shared stage state or a cache keyed without tenant |
| T4 | **Capability-keyed cache** — same `(tenant, query)` with different effective capabilities must not share a cache entry | Cache poisoning across capability sets |
| T5 | **Fallback honesty** — nonsense query with fallback on: assert `fell_back=true` **and** `max_score == 0.0`, so 207 unrelated results cannot look relevant | Measured on prod: a nonsense query returns 207 results |
| T6 | **Type conflict** (R33) — assert the live Solr schema holds exactly one `attr_*_size` | Silent schema split |
| T7 | **Corrupt model probe** (R11) — zero-byte model file → 503, not 200 | Present-but-broken artifact reads as healthy |
| T8 | **Privacy non-cascade** (R6) — assert the exception **and** that `signals` is still off | A cascade that runs before raising |
| T9 | **Frozen pipeline order** (R19) — exact stage sequence against a pre-refactor literal | A refactor that silently reorders |
| T10 | **Breaker degrades, does not fail** (R12) — 200 with results while `rerank` is tripped | A breaker that converts slow into broken |

⚠️ Every one of these carries an assertion that fails if the test stops
discriminating — the standing rule after trap #9.

---

## §7 · Open questions

1. **`recommend` and `signals`.** Structural recommendations work today without
   behaviour, so `recommend` is declared `requires=()` and
   `recommend_behavioural` arrives later. Confirm that split.
2. ~~**Health gate metric source.**~~ RESOLVED in R12: p95 latency primary, CPU as
   a floor, both configurable. Left here so the reasoning is findable.
3. **`pipeline` selection.** Phase 1 hardcodes `"default"`. When it becomes
   selectable, does it come from the API key, a request field, or a header? A
   request field is tenant-controlled and therefore an entitlement question.
4. **Does `migrate` belong as a capability at all?** It is an offline tool with no
   endpoint. Declaring it costs one row and makes `/architecture` complete.

---

## §8 · Phases and tasks

TDD throughout: test first, against live Postgres and Solr, no mocks.

### Phase 0 · Truth-telling — 0.5 day
| | Task | Proof |
|---|---|---|
| 0.1 | Fix stale `OVERVIEW.md §9` effectivity claim (R40) | Doc matches `test_effectivity.py` |
| 0.2 | Capture the current pipeline stage order as a literal (R19 mitigation) | `test_default_pipeline_matches_the_frozen_order` passes **before** any refactor |

### Phase 1 · Declaration — 1 day
| | Task | Requirements |
|---|---|---|
| 1.1 | `capability/declare.py`, frozen type, in-code registry | R1, R2 |
| 1.2 | Skeleton constant with slots + ordering rationale | R3, R19 |
| 1.3 | Declare the eight capabilities | R8 |
| 1.4 | Graph validation: acyclic, slots exist, endpoints exist | R5, R26 |
| 1.5 | `test_resolution_performs_no_dynamic_lookup` source scan | R2 |

### Phase 2 · Resolution — 1.5 days
| | Task | Requirements |
|---|---|---|
| 2.1 | `tenant_capability` + `tenant_privacy_ack` tables, on `fragments` metadata | R10 |
| 2.2 | Deployment + tenant gates, `PipelineKey` | R9, R10, R15 |
| 2.3 | Runtime probes that **execute** | R11 |
| 2.4 | Health gate + breaker, injected clock and metrics | R12 |
| 2.5 | Evaluation order + suppression logging | R13, R14 |
| 2.6 | Dependency validation, no cascade | R6 |
| 2.7 | Privacy acknowledgement gate | R7 |
| 2.8 | CLI-only write path; revoke web-worker DML on the table | R28 |

### Phase 3 · Composition — 1 day
| | Task | Requirements |
|---|---|---|
| 3.1 | `build_pipeline(key)` from the resolved set | R16, R17 |
| 3.2 | Shrink `deps.py` to an assembler | R18 |
| 3.3 | Slot predicates, `skip_spell` as the first case | R4 |
| 3.4 | Extend `test_layering.py` with CORE/OPTIONAL and fix the violations | R25 |

### Phase 4 · Contract — 0.5 day
| | Task | Requirements |
|---|---|---|
| 4.1 | 404 / 503 routing for disabled and unmet | R20, R21 |
| 4.2 | Scoped `/capabilities` | R22 |
| 4.3 | `/architecture` attestation | R23 |
| 4.4 | `diag.capabilities` | R24 |
| 4.5 | `contract.py` derives from resolution | R27 |

### Phase 5 · Schema correctness — 0.5 day
| | Task | Requirements |
|---|---|---|
| 5.1 | Observed-type ledger, first-seen wins, conflict recorded | R33 |
| 5.2 | `GET /schema/discovered` | R34 |

### Phase 6 · Evidence — included throughout, closed here
| | Task | Requirements |
|---|---|---|
| 6.1 | `@spec_assertion` + requirement-coverage check | R35 |
| 6.2 | `artifacts/test_evidence.json` emitted by the suite | R36 |
| 6.3 | T1-T10 all present and discriminating | R37 |

**Total: 5 days.** P2 requirements (R29-R32, R38, R39) are **out** unless a phase
finishes early.

### After this spec, in order
1. Ingestion resource bounds for the 400k load — embedding batch size and ONNX
   thread caps on 4 cores. The consult is right that this precedes the load.
2. Deploy `master` + 400k corpus to VPS3 via the blue/green sequence.
3. Spec 2: ingestion lanes, deletion semantics, Stream API.
