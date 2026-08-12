# Query Features — Endeca Parity + Differentiators

- **Date:** 2026-08-12
- **Status:** DRAFT — awaiting review
- **Builds on:** `2026-08-11-commerce-search-core-design.md` (core: model/fragments/index/query, 69 tests, Solr 10.0.0)
- **Author:** Ajay Agrawal, with Claude

---

## 0. Stated assumptions

Two questions were left open. Defaulted here; cheap to overrule now.

| # | Assumption | Confidence | Cost if wrong |
|---|---|---|---|
| Q1 | 🔴 The **differentiator track is interleaved from Phase 1**, not deferred. A pure-parity product is a commodity Algolia will undercut. | Medium | High — reordering phases mid-build |
| Q2 | Hybrid ranking uses **application-layer fusion**, not in-Solr | **Decided by measurement** (§3.5) | Low |
| Q3 | ~~The Endeca retail stack is the parity target~~ **REFRAMED 2026-08-12 (Ajay).** The stack is a *migration instrument*, not the product's ranking. We build a configurable sort-clause mechanism, use it to reproduce a customer's existing stack and prove parity at cutover, then move them onto lexical+semantic fusion. See §3.2.1. | **Resolved** | Low |

---

## 1. Purpose

Close the query-feature gap between Endeca and the built core, in phases that each ship
something demonstrable, cutting vertically across all subsystems rather than completing
one at a time.

**Two tracks, deliberately interleaved:**

- **Parity** — what Endeca had. Does not win deals; removes objections. Losing here loses the migration.
- **Differentiator** — what Endeca never had. The reason a retailer picks this over Algolia,
  Coveo, Bloomreach or Constructor, who are chasing the same stranded accounts.

---

## 2. The four parity subsystems

Endeca's query surface, mapped. Everything in §3 was verified against **live Solr 10.0.0**,
not inferred.

| | Subsystem | Endeca capability |
|---|---|---|
| **A** | Query understanding | Match modes, thesaurus, stemming control, spell/DYM, phrase, wildcard, boolean |
| **B** | Relevance ranking | Stacked ranking modules, stratification, search interfaces with per-member weights |
| **C** | Merchandising rules | Boost/bury, featured records, redirects, filter injection, zones, styles, rule priority |
| **D** | Navigation | Precedence rules, implicit/explicit selection, dynamic refinement ranking, dimension search |

*(Endeca also has EQL/analytics — out of scope, different product.)*

---

## 3. Verified mechanism mappings

All results below are from live probes against Solr 10.0.0 / Lucene 10.3.2 on 2026-08-12.

### 3.1 A — Match modes → `mm`

Endeca match modes select *which* records match and have **no effect on ranking**
(sole exception: MatchBoolean, to which Phrase never applies). That clean separation
maps onto edismax's `mm`.

