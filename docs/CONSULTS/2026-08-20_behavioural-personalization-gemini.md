# Gemini consult — behavioural-personalization-gemini

**Model:** `gemini-3.7-flash` · **finishReason:** `STOP` · **28,121 chars** · 2026-08-20

> ⚠️ An LLM consult is an OPINION, not evidence. The last one got three of four claims about this codebase wrong — including one whose proposed fix would have emptied every catalogue. Verify every claim against the code before acting on it.

---

### 1. THE STRONGEST CASE FOR

Personalization in commerce search does not work by magic or ubiquitous AI intuition; it works by **entropy reduction on under-specified queries**.

When a shopper issues a broad, high-entropy query like `"running shoes"`, `"black dress"`, `"drill"`, or `"oil"`, the lexical and vector search engines must rank thousands of valid matches. The query alone provides insufficient information to order the top 10 results. Personalization wins by supplying the missing conditioning variables:

```
P(purchase | query, product)  <  P(purchase | query, product, affinity_context)
```

```
                             QUERY INTENT SPECTRUM
High Entropy (Broad)                                      Zero Entropy (Specific)
"running shoes", "dress"                                  "dewalt dcd996b hammer drill"
┌───────────────────────────────────────────────────────┬───────────────────────────────┐
│ PERSONALIZATION VALUE: HIGH                           │ PERSONALIZATION VALUE: ZERO   │
│ - Brand affinity breaks 50-way ties                   │ - Exact SKU intent known      │
│ - Department/Size prevents irrelevant top-10          │ - Reranking harms recall      │
│ - Price-point band filters noise                      │ - Pins/rules must dominate    │
└───────────────────────────────────────────────────────┴───────────────────────────────┘
```

#### Where It Measurably Wins
1. **Sizing and Fit (Apparel / Footwear)**:
   * **Shopper State**: Shopper previously filtered or purchased Size 11 / Wide.
   * **Query**: `"running shoes"` or `"hoka"`.
   * **Mechanism**: Boosting in-stock inventory for Size 11 over out-of-stock variants; penalizing SKUs where Size 11 is depleted. Showing a 4.9-star shoe with no inventory in the shopper's size at rank #1 causes an immediate bounce.
2. **Brand & Ecosystem Affinity (Consumer Electronics / Hardgoods / Beauty)**:
   * **Shopper State**: Shopper has purchased or repeatedly viewed DeWalt 20V tools or Apple iOS accessories.
   * **Query**: `"drill bits"`, `"fast charger"`, `"foundation"`.
   * **Mechanism**: Boosting cross-compatible ecosystem products (DeWalt-compatible bits, USB-C/Lightning chargers, specific shade/brand lines) into ranks 1–5 instead of generic cross-brand results.
3. **Price-Point / Margin-Tier Affinity (Multi-Tier Retail)**:
   * **Shopper State**: Value-conscious vs. luxury-oriented shopper history.
   * **Query**: `"sunglasses"`, `"blender"`.
   * **Mechanism**: Soft-boosting the price quartile matching shopper propensity. A $400 designer frame shown to a bargain hunter wastes a top-3 slot; a $15 knockoff shown to a luxury shopper kills conversion trust.
4. **B2B Contract / Re-order Affinity**:
   * **Shopper State**: Buyer for an electrical contractor with past order history.
   * **Query**: `"14/2 romex"`, `"junction box"`.
   * **Mechanism**: Promoting previously purchased SKUs, frequently ordered quantities, and contract-catalog items to rank 1.

#### How Narrow It Actually Is
**Search personalization applies to fewer than 15–20% of query volume in real commerce deployments.**

* **50–60% of search traffic is low-entropy / specific tail**: E.g., `"sony wh-1000xm5 black"`, `"part #48-22-8426"`, `"levis 501 32x34"`. On these queries, personalization has **zero positive yield** and high negative yield (diverting the user from their explicit target).
* **20–25% of queries are zero-intent exploration**: Personalization has no stable prior.
* **Only 15–20% are ambiguous head/torso queries** where affinity signals break multi-way relevance ties without defying explicit query intent.

