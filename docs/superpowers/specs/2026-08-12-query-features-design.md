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
| **MatchAllPartial** *(Oracle's recommended catalog mode)* | Two-pass: `mm=100%`, fall back to `mm=1` on zero results | ✅ built, §3.8 |

MatchPartialMax and MatchAllAny are deferred — no evidence they are load-bearing.

🟢 **MatchAll was the wrong default, and was replaced on 2026-08-12.** Measured in §3.9:
`match_mode="all"` returned zero documents for **133 of 191** real shopper queries. Oracle
recommends MatchAllPartial as the catalogue mode for exactly this reason, and that is now the
default on `QueryInput` and `SearchRequest`. `RetrievalPlan` deliberately keeps `all`: the engine
contract stays policy-free and `RetrieveStage` always sets the mode explicitly. Pinned by
`tests/query/test_match_mode_default.py`. Decision recorded at §8 question 5.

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

**Implemented 2026-08-12** in `src/csearch/query/fusion.py` (`fuse()`), both modes, 8 unit tests.

🔴 **RRF vs weighted is NOT yet decided, because the measurement cannot decide it.** Measured over
the seed judged set (2 queries, 4 documents):

| Configuration | mean nDCG@10 |
|---|---|
| lexical only | 1.000 |
| vector only | 1.000 |
| fusion, RRF | 1.000 |
| fusion, weighted | 1.000 |

All four are perfect, so the harness has **zero discriminating power** here — every arrangement
puts the right answer first because there is nowhere else for it to go. Picking RRF on this
evidence would be picking on preference and calling it data.

**What the unit tests do establish** (and what should drive the default until a real judged set
exists): weighted fusion adds raw scores from two different scales — lexical scores are unbounded,
cosine is 0–1 — so the branch with the larger scale dominates, and that scale shifts with the
corpus. RRF ranks instead of scores and is immune to this. That is an argument from mechanism, not
from measurement, and it is labelled as such.

🟢 **Wired 2026-08-12.** `RetrieveStage` now runs two branches whenever the request carries
`input.query_vector`: a lexical plan carrying the sort stack, filters and merchandising intent,
and a vector plan carrying the kNN strategy and the same filters and merchandising intent. Neither
branch ever holds both a vector and a sort stack — asserted directly by
`test_neither_branch_carries_both_a_vector_and_a_sort_stack`.

`SortRerankConflictError` is **deliberately still raised** by `SolrAdapter._params_for`. The
single-query combination remains genuinely unsafe, so the adapter must keep refusing it; the
pipeline simply never constructs it. Removing the guard because the caller above happens to behave
would leave the trap armed for the next caller.

**Default fusion mode changed to `rrf`.** Weighted adds raw scores from incomparable scales, and
the winning branch then depends on corpus-dependent score magnitudes — a failure that surfaces in
production and not in tests. Mechanism argument, not measurement; the judged set still cannot tell
the two apart.

### 3.6 Cross-lingual baseline — the e5 prefix question, settled

Measured 2026-08-12 with `tools/eval_crosslingual.py`: 10 Spanish queries against 10 English
product titles, `intfloat/multilingual-e5-small` under ONNX Runtime.

| Setting | Recall@1 | MRR |
|---|---|---|
| WITH `query:` / `passage:` prefixes | 0.80 | **0.900** |
| WITHOUT prefixes | 0.80 | 0.883 |

**The claimed penalty does not reproduce.** Two LLM consults asserted a 20–25% NDCG loss for
omitting the prefixes; the measured MRR gap is **0.017** and Recall@1 is identical. That is
inside this harness's own stated noise floor (<0.1), so the honest reading is *no measurable
difference on this set* — not "prefixes confirmed" and not "prefixes are pointless".

**Decision: keep the prefixes.** They cost nothing at inference, they match the model card, and
the evidence is too thin to justify departing from published guidance. `TextEmbedder` is
unchanged.

⚠️ **Do not cite these numbers as a validated cross-lingual score.** 10 queries over 10
products is a smoke test: the corpus is so small that a wrong answer needs only one distractor.
Re-run against a real judged set before any claim about production recall.

### 3.5.1 🔴 A vector-only plan was not doing vector search

Found 2026-08-12 on the 4,998-product corpus. `SolrAdapter` always expressed a kNN strategy as a
**reranker**. A reranker only reorders the first `reRankDocs` of whatever `q` returned — and with
no lexical strategy, `q` is `*:*`, an arbitrary slice of the index in index order.

Measured, query `"bathroom fan"`:

| | top results |
|---|---|
| kNN as reranker over `*:*` | *The Skyrim Library*, *sword frog belt*, *pocket knife* |
| kNN as the main query | three bathroom fans |

Vector-only nDCG@10 was **0.009**. It was completely invisible on the 40-product corpus, because
40 < `reRankDocs=50`: `*:*` returned the entire index and the rerank ordered all of it correctly.

**Fixed:** with a lexical strategy the kNN stays a reranker (the lexical query must keep defining
the facet domain); without one, the kNN becomes `q`. Both paths are asserted in
`tests/index/test_solr_adapter.py`.

### 3.6.1 Scalar quantization — 🔴 BLOCKED on Solr 10.0.0

Phase 3 lists "Solr 10 scalar quantization" as a differentiator. **It cannot be enabled from the
schema on this build.** Evidence, not inference:

- `Lucene99HnswScalarQuantizedVectorsFormat` and `Lucene99ScalarQuantizedVectorsFormat` **do ship**
  inside `lucene-core-10.0.0.jar`.
- `org.apache.solr.schema.DenseVectorField` in `solr-core-10.0.0.jar` contains **no reference to
  any ScalarQuantized class**. Its only `knnAlgorithm` constants are `HNSW_ALGORITHM` and
  `CAGRA_HNSW_ALGORITHM`; it builds `Lucene99HnswVectorsFormat`, the unquantized one.
- Probed empirically with a throwaway configset carrying
  `vectorQuantization="int8"`: collection CREATE failed with
  `schema fieldtype knn_q_probe(org.apache.solr.schema.DenseVectorField) invalid arguments:
  {vectorQuantization=int8, ...}`.

🟢 **Useful side finding: Solr rejects unknown DenseVectorField attributes loudly.** Unlike a
malformed schema — which Solr answers with `status: 0` while quietly keeping the last good version
— a bad vector attribute fails core creation outright. So this particular knob cannot be "set" by
accident and silently do nothing.

**Baseline preserved for whenever this is unblocked** (`tools/eval_crosslingual.py`, unquantized
FLOAT32): Recall@1 = 0.80, MRR = 0.900. Any future quantized run must be compared against exactly
these numbers, or the recall cost is unknown.

**Path forward, not taken here:** `vectorEncoding="BYTE"` exists, but it is not automatic
quantization — it requires the *client* to quantize embeddings to int8 before indexing and to
handle the recall loss itself. That is a real project with its own measurement, not a schema flag.

### 3.7.0 🔴 RETRACTION — measured against HUMAN judgements, 2026-08-12

**The differentiator claim in §3.7.1 below is withdrawn.** It was measured against a judged set
*we authored ourselves*, and it flattered the feature it was testing.

Re-measured on **4,998 real Amazon products, 191 queries, 5,482 human relevance judgements**
(ESCI, Apache-2.0, `tools/load_esci.py`), ingested through the real feed service:

| Configuration | authored set (40 products) | **human judgements (4,998)** |
|---|---|---|
| lexical only | 0.689 | **0.527** |
| vector only | 0.895 | **0.492** |
| **fusion RRF** | 0.899 | **0.537** |
| fusion weighted | 0.899 | 0.535 |

**What changed, and why:**

1. 🔴 **Vector does NOT beat lexical. It loses by 0.035.** The authored set said +0.206. That set
   was written with deliberate vocabulary mismatches (`"sneakers"` against titles containing only
   "shoe"), which is precisely what embeddings are good at — so it was an exam written around the
   candidate. Real shopper queries are mostly literal product language, where lexical is strong.
2. 🟢 **Fusion is now the best configuration, and for the first time it is earning it** — +0.010
   over lexical. Small, but consistent with the mechanism: the two branches fail on different
   queries, so combining them helps even when neither dominates.
3. 🔴 **RRF vs weighted is STILL undecided**: 0.537 vs 0.535, a 0.002 gap. Three judged sets have
   now failed to separate them. The `rrf` default continues to rest on the scale-invariance
   argument, not on evidence.

**The general lesson, which cost this project two wrong conclusions:** a judged set written by the
same person who wrote the system measures the author's idea of relevance. Human judgements from an
independent source are not a nicety.

### 3.7.1 A judged set that actually discriminates — 2026-08-12

The seed set (2 queries, 4 products) scored **1.000 for every configuration**, so it could not
separate a good system from a bad one. `tools/judged_set.py` replaces it with 15 queries over 40
products built around near misses, vocabulary mismatches and lexical traps. Run with
`tools/eval_configs.py`:

| Configuration | mean nDCG@10 |
|---|---|
| lexical only | 0.689 |
| vector only | 0.895 |
| **fusion RRF** | **0.899** |
| fusion weighted | 0.899 |

**Spread (best − worst) = 0.210.** The set now discriminates, so the ordering above means something.

**Three findings, stated plainly:**

1. 🟢 **The differentiator track is real and measured.** Vector beats lexical by **+0.206** nDCG@10.
   The clearest cases are vocabulary mismatches, where lexical scores exactly zero because the
   query words appear in no title: `"sneakers"` → lexical 0.000, vector **0.904**;
   `"home gym equipment"` → lexical 0.000, vector 0.474.
2. 🟡 **Fusion barely beats vector-only: +0.004.** That is well inside noise on 15 queries. On this
   corpus, hybrid retrieval is not yet earning its extra Solr round trip — it is justified by the
   lexical branch owning facets and the sort stack, not by relevance. Do not claim fusion improves
   ranking without a bigger set.
3. 🔴 **RRF vs weighted is STILL undecided** — both 0.899, on a set that separates other
   configurations by 0.21. The `rrf` default stands on the mechanism argument (incomparable score
   scales), not on this measurement.

⚠️ Judgements are **authored, not observed**. Good for catching regressions and for ranking two
candidates; not a production recall claim.

### 3.7 Parity baseline — nDCG@10 harness, 2026-08-12

`tools/eval_ndcg.py` exists and runs against live Solr. Seed judged set, 2 queries over a
4-document corpus: **mean nDCG@10 = 1.000**.

🔴 **This number means "the harness works", not "the ranking is good."** With 4 documents and 2
queries the correct answer had nowhere else to go, and a retrieved-but-unjudged document scores
zero gain — the harness cannot distinguish *irrelevant* from *nobody judged it*. It is a floor for
regression detection, not a parity claim. **Phase 1's exit criterion is not truly met until this
runs against a real judged set.**

### 3.8 Match modes and the sort stack — implemented 2026-08-12

Endeca match modes map to edismax `mm`: `all` → `100%`, `any` → `1`, `partial` → `2<-1`.
Solr's default is OR, so **omitting `mm` silently gives MatchAny for every mode** — a test fixture
whose terms don't overlap will pass under both modes and prove nothing.

`all_partial` is not a Solr mode. It is two passes (`all`, then `any` only if the first returned
zero), implemented in `RetrieveStage` rather than the adapter so the second round trip stays
visible in `diag.stages`, and recorded as `diag.notes["match_fallback"]`.

**The §3.5 conflict is now refused, not handled.** `SolrAdapter._params_for` raises
`SortRerankConflictError` when a plan carries both a `sort_stack` and a kNN vector, because Solr
answers 200 with the sort silently discarded. This is deliberately a hard failure until
application-layer fusion lands in Phase 2.

✅ `nterms_i` is now populated by `mapping._term_count` — a document-side approximation of Endeca's
per-query matched-term count, which Solr cannot sort on without a custom value source. Approximate
and documented as such, rather than the previous state where the field was indexed, mapped, and
silently zero for every document.

### 3.9 Recall@K — the gate for reranking, 2026-08-12

`tools/eval_recall.py`. Measured against the same 4,998 products and 5,482 human judgements as
§3.7.0, driving `SolrAdapter` directly.

**Why a second metric.** nDCG@10 answers *"is the order good"*. It cannot answer *"is the right
answer present at all"*, and only the second question gates a cross-encoder reranker: a reranker
reorders the candidates retrieval already found and cannot conjure one the pool never contained.
Building a reranker on a pool that lacks the answer measures as a null result and teaches nothing.

Verified precondition: all 4,998 distinct judged documents are in the index, so recall of 1.0 is
reachable. A recall number computed against judgements whose documents were never indexed is
bounded below 1 for reasons unrelated to retrieval.

| recall@K, grade ≥ 2 | @10 | @24 | @50 | @100 | @200 |
|---|---|---|---|---|---|
| lexical `all` | 0.103 | 0.124 | **0.133** | 0.136 | 0.138 |
| lexical `all_partial` | 0.272 | 0.401 | 0.494 | 0.558 | 0.589 |
| lexical `any` | 0.320 | 0.493 | 0.613 | 0.686 | 0.721 |
| vector | 0.316 | 0.451 | 0.575 | 0.644 | 0.704 |
| **fusion RRF** | **0.342** | **0.510** | **0.645** | **0.715** | **0.756** |

#### 🔴 The default match mode returns nothing for 70% of real queries

**`match_mode="all"` returns ZERO documents for 133 of 191 queries.** This is the default on both
`QueryInput` and `RetrievalPlan`, so it is what ships.

| | zero-result queries |
|---|---|
| `all` (**the default**) | **133 / 191 (70%)** |
| `all_partial` | 5 / 191 |
| `any` | 5 / 191 |
| fusion RRF | 0 / 191 |

`# 2 pencils not sharpened` → `all` 0 hits, `any` 1,294. `!awnmower tires without rims` → 0 / 261.

This is trap #6 (`mm` vs boolean operators) in a second form. There it broke synonyms; here it is
the plain default on ordinary multi-word queries — `mm=100%` requires every term to appear in a
title, which long natural-language queries never satisfy.

**Scoped honestly.** ESCI queries are long: mean 6.2 words, only 10% are ≤3 words, and real
commerce traffic skews far shorter. Split by length: **74% zero for >3 words, 35% for ≤3 words.**
The magnitude is inflated relative to typical traffic; the direction is not.

**`all_partial` is not simply the best of both.** At 0.494 recall@50 it is *worse than plain `any`*
(0.613): when the strict first pass succeeds it returns a narrow set, so the fallback never fires.

#### The reranker verdict — pool depth 50

Average recall understates reranker headroom: each query has ~17 relevant documents, but a 24-row
page needs the *best* one at position 1, not all 17. The gating question is whether the pool
contains anything worth promoting.

| ≥1 Exact (grade 3) in top-K, fusion RRF | @10 | @24 | @50 | @100 | @200 |
|---|---|---|---|---|---|
| fraction of queries | 0.796 | 0.822 | **0.848** | 0.859 | 0.880 |

🟢 **Build the reranker, at pool depth 50.** 84.8% of queries already have an Exact document inside
the top 50 — five in six have something to promote.

🟡 **Its value is reordering, not widening.** 79.6% of queries already have an Exact in the top 10;
widening 10 → 50 gains only **+5.2pp**. Pool depth is not the bottleneck.

🔴 **Do not retrieve deeper than 50.** Depth 200 adds +3.2pp for 4× the cross-encoder inference —
and cross-encoder cost is linear in pool size.

**Corroboration, on a metric independent of nDCG:** fusion RRF wins at every depth and both
relevance thresholds, and vector alone loses to lexical `any` at every depth (0.575 vs 0.613) —
both consistent with §3.7.0. Vector's distinct contribution is coverage: **0 zero-result queries
against lexical's 5**.

⚠️ **The corpus IS the judged set** — 4,998 products, 4,998 distinct judged documents, so every
indexed document was judged for some query. Production catalogues are mostly irrelevant to any
given query, so real recall will be lower. This ranks configurations against each other; it is not
a production recall claim.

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

### 4.1 Delivery status, 2026-08-12

| Phase | State |
|---|---|
| **1a** — enrichment orchestrator, text embeddings | ✅ delivered |
| **1b** — match modes, sort stack, nDCG harness | ✅ delivered |
| **2** — rule store, condition engine, pins/buries/redirect, fusion | ✅ delivered; exit criterion proven on real Postgres + Solr |
| **3** — guided navigation | ✅ delivered, **except scalar quantization** (§3.6.1, blocked by Solr 10) |
| **4** — depth | ⛔ not started; three items below cannot honestly be built yet |

**Phase 4 items that must NOT be faked**, and why — recorded so nobody rediscovers this:

- **LTR** — the spec itself says "needs traffic". A learning-to-rank model trained on no clicks is
  a model of nothing. Blocked until real interaction logs exist, and a synthetic click log would
  produce a validated-looking model that is pure noise.
- **Voice input** — needs ASR. That is an external service and a latency/privacy decision, not a
  search feature. Nothing in this repo is blocking it; it simply has not been chosen.
- **Image search** — `image_vector` (`knn_384`) already exists in the schema and the enrichment
  orchestrator takes new nodes without modification, so this is **wiring plus a model**, not new
  architecture. It needs an image embedding model in the same 384-dim space and real product
  images. Note e5-small is text-only: a CLIP-class model produces a *different* space, so
  `image_vector` cannot be compared against `text_vector` without a shared encoder.

**Buildable Phase 4 items** that are simply not done: zones and styles, rule-priority composition
beyond §8 Q4's first-cut answer, spell/DYM, and the dimension search index (§8 Q3 asks whether that
is worth a second index at all — answer it before building it).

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
2. **Q1 — STILL OPEN, and it is a product question, not an engineering one.** Do Endeca buyers actually want the differentiator track, or "exactly what we had, but supported"? Nothing in this repo can answer it. ⚠️ This entry previously cited §3.7.1's "+0.206 nDCG@10" as evidence for the differentiator. **That number is retracted (§3.7.0)** — on human judgements vector *loses* to lexical by 0.035. What survives is narrower and should be argued as such: fusion beats lexical by +0.010, and the vector branch returns results for every query where lexical returns none (§3.9: 0 zero-result queries against 5). The differentiator's measured value today is **coverage, not ranking**.
3. ~~**Dimension search: second index or autocomplete?**~~ **ANSWERED 2026-08-12 — autocomplete over the existing index. Do not build a second index.**

   Measured on the existing collection via `SolrAdapter.terms()`: **106 terms returned with a
   mean of 0.9 ms** over 20 runs, and a prefix lookup for `"sh"` correctly returned
   `sheet, shirt, shoe`. The index we already maintain answers dimension lookups directly.

   ⚠️ **Limits of that measurement, stated:** 40 documents and 106 terms. At real catalogue scale
   the terms endpoint returns far more and 0.9 ms will not hold. The scaling answer is
   `facet.prefix` on the dimension fields — which still needs **no second index**. So the burden
   of proof sits with anyone proposing one: a second index costs a second write path, a second
   thing to fall behind, and a second thing to reindex.