| Endeca | Solr | Verified |
|---|---|---|
| MatchAll (default) | `mm=100%` | ✅ 1 hit |
| MatchAny | `mm=1` | ✅ 3 hits |
| MatchPartial | `mm=2` (tune per "Match At Least") | ✅ 2 hits |
| **MatchAllPartial** *(Oracle's recommended catalog mode)* | Two-pass: `mm=100%`, fall back to `mm=2` on zero results | 🔨 build |

MatchPartialMax and MatchAllAny are deferred — no evidence they are load-bearing.

### 3.2 B — Ranking modules → multi-clause `sort`

Endeca ranks with an **ordered stack of modules where each is a tie-breaker for the
previous**. That is precisely Solr's multi-clause sort. Verified: `sort=score desc,
views_30d_i desc, price_grp_f_default asc` orders correctly with each clause breaking
ties left by the prior.

**The problem is bounded.** Oracle's own guidance: strategies with more than 4–5 modules
rarely produce meaningfully different results, and the documented retail stack is five:
`NTerms → MaxField → Glom → Exact → Static`.

| Module | Solr expression | Verified |
|---|---|---|
| **Nterms** | `sum(if(exists(query({!field f=title_en v='w1'})),1,0), …) desc` | ✅ function query works in sort |
| **Exact** | boost/sort on an unanalysed `title_exact` field match | 🔨 needs a field |
| **Static** | `sort` on any docValues field (price, in-stock, popularity) | ✅ trivially |
| **Phrase** | edismax `pf` / `ps` | 🔨 config |
| **MaxField / Glom** | cross-field vs whole-field match — edismax `tie` parameter | 🔨 needs measurement |
| **Stratify** | ordered `if()` expression producing a stratum ordinal, sorted desc | 🔨 same mechanism |

### 3.2.1 The stack is a migration instrument, not our ranking

Endeca's module stack is a hand-tuned, deterministic tie-breaker chain from a pre-ML era.
Reproducing it *as the product's ranking* would ship a replica of a dead product and inherit
a decade of someone else's tuning debt. It is not what we sell.

**What we build:** a generic, configurable sort-clause mechanism — useful regardless of Endeca.

**What we use it for:** loading a customer's existing module stack, reproducing their current
result order, and proving parity at cutover with Quepid/RRE. Parity is the **baseline we beat**,
not the destination.

**What the product actually ranks on:** lexical + semantic fusion now (§3.5); learned ranking
once traffic exists (~10k conversions/tenant before LTR beats hand-tuned boosts).

**But the stack decomposes — some modules encode signals still worth having:**

| Module | Still relevant? | Why |
|---|---|---|
| **Nterms** | ✅ **Yes** | Lucene removed `coord()` when BM25 became default, so a doc matching 2 of 3 terms is not inherently penalised. Nterms is a genuine signal BM25 lacks — and the reason `mm` matters. |
| **Static** | ✅ **Yes** | Business signals: popularity, margin, in-stock. Every modern system has this. |
| **Exact / Phrase** | 🟡 Native | edismax `pf` / `ps` already cover it. |
| **MaxField / Glom** | 🟡 Native | Cross-field vs whole-field — edismax `tie`. |
| **Proximity / Wfreq / Freq** | ❌ Obsolete | Superseded by BM25 and semantic similarity. |

**Commercial consequence:** the pitch is not "we reproduce Endeca exactly" — that sells a museum
piece. It is "we prove we match your current results, then show you measurably better ones on
your own catalog." That is what the relevance-evaluation harness is for.

**Stratify semantics to preserve:** *k* EQL expressions produce *k+1* strata; a record lands
in the **first** stratum it matches (so boosting beats burying); the unmatched stratum ranks
last unless `*` places it elsewhere.

### 3.3 C — Merchandising rules

**Critical structural finding:** Endeca promoted records are returned as a **supplemental
result set**, not an inline reorder — "a supplemental set of results returned in addition to
the regular query results." This maps directly onto the `layout` slot contract already built
in `PresentStage`: the main grid is the regular result; promoted records occupy their own slot.

| Endeca | Solr | Verified |
|---|---|---|
| Featured records / pin | `QueryElevationComponent` + `elevateIds` | ✅ **after wiring** |
| Bury / exclude | `excludeIds` | ✅ doc removed |
| Boost / bury by query | additional `sort` clause or `bq` | ✅ mechanism proven |
| Redirect | short-circuit in the query pipeline, before retrieval | 🔨 build |
| Filter injection | append to `RetrievalPlan.filters` | ✅ contract exists |

🔴 **`elevateIds` and `forceElevation` silently do nothing** unless `QueryElevationComponent`
is declared *and* attached to the handler's `last-components`. Before wiring, an elevated doc
did not appear at all. Fixed in commit `aeef4ee`.

**Rule triggers** (all four confirmed load-bearing by Ajay): query string, navigation/dimension
state, date/campaign window, user segment. **Volume: 1k–5k active rules.**

That combination means matching is a **condition engine, not a lookup**, and needs two stages:
a cheap pre-filter indexing rules by trigger (query term, category) to produce candidates,
then full condition evaluation on survivors only. Naive evaluation of 5k rules per query
would consume the latency budget.

### 3.4 D — Navigation and precedence

**Precedence rules** suppress refinements until a condition is met — hide `City` until a
`State` is chosen. Defined as *trigger dimension value → target dimension*.

**Implicit selection is the hard part, and it is computable.** Endeca: if all Champagnes are
from France, selecting `WineType=Champagne` *implicitly* selects `Region=France`, and implicit
values trigger precedence rules exactly like explicit ones.

✅ **Verified mechanism: a dimension value is implicitly selected when its facet count equals
`numFound`.** Filtering `color=red` returned `numFound=2` with facet `Nike: 2` — Nike is
implicitly selected. This makes precedence rules implementable with one faceted query.

| Endeca | Solr | Status |
|---|---|---|
| Implicit selection | `facet count == numFound` | ✅ verified |
| Precedence rules | facet-visibility policy over implicit + explicit state | 🔨 ours to build |
| Dynamic refinement ranking (`Nrc`) | `json.facet` sort + our own ordering | 🔨 build |
| **Dimension search** (`D`/`Dx`) | 🔴 **no Solr primitive** | 🔨 separate attribute-value index |

### 3.5 Hybrid ranking — decided by measurement

🔴 **`rq={!rerank}` and an explicit `sort` are mutually exclusive: the rerank wins and the
sort is silently discarded.** Verified: `sort=views asc` alone → `A,C,B`; with rerank → `B,C,A`,
identical to `sort=score desc` + rerank.

This collides head-on with §3.2: adopting the Endeca sort stack would silently disable the
semantic reranking built in the core, and vice versa. It fails **quietly** — no error, just
wrong order.

**`vectorSimilarity()` in `sort` is not the escape hatch.** It works in `fl` (returned
cosine 1.0 and 0.5 correctly) but returns **HTTP 500 inside `sort`**.

**Decision: application-layer fusion.** Run the lexical query (carrying the Endeca sort stack)
and the vector kNN query separately; merge in the query service.

- The sort stack survives → ranking parity is achievable
- Facets come from the lexical branch → counts stay correct
- `RetrievalPlan.fusion` already declares `mode: Literal["weighted", "rrf"]` — the contract
  anticipated this
- Cost: one extra Solr round trip, affordable at measured p95 ~5–16 ms

---

## 4. Phase structure

Each phase cuts across both tracks and ships something demonstrable. **Not siloed.**

### Phase 1 — Match, rank, and embeddings
| Parity | Differentiator |
|---|---|
| Match modes via `mm`; MatchAllPartial two-pass fallback | **Enrichment Orchestrator + text embeddings** |
| Configurable sort-clause mechanism (Nterms, Exact, Static) — parity instrument, not the product ranking | Vectors actually populated for the first time |
| Quepid/RRE judged set to *measure* parity, not argue it | |

**Why enrichment is in Phase 1:** the retrieval half of semantic search is already built and
tested, but `src/csearch/enrich/` does not exist, so nothing computes vectors. Without it the
entire differentiator track is dead and the product is pure parity.

**Exit criterion:** nDCG@10 measured against a judged set, with the ranking stack configurable.

### Phase 2 — Merchandiser control
| Parity | Differentiator |
|---|---|
| Rule store (Postgres), two-stage condition engine | Hybrid ranking via app-layer fusion |
| Pin, bury, redirect, filter injection | RRF vs weighted, measured |
| Managed synonyms / thesaurus | |

**Exit criterion:** a merchandiser can pin a product for a query through an API and see it
in the `layout` response with the rule recorded in `diag`.

### Phase 3 — Guided navigation
| Parity | Differentiator |
|---|---|
| Implicit selection, precedence rules | Cross-lingual ES→EN retrieval |
| Dynamic refinement ranking | Solr 10 scalar quantization |
| Rules triggering on navigation state | |

### Phase 4 — Depth
| Parity | Differentiator |
|---|---|
| Zones, styles, rule priority | Voice input |
| Spell / DYM | Image search |
| Dimension search index | LTR (needs traffic) |

---

## 5. Architectural additions required

The core has no surface for rules or ranking. Both need contract extensions.

**`RetrievalPlan` gains:**
```python
    sort_stack: list[SortClause] = Field(default_factory=list)   # the Endeca module stack
    elevate_ids: list[str] = Field(default_factory=list)         # pins
    exclude_ids: list[str] = Field(default_factory=list)         # buries
    boosts: list[Boost] = Field(default_factory=list)            # additive/multiplicative
    match_mode: Literal["all","any","partial","all_partial"] = "all"
```

**New module `src/csearch/rules/`** — owns the rule store and condition engine, knows nothing
about Solr. A rule is a `(QueryContext) -> QueryContext` transformation of `ctx.plan`, which is
the same shape every pipeline stage already has. **Rules are therefore engine-agnostic and
survive an engine swap — something Querqy could never offer.**

**New module `src/csearch/nav/`** — implicit-selection computation and the precedence policy engine.

**Merchandising fields must actually be indexed.** `CPD.Merchandising` (`badges`,
`manual_boost`, `pinned_for_queries`, `buried_for_queries`, `exclude_from_search`) is modelled
but the mapper never writes it and the schema has no fields for it — currently dead data.

---

## 6. Why not Querqy

Spike S1 established `querqy-solr`'s newest release is `5.9.lucene980.0` (Feb 2025), targeting
Solr 9.8.0, while `querqy-lucene` reached `5.12.lucene1040.0` in July 2026. The core engine
tracks Lucene; **the Solr integration has not shipped in ~18 months.** Building the merchandising
layer on it would mean depending on an integration that has stopped moving — and it would put
rules inside the engine, where they die on an engine change.

---

## 7. Testing approach

TDD throughout, against live Postgres and Solr — consistent with the core, which found ~14
defects this way and where no mocks are used.

- **Parity is measured, not asserted.** Quepid judged sets plus RRE regression in CI. Ranking
  changes must move nDCG@10, or they are not changes worth making.
- **Every rule type gets a live test**: pin survives reranking; bury removes; redirect
  short-circuits before retrieval; filter injection narrows.
- **Precedence rules get an implicit-selection test** built from real facet counts.
- **The sort/rerank conflict gets a regression test** so nobody reintroduces `rq` alongside a
  sort stack.

---

## 8. Open questions

1. ~~Q3~~ **Resolved** — reframed as a migration instrument (§3.2.1). Still useful to know which stack your deployments ran, to seed realistic parity fixtures.
2. **Q1** — do Endeca buyers actually want the differentiator track, or "exactly what we had, but supported"?
3. Does dimension search matter enough to build a second index, or is autocomplete sufficient?
4. Rule priority: Endeca has explicit rule ordering. Is one winner-takes-all, or do effects compose?