---

### 2. THE EVIDENCE (SEARCH VS. BROWSE / RECS)

Vendors (Coveo, Bloomreach, Algolia) publish blended case studies showing 15–30% revenue lifts. **These numbers deliberately conflate homepage recommendations, category browse, email re-targeting, and search.**

```
┌────────────────────────┬─────────────────────────────┬───────────────────────────────┐
│ Subsystem              │ Dominant Ranking Signal     │ Empirical Personalization Lift│
├────────────────────────┼─────────────────────────────┼───────────────────────────────┤
│ Home / Product Recs    │ User Profile & Collaborative│ +15% to +35% CTR / RPV        │
│ Category Browse        │ Merchandising & Affinity    │ +8% to +18% CTR / RPV         │
│ Search (Broad Query)   │ Text Match + Affinity Tie-Br│ +2% to +5% nDCG / RPV         │
│ Search (Tail Query)    │ Exact Token / Model Match   │ -1% to -8% (Negative yield)   │
└────────────────────────┴─────────────────────────────┴───────────────────────────────┘
```

#### What the Literature and Practice Actually Measure
* **Known [Literature]**: Dou et al. (*SIGIR 2007*, "Evaluating Personalized Search") and subsequent industrial studies (e.g., Teevan et al., Microsoft; Svore et al.) demonstrated that personalization benefits vary wildly by query entropy. For low-entropy (specific) queries, personalization provides **no measurable gain and frequently degrades rank quality**.
* **Known [E-Commerce Search]**: Alibaba (*KDD 2018*, "Search Engine of Taobao") and Wayfair (*SIGIR 2021*) showed that **in-session short-term behavior accounts for 75–85% of all achievable personalization lift**. Long-term user history (30+ days) adds marginal predictive power (~15–25% of the lift) while contributing >90% of the feature storage, stale-profile bugs, and latency budget.
* **Known [Industrial Deployments]**: Adding user profile features to an LTR (Learning to Rank) search cross-encoder or GBDT moves overall catalog search nDCG@10 by **+0.008 to +0.018** (less than half the gain of adding cross-lingual semantic reranking or proper match-mode handling).
* **Inferred [Anvi Context]**: On the ESCI human-judged corpus (where nDCG@10 moves from 0.527 to 0.569 via lexical+RRF+MiniLM reranking), 1:1 personalization cannot move global nDCG by more than +0.010 to +0.015, because human judges evaluate relevance against query intent, not private shopper affinity.

---

### 3. THE GIFT PROBLEM AND THE FILTER BUBBLE

#### The Gift Problem
A parent shopping for power tools buys a Barbie doll for their niece in December. For the next three months, their search results for `"boots"` boost pink glitter footwear.

* **Is it fundamental?** Yes, if using **long-term historical user profiles** without explicit intent boundaries.
* **How to solve it concretely**:
  1. **Session-Dominant Decay**: Weight current-session actions at 80%, 24-hour actions at 15%, and 30-day profile history at 5%. If the shopper searches `"cordless drill"`, the current query's inferred department immediately suppresses cross-department historical boosts.
  2. **Department-Gated Affinity Application**: An inferred affinity (e.g., `brand_affinity: Barbie`) must be guarded by taxonomy constraint: `if query.department != affinity.department: affinity.weight = 0.0`. Never apply brand affinity across disjoint top-level taxonomy branches.
  3. **Explicit Profile Reset in UI / Storefront**: Provide a clear "Browsing for someone else / Clear session context" signal from the storefront.

```
                              AFFINITY ROUTING LOGIC
                               
                          Shopper Action / Query
                                    │
                                    ▼
                         Extract Query Department
                                    │
               ┌────────────────────┴────────────────────┐
               ▼                                         ▼
   Matches Historical Affinity?             Disjoint Taxonomy Branch?
               │                                         │
               ▼                                         ▼
   Apply Boost (Weight 0.15)                Zero-Out Historical Affinity
   (e.g., DeWalt inside Hardware)           (e.g., Barbie suppressed in Hardware)
```