4. ~~**Rule priority: winner-takes-all or compose?**~~ **ANSWERED 2026-08-12 — compose, with scoped exclusivity.**

   | Behaviour | Rule |
   |---|---|
   | Default | Effects **compose** in priority order. Two pins both apply. |
   | `exclusive=True` + `group` | Closes that group: no lower-priority rule in the same group applies. This is how a merchandiser gets exactly one banner in a zone. |
   | `exclusive=True`, no `group` | Degrades to normal composition. Exclusivity needs something to be exclusive *within*; silently blocking everything would be a trap. |
   | `redirect` | Short-circuits **everything**, group or not — no page will be rendered, so further work is invisible. |

   Exclusivity is deliberately scoped to the group so a winning banner rule cannot silently cancel
   an unrelated pin. Implemented in `RuleEngine.apply`, covered by `tests/rules/test_priority.py`.
5. ~~**What should the default `match_mode` be?**~~ **ANSWERED 2026-08-12 — `all_partial`.**

   Changed on `QueryInput` and `SearchRequest`; `RetrievalPlan` keeps `all`, because the engine
   contract must stay policy-free and `RetrieveStage` always sets the mode explicitly. Pinned by
   `tests/query/test_match_mode_default.py`. Chosen over `any` despite `any` scoring 0.119 higher
   on recall@50: `all_partial` is Oracle's recommended catalogue mode and preserves MatchAll
   semantics, and this product is a migration instrument (§3.2.1). Trading parity semantics for a
   recall number would trade away the thing being sold. The original framing follows.

   🔴 **Was open —** Measured in §3.9: the current
   default `all` returns **zero documents for 133 of 191** real shopper queries. Three candidates:

   | Default | recall@50 | zero-result queries | Character |
   |---|---|---|---|
   | `all` *(today)* | 0.133 | 133 / 191 | Precise, and usually empty |
   | `all_partial` | 0.494 | 5 / 191 | Oracle's recommended catalog mode; strict when strict works |
   | `any` | 0.613 | 5 / 191 | Best recall, weakest precision |

   Not merely an engineering choice: `all_partial` preserves Endeca parity semantics (it *is* the
   parity mode), while `any` scores better on this judged set. **Parity and relevance disagree
   here**, which is exactly the tension §3.2.1 says the migration instrument exists to surface.
   Blocked on a product decision, not on code — the two-pass mechanism is already built (§3.8).