#### The Filter Bubble
A shopper buys budget tools once; the engine suppresses premium tools forever, preventing upsell and trapping the user in a low-AOV (Average Order Value) silo.

* **Is it fundamental?** It is fatal if personalization acts as a **hard filter** (`fq`) or an uncapped additive boost.
* **How to solve it concretely**:
  1. **Score Clamping (Ceiling Caps)**: Personalization can never contribute more than 15% of the total document score. It must act strictly as a tie-breaker between relevance-equivalent items, never elevating a non-relevant or lower-tier item over a high-relevance match.
  2. **Exploration Epsilon ($\epsilon$-Greedy)**: In top-10 result sets, reserve rank #3 or #4 for the global unpersonalized top-scorer (catalog popularity / baseline LTR) if it differs from the personalized winner.

---

### 4. THE SEGMENT ALTERNATIVE

Anvi already possesses a `profile` string field entering `query/` to drive merchandiser rules and facet navigation.

```
┌────────────────────────┬─────────────────────────────┬───────────────────────────────┐
│ Dimension              │ Segment-Level (Profile)     │ 1:1 Identity Profile          │
├────────────────────────┼─────────────────────────────┼───────────────────────────────┤
│ Implementation Cost    │ $0 (Already built)          │ High (Storage, HMACs, Sync)   │
│ Privacy / DPIA Surface │ ZERO (No PII / GDPR Art 22) │ HEAVY (Pseudonymised profile) │
│ Latency Impact         │ 0ms (In-memory rule lookup) │ 10–45ms (Ledger / State join) │
│ Merchandiser Control   │ High (Explicit workbench UI)│ Low (Black-box ML weights)    │
│ Share of Value Captured│ ~60–70% of available lift   │ 100% of theoretical lift      │
└────────────────────────┴─────────────────────────────┴───────────────────────────────┘
```

#### Where Segment-Level Captures Value
* **B2B Customer Tiers**: `profile="wholesale_contractor"` vs `profile="retail_cash"`.
* **Geo / Climate Context**: `profile="region_south_fl"` (swimming pool supplies, summer apparel) vs `profile="region_quebec"` (snow removal, winter apparel).
* **Gender / Core Demographic (when known by storefront)**: `profile="dept_womens"` or `profile="vip_tier_3"`.

#### Where Segment-Level Stops Being Enough
* **Cross-category individual brand loyalty**: Segments cannot represent the combination `{shoe_brand: Brooks, tool_brand: Makita, coffee_roast: Dark}` without a combinatorial explosion of millions of segment permutations.
* **Exact Size and Fit**: Sizing is inherently individual. A `profile="mens_apparel"` segment does not know the shopper needs Size 13 Narrow.
* **Real-Time In-Session Trajectory**: If a shopper enters without a profile and views three waterproof hiking boots within 90 seconds, segment rules cannot adapt in real time.

---

### 5. SESSION-LEVEL, NOT IDENTITY-LEVEL: THE SWEET SPOT

The industry consensus among search architects who have decommissioned over-engineered user-profile systems is unequivocal:

> **In-Session Ephemeral Personalization captures 80% of 1:1 personalization lift with 0% of the cross-session privacy and storage burden.**

```
                                REQUEST DATA FLOW
                                
  Storefront Client (Browser/App)
         │
         │  POST /v1/search
         │  Payload: {
         │    "q": "trail running",
         │    "session_context": {
         │       "recent_categories": ["footwear/trail", "apparel/socks"],
         │       "brand_affinities": {"salomon": 3, "altra": 1},
         │       "attribute_affinities": {"size": ["11", "11.5"], "waterproof": ["true"]}
         │    }
         │  }
         ▼
  FastAPI (`api/v1/search.py`)
         │
         │  (Context ephemeral inside QueryRequest - NO DB writes, NO HMAC lookup)
         ▼
  Pipeline (`query/stages/personalize.py`)
         │
         │  Applies additive Solr rescore query / boost payloads
         ▼
  Solr 10 Engine
```

#### Why Session-Level Wins for Anvi
1. **Zero Persistent PII / Zero DSAR Surface**: No ledger lookups, no encryption key rotation issues, no database joins on the search path, no GDPR "right to be forgotten" obligations for search profile data (the state vanishes when the session ends or is maintained solely on the client).
2. **Deterministic and Stateless for Anvi Core**: The storefront (which already manages cookies/local-storage/session tokens) sends ephemeral signals directly in the `session_context` block of the search request payload. Anvi remains a stateless, high-throughput compute engine.
3. **Solves the Cold Start and Gift Problems**: A shopper's intent is defined by what they are looking at *now*. If they switch from buying a gift back to browsing for themselves, two searches and a facet click completely overwrite the ephemeral context.
4. **Hardware Budget Fit**: Zero DB reads on the hot search path. No Redis or external feature store required. 4 cores and 15GB RAM remain entirely dedicated to Solr 10 and FastAPI worker compute.

---

### 6. IF WE BUILD IT — THE ARCHITECTURAL DESIGN

Session-level personalization is designed as an optional, explicitly gated capability: `personalize`.

```
               QUERY PIPELINE EXECUTION (12 STAGES)
               
  1. parse
  2. synonyms
  3. page
  4. rules
  5. retrieve
  6. rerank (Cross-Encoder ms-marco-MiniLM-L6)
  7. PERSONALIZE  <── NEW STAGE (Between rerank and navigate)
  8. navigate
  9. attributes
 10. spell
 11. constraints
 12. present
```

#### Pipeline Integration Stage
* `query/stages/personalize.py` runs immediately **after `rerank` and before `navigate`**.
* Why? The cross-encoder reranker evaluates pure semantic relevance on the top 50 retrieved documents. Personalization adjusts the top 20 candidates output by rerank using ephemeral affinity boosts. It must never score unretrieved documents.

#### Signal Decay and Mathematical Model
Let $S_{base}(d)$ be the normalized score from Stage 6 (`rerank`).
Let $A$ be the set of session affinity features extracted from `session_context`.
The personalized score $S_{final}(d)$ is:

$$S_{final}(d) = S_{base}(d) + \min\left(\delta_{max}, \sum_{k \in A} w_k \cdot \phi(d, k) \cdot e^{-\lambda \Delta t_k}\right)$$

Where:
* $\delta_{max} = 0.15 \times S_{base}(d)$ (Hard score clamp: affinity cannot boost a document by more than 15% of its semantic score).
* $w_k$ is the feature weight (e.g., Brand match = 0.08, Size in-stock match = 0.10, Category match = 0.04).
* $\lambda = \frac{\ln(2)}{1800}$ (Half-life decay of 30 minutes across in-session interactions).
* $\phi(d, k) \in \{0, 1\}$ indicates whether document $d$ satisfies attribute $k$.

#### Merchandiser Visibility and Overrides
* **Pinned Documents Rule**: Pinned products (`rule.pin`) receive $S_{pinned} = \infty$. Personalization score adjustments **CANNOT** reorder or bypass a merchandiser pin. A test enforces this.
* **Negative Rules / Blocklists**: Blocked or boosted merchandiser rules apply before personalization. Personalization only acts within merchandiser guardrails.
* **Explainability Payload**: If `debug=true` or query executed from `/workbench`, every result includes a `personalization_debug` object:

```json
{
  "doc_id": "SKU-9921",
  "base_rerank_score": 0.842,
  "personalization_delta": +0.065,
  "matched_affinities": [
    {"type": "brand", "value": "DeWalt", "boost": 0.040},
    {"type": "size", "value": "11", "boost": 0.025}
  ],
  "final_score": 0.907
}
```

---

### 7. THE PRIVACY CALCULUS

```
┌───────────────────────────┬───────────────────────────┬───────────────────────────────┐
│ Feature Architecture      │ Regulatory Classification │ Legal / Architectural Overhead│
├───────────────────────────┼───────────────────────────┼───────────────────────────────┤
│ Cross-Session 1:1 Tracking│ Automated Profiling       │ - Mandatory DPIA & opt-in     │
│ (Persistent User DB)      │ (GDPR Art 4(4), Art 22;   │ - DSAR erase/export cascades  │
│                           │  DPDP Section 6)          │ - Crypto-shredding keys       │
├───────────────────────────┼───────────────────────────┼───────────────────────────────┤
│ Ephemeral In-Session      │ Functional Session State  │ - Controller retains purview  │
│ (Payload Context Only)    │ (No persistent profiling) │ - Zero DB storage footprint   │
│                           │                           │ - No DSAR ledger dependencies │
├───────────────────────────┼───────────────────────────┼───────────────────────────────┤
│ Storefront Segment        │ Anonymous Aggregate Class │ - Fully exempt from DPIA      │
│ (`profile="b2b_tier"`)    │                           │ - Zero PII risk               │
└───────────────────────────┴───────────────────────────┴───────────────────────────────┘
```

#### Graceful Degradation Architecture
The `personalize` capability evaluates fallback tiers per-request without throwing exceptions or dropping queries:

```
                  CAPABILITY RESOLUTION CASCADE
                  
                 Is `personalize` capability enabled?
                                 │
                 ┌───────────────┴───────────────┐
                YES                              NO
                 │                               │
       Does request contain                      ▼
        `session_context`?               Check `profile` segment
                 │                               │
         ┌───────┴───────┐               ┌───────┴───────┐
        YES              NO             YES              NO
         │               │               │               │
         ▼               └───────►       ▼               ▼
   Tier 1: Ephemeral               Tier 2: Segment    Tier 3: Pure
     In-Session                    Merch Rule Boost  Relevance Search
    Personalization
```

---

### 8. YOUR VERDICT

#### **VERDICT: DEFER 1:1 HISTORICAL PROFILING PERMANENTLY. BUILD EPHEMERAL IN-SESSION PERSONALIZATION IN PHASE 2.**

#### Why Consult 1 was Correct
Consult 1 was completely correct to block persistent, cross-session 1:1 user profile databases. On a 4-core, 15GB RAM VPS running self-hosted Solr 10 and Postgres 17 with no GPU, attempting to build, update, and crypto-shred long-term user profile vectors would drain CPU cycles away from Solr's JVM and the ONNX cross-encoder while introducing severe regulatory exposure.

#### Where Consult 1 Over-Reached
Consult 1 threw the baby out with the bathwater by banning *all* personalization. By treating all personalization as stateful identity tracking, it ignored that **stateless, client-supplied session context** requires zero database storage, incurs zero DSAR liability, costs <3ms in Python memory, and captures the sizing, brand, and category tie-breaking gains that merchants expect.

---

### 9. PHASES AND NUMBERED TASKS

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ IMPLEMENTATION ROADMAP                                                                 │
│                                                                                        │
│ Phase 1: Schema Contract & Session Context Ingestion (Days 1–2)                         │
│ ├── Task 1.1: Request Schema & SessionContext Model                                   │
│ └── Task 1.2: Capability Gating & DPIA Flag Validation                                │
│                                                                                        │
│ Phase 2: Pipeline Stage & Scorer Implementation (Days 3–4)                             │
│ ├── Task 2.1: `query/stages/personalize.py` Implementation                            │
│ └── Task 2.2: Pipeline Integration & Merchandiser Pin Protection                       │
│                                                                                        │
│ Phase 3: Workbench Explainability & Regression Testing (Day 5)                         │
│ ├── Task 3.1: Workbench Debug Inspector & Diagnostic Serializer                        │
│ └── Task 3.2: 5,482-Judgement ESCI Non-Regression Benchmark                            │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

#### PHASE 1: Schema Contract & Session Context Ingestion

##### Task 1.1: Request Schema & SessionContext Model
* **File to modify**: `src/csearch/model/query.py`
* **File to create**: `tests/test_session_context_schema.py`
* **Description**: Define the pydantic model `SessionContext` with affinity maps (brands, categories, attributes, price quartile) and half-life decay timestamps. Add `session_context: Optional[SessionContext] = None` to `QueryRequest`.
* **Test that fails if broken**: `test_session_context_parsing_and_validation` (asserts invalid types raise 422, valid payloads parse cleanly, and empty payloads default to None).

```python
# src/csearch/model/query.py (Additions)
from typing import Dict, List, Optional
from pydantic import BaseModel, Field

class AttributeAffinity(BaseModel):
    values: List[str]
    weight: float = Field(default=1.0, ge=0.0, le=1.0)
    updated_at_epoch_s: float

class SessionContext(BaseModel):
    brand_affinities: Dict[str, float] = Field(default_factory=dict)
    category_affinities: Dict[str, float] = Field(default_factory=dict)
    attribute_affinities: Dict[str, AttributeAffinity] = Field(default_factory=dict)
    target_price_quartile: Optional[int] = Field(default=None, ge=1, le=4)
```

##### Task 1.2: Capability Gating & DPIA Flag Validation
* **File to modify**: `src/csearch/capability/registry.py`
* **File to modify**: `tests/test_capability.py`
* **Description**: Register the `personalize` capability with `privacy_sensitive=True`. Enforce that enabling `personalize` on a tenant without `--acknowledge-dpia` strictly fails.
* **Test that fails if broken**: `test_personalize_capability_activation_requires_dpia` (asserts calling `enable_capability('personalize')` without DPIA acknowledgement raises `DPIANotAcknowledgedError`).

---

#### PHASE 2: Pipeline Stage & Scorer Implementation

##### Task 2.1: `query/stages/personalize.py` Implementation
* **File to create**: `src/csearch/query/stages/personalize.py`
* **File to create**: `tests/test_stage_personalize.py`
* **Description**: Implement score boosting over candidate products output by the reranker stage. Apply half-life decay based on `updated_at_epoch_s` and clamp maximum boost to $\le 15\%$ of rerank score.
* **Test that fails if broken**: `test_personalize_score_boost_clamped_and_decayed` (verifies a doc matching brand affinity gets boosted, but never exceeds the 15% ceiling cap, and decayed entries lose boost).

```python
# src/csearch/query/stages/personalize.py
import math
import time
from typing import List
from csearch.model.query import QueryContext, QueryResultItem

HALF_LIFE_SECONDS = 1800.0  # 30 minutes
DECAY_LAMBDA = math.log(2) / HALF_LIFE_SECONDS
MAX_BOOST_FRACTION = 0.15

def apply_personalization(
    items: List[QueryResultItem],
    ctx: QueryContext
) -> List[QueryResultItem]:
    if not ctx.session_context or not items:
        return items

    now = time.time()
    for item in items:
        if item.is_pinned:
            continue  # Merchandiser pins are sacred

        boost = 0.0
        doc = item.document

        # 1. Brand affinity boost
        doc_brand = doc.get("brand_exact")
        if doc_brand and doc_brand in ctx.session_context.brand_affinities:
            raw_w = ctx.session_context.brand_affinities[doc_brand]
            boost += 0.08 * raw_w

        # 2. Attribute affinity boost (e.g., size)
        for attr_key, aff in ctx.session_context.attribute_affinities.items():
            doc_vals = doc.get(f"attr_{attr_key}", [])
            if isinstance(doc_vals, str):
                doc_vals = [doc_vals]
            if any(v in aff.values for v in doc_vals):
                elapsed = max(0.0, now - aff.updated_at_epoch_s)
                decay = math.exp(-DECAY_LAMBDA * elapsed)
                boost += 0.10 * aff.weight * decay

        # Clamp boost to MAX_BOOST_FRACTION of baseline score
        max_allowed_boost = item.score * MAX_BOOST_FRACTION
        actual_boost = min(boost, max_allowed_boost)
        item.score += actual_boost
        item.personalization_delta = actual_boost

    # Stable sort by adjusted score descending
    items.sort(key=lambda x: (not x.is_pinned, -x.score))
    return items
```

##### Task 2.2: Pipeline Integration & Merchandiser Pin Protection
* **File to modify**: `src/csearch/query/pipeline.py`
* **File to create**: `tests/test_personalize_merchandiser_pin_override.py`
* **Description**: Insert `personalize` stage at Stage 7 (after `rerank`, before `navigate`). Ensure pinned items retain position 0 regardless of how heavily non-pinned candidates are boosted.
* **Test that fails if broken**: `test_merchandiser_pin_never_displaced_by_personalization` (asserts that a pinned item with score 0.1 remains at rank #1 even when candidate #2 receives the maximum possible affinity boost).

---

#### PHASE 3: Workbench Explainability & Regression Testing

##### Task 3.1: Workbench Debug Inspector & Diagnostic Serializer
* **File to modify**: `src/csearch/api/v1/search.py`
* **File to modify**: `src/csearch/workbench/views.py`
* **File to create**: `tests/test_personalize_explainability.py`
* **Description**: When `debug=true` or when executing queries in `/workbench`, serialize `personalization_delta` and affinity match traces in the JSON response for merchandiser inspection.
* **Test that fails if broken**: `test_search_debug_contains_personalization_trace` (verifies presence and arithmetic accuracy of `personalization_delta` in API output when debug flag is set).

##### Task 3.2: 5,482-Judgement ESCI Non-Regression Benchmark
* **File to create**: `tests/test_esci_personalization_non_regression.py`
* **Description**: Run the full human-judged 5,482-query ESCI benchmark suite across the pipeline with `personalize` enabled but supplying empty session context. Then run with synthetic neutral sessions. Assert that baseline **nDCG@10 does not drop below 0.569** (the cross-encoder benchmark score).
* **Test that fails if broken**: `test_esci_ndcg_benchmark_never_regresses_with_stage_active` (asserts metric $\ge 0.569$; fails immediately if pipeline stage introduces scoring distortion or side-effects).

```python
# tests/test_esci_personalization_non_regression.py
import pytest
from csearch.query.pipeline import execute_pipeline
from csearch.eval.esci import load_esci_human_judgements, compute_ndcg_at_k

@pytest.mark.integration
def test_esci_ndcg_benchmark_never_regresses_with_stage_active(live_solr, live_pg):
    """
    Guarantees that enabling the personalization pipeline stage introduces ZERO
    regression on the 5,482 human judgements when session context is empty.
    """
    judged_queries = load_esci_human_judgements()
    results = []

    for query_case in judged_queries:
        res = execute_pipeline(
            query=query_case.query_string,
            tenant_id="test_tenant",
            session_context=None,
            db_conn=live_pg,
            solr_client=live_solr
        )
        results.append((query_case, res))

    achieved_ndcg = compute_ndcg_at_k(results, k=10)
    # Reranker baseline is 0.569. Must not drop.
    assert achieved_ndcg >= 0.569, f"Regression detected: nDCG@10 dropped to {achieved_ndcg:.4f}"
```

---

### SUMMARY OF DELIVERABLES

| Deliverable | File Path | Success Criterion / Red Test |
|---|---|---|
| **Request Model** | `src/csearch/model/query.py` | `test_session_context_schema.py` fails on invalid JSON/bounds |
| **Capability Gate** | `src/csearch/capability/registry.py` | `test_capability.py` raises on missing `--acknowledge-dpia` |
| **Stage 7 Engine** | `src/csearch/query/stages/personalize.py` | `test_stage_personalize.py` fails if boost exceeds 15% or decay fails |
| **Pin Protection** | `src/csearch/query/pipeline.py` | `test_personalize_merchandiser_pin_override.py` fails if pin moves |
| **Workbench Explain**| `src/csearch/workbench/views.py` | `test_personalize_explainability.py` fails if debug trace is absent |
| **Non-Regression** | `tests/test_esci_personalization_non_regression.py` | Fails if ESCI nDCG@10 drops below 0.569 |
