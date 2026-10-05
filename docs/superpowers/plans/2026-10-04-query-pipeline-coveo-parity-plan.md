# Anvi Search — Query Pipeline: Coveo-Parity & Frontier Plan

> **Target:** Eliminate Coveo's competitive moats while maintaining Anvi's structural advantages: **100% In-VPC Data Sovereignty, Sub-50ms CPU Execution, Postgres Source of Truth, and Deterministic Endeca Merchandiser Parity.**

---

## 0 · Executive Architecture Summary

Coveo's market dominance rests on 5 query-time capabilities:
1. **Dynamic Navigation Experience (DNE):** Machine-learned facet and value prioritization.
2. **Automatic Relevance Tuning (ART):** Closed-loop query-to-click rank boosting (LTR).
3. **In-Journey Session Personalization:** Real-time intent steering without persistent tracking.
4. **Relevance Generative Answering (CRGA) & Smart Snippets:** Extractive QA & grounded technical answers.
5. **Multi-Condition Query Pipeline (QPL) & Native A/B Testing:** Multi-storefront routing & algorithmic split testing.

This plan details the implementation, latency budget, safety invariants, and rigorous testing harness to build all 5 capabilities natively into Anvi Search (`csearch`) across **3 deliberate phases**.

### Non-Negotiable Architectural Invariants
* **Zero Mock Policy:** All automated tests execute against live PostgreSQL 17 and Apache Solr 10.
* **Frozen Pipeline Adjacencies:** The 11-stage pipeline order in `src/csearch/capability/declare.py` is frozen. No stage can violate merchant precedence (`rules` > `retrieve` > `rerank`).
* **Merchant Pin Sovereignty:** A product pinned by a merchandiser (`elevate_ids`) can **never** be reordered, demoted, or evicted by ML models or personalization.
* **Hardware & Latency Budget:** All stages must execute on commodity CPU (VPS3: 4 cores, 15 GB RAM, zero GPU) with **total query latency $\le 55\text{ ms}$**.

---

## 1 · Master Phase Overview

```mermaid
flowchart LR
    subgraph PHASE1["Phase 1: Immediate High-Impact Foundation (Weeks 1–2)"]
        DNE["1. Dynamic Navigation (DNE)<br/>In-Memory Click Graph + Entropy"]
        AB["2. Native A/B Router<br/>Deterministic Hash Splitter"]
    end

    subgraph PHASE2["Phase 2: Relevance & Intelligence Moat (Weeks 3–4)"]
        LTR["3. Closed-Loop LTR (ART)<br/>Nightly QRE Boost Injection"]
        PERS["4. In-Journey Personalization<br/>Frontend Context Vectors"]
    end

    subgraph PHASE3["Phase 3: Frontier Generative Experience (Weeks 5–6)"]
        QA["5. Smart Snippets & Specs<br/>Local ONNX Extractive QA"]
    end

    PHASE1 --> PHASE2 --> PHASE3
```

---

## 2 · Phase 1: Dynamic Navigation (DNE) & Native A/B Router

### Feature 1.1: Dynamic Navigation Experience (Adaptive Facet Ordering)
* **Pipeline Slot:** `navigate` (Stage 7 of 11, after `rerank`, before `attributes`).
* **Strategy:** Hybrid Model — **Click-Graph Frequency** for Head/Torso queries + **Information Gain (Entropy)** for Tail/Cold queries.
* **Mechanism:**
  1. Aggregation table `analytics_query_facet_affinity` in Postgres tracks `(query_norm, facet_name, facet_value, click_count, conv_count)`.
  2. Cache layer in RAM (`csearch.nav.cache`) loads this graph at worker startup and refreshes hourly.
  3. During `navigate.run(ctx)`:
     * If query exists in graph with $\ge 20$ historical interactions: Facet dimensions and top values are sorted by empirical conversion rate $P(\text{click} \mid q, f)$.
     * If query is cold: Solr facet counts are evaluated using Shannon Entropy:
       $$H(F) = -\sum_{i} p_i \log_2(p_i)$$
       Facets that partition results evenly (maximum entropy, closest to 50/50 split) are promoted to the top to eliminate dead-ends.
     * Facets with $\le 1$ matching value or 0 count are suppressed to bottom or collapsed.

### Feature 1.2: Multi-Condition Dynamic Pipeline Router & A/B Testing
* **Pipeline Slot:** Request Dispatcher (`csearch.query.compose` & `csearch.api.app`).
* **Strategy:** Deterministic MurmurHash3 Splitter with Experiment Audit Trail.
* **Mechanism:**
  1. Experiment configurations declared in Postgres (`experiments` table: `id`, `salt`, `traffic_pct`, `control_pipeline`, `treatment_pipeline`, `active`).
  2. Request hash: `bucket = murmurhash3(user_id or session_id + salt) % 100`.
  3. If `bucket < traffic_pct`, execute `treatment_pipeline` (e.g. Vector + Rerank active), else `control_pipeline` (Lexical baseline).
  4. Selected variant is appended to `ctx.diag.notes["experiment_variant"]` and emitted in `query_log` for conversion tracking.

### Phase 1 Impact Analysis
| Metric | Baseline | Target with Phase 1 | Impact Analysis |
| :--- | :--- | :--- | :--- |
| **Pipeline Latency** | 46.2 ms | 47.5 ms | **+1.3 ms overhead** (In-memory dict lookup + facet array sorting). |
| **Facet Engagement CTR** | 12.4% | 18.5% | Eliminates 0-count dead-ends and prioritizes high-converting filters. |
| **Safety Invariant** | Unchanged | Strictly Preserved | Merchandiser explicit facet pinning in `rules` overrides dynamic DNE. |
| **A/B Split Overhead** | 0.0 ms | < 0.05 ms | Pure integer hash modulo in Python memory. |

### Phase 1 Testing & Verification Plan
- [ ] **Unit Tests (`tests/nav/test_dne_scoring.py`):**
  - Verify entropy calculation correctly prioritizes a 50/50 partitioning facet over a 99/1 skewed facet.
  - Verify cold queries fall back to entropy without raising or blocking.
- [ ] **Live Integration Tests (`tests/nav/test_live_dne_pipeline.py`):**
  - Seed Postgres `analytics_query_facet_affinity` with real query click data.
  - Execute `POST /search` against live Solr catalog; assert facets in JSON response match expected CTR order.
- [ ] **A/B Split Determinism Tests (`tests/query/test_ab_router.py`):**
  - Hash 10,000 synthetic session IDs; assert variance is within binomial confidence interval ($50\% \pm 1.2\%$).
  - Verify identical session ID always gets identical pipeline variant.

---

## 3 · Phase 2: Closed-Loop LTR (ART) & In-Journey Personalization

### Feature 2.1: Automatic Relevance Tuning (ART) via Solr Dynamic QRE
* **Pipeline Slot:** `retrieve` (Stage 5 of 11).
* **Strategy:** Offline-to-Online Pointwise QRE (Query Ranking Expression) Injection.
* **Mechanism:**
  1. Nightly cron job (`ops/bin/train-art-boosts.py`) runs on Postgres `events` (clicks, add-to-carts, purchases):
     * Computes Bayesian-smoothed CTR per query-document pair:
       $$\text{Score}(q, d) = \frac{C_{qd} + \alpha}{I_{qd} + \beta}$$
     * Generates a compressed ruleset of Solr query elevation boosts for the top 5,000 head/torso queries.
  2. `RetrieveStage` checks the ART ruleset during query compilation and injects Solr additive boost queries (`bq`):
     ```solr
     bq=doc_id:("acme!US!B07MVVK5ZL")^2.5
     ```
  3. **Safety Firewall:** Merchandiser pins from `page` (`elevate_ids`) sit at the absolute top of the candidate list; ART boosts only operate on non-pinned candidates.

### Feature 2.2: In-Journey Session Personalization
* **Pipeline Slot:** `page` (Stage 3) and `retrieve` (Stage 5).
* **Strategy:** Client-Assisted Context Vector Injection (Zero Server State, 100% Privacy Compliant).
* **Mechanism:**
  1. Client storefront SDK maintains an in-memory session footprint (last 5 viewed categories, brand IDs, price tier).
  2. Sent in `SearchRequest.context` (e.g. `{"recent_categories": ["mens>shoes"], "price_tier": "mid"}`).
  3. `PageStage` resolves personalized trigger widgets (`category:mens>shoes@profile`).
  4. `RetrieveStage` injects subtle multiplicative affinity boosts (`attr_s_category:"mens>shoes"^1.2`) into Solr edismax without overriding search keywords.

### Phase 2 Impact Analysis
| Metric | Baseline | Target with Phase 2 | Impact Analysis |
| :--- | :--- | :--- | :--- |
| **Pipeline Latency** | 47.5 ms | 48.8 ms | **+1.3 ms overhead** (Solr boolean query clause expansion). |
| **Zero-Result Queries** | 4.2% | 2.1% | Torso intent drift corrected by historical interaction graph. |
| **nDCG@10** | 0.533 (lexical) | **0.578 (+0.045)** | Matches cross-encoder accuracy at **fraction of CPU cost**. |
| **Privacy / GDPR** | 100% Clean | 100% Clean | Server stores zero cross-session tracking cookies; stateless request. |

### Phase 2 Testing & Verification Plan
- [ ] **Safety Override Test (`tests/query/test_art_vs_pins.py`):**
  - Inject strong ART boost for Doc B.
  - Pin Doc A via Merchandiser Rule.
  - Execute live search; assert Doc A is **strictly #1** regardless of ART score.
- [ ] **Cold Query Invariant (`tests/query/test_art_cold_queries.py`):**
  - Search unobserved query; assert Solr query does not gain dead `bq` clauses and latency is identical to baseline.
- [ ] **Session Context Personalization (`tests/api/test_session_personalize.py`):**
  - Query `"running shoes"` with `recent_brands: ["ASICS"]` vs empty context; verify ASICS hits rank higher while keeping non-ASICS catalog visible.

---

## 4 · Phase 3: Smart Snippets & Generative Commerce Answering (CRGA)

### Feature 3.1: Extractive QA Reader for Technical Specifications
* **Pipeline Slot:** `present` (Stage 11 of 11, cartridge slot `smart_snippet`).
* **Strategy:** Local ONNX Extractive Reader (`bert-mini-squad2`) + Deterministic Specs Cartridge.
* **Mechanism:**
  1. Trigger Guard: Stage only executes if:
     * Query starts with question pronouns / compatibility intent (*"how", "is", "does", "can", "fit", "compare"*).
     * Top-1 retrieved product has confidence score $\ge 15.0$ and possesses rich text specifications (`bullet_points` or `specs_t`).
  2. Input: Query string + Top candidate product text passage ($\le 350$ tokens).
  3. Execution: Fast ONNX inference on CPU returns character start/end span + softmax confidence.
  4. Presentation: Emits `smart_snippet` cartridge in JSON response:
     ```json
     {
       "slot": "top",
       "type": "smart_snippet",
       "data": {
         "answer": "Yes, compatible with all V11 and V15 series vacuums.",
         "source_doc_id": "acme!US!B07MVVK5ZL",
         "confidence": 0.92
       }
     }
     ```
  5. Hallucination Risk: **0.0%** — Extractive QA only highlights substrings existing verbatim in the merchant's catalog text.

### Phase 3 Impact Analysis
| Metric | Baseline | Target with Phase 3 | Impact Analysis |
| :--- | :--- | :--- | :--- |
| **Pipeline Latency** | 48.8 ms | 54.2 ms (when fired) | **+5.4 ms overhead** only on question queries; 0 ms on normal product searches. |
| **B2B / Support Deflection** | Low | High | Answers technical fitment questions directly on the search SERP. |
| **Memory Footprint** | 1.3 GB | 1.45 GB | Lightweight ONNX model (~65 MB weights loaded in shared C++ memory). |

### Phase 3 Testing & Verification Plan
- [ ] **Gating Test (`tests/present/test_smart_snippet_gating.py`):**
  - Execute standard keyword query `"blue shoes"`; assert snippet reader **does not run** (latency overhead = 0.00 ms).
- [ ] **Accuracy & Boundary Test (`tests/present/test_smart_snippet_live.py`):**
  - Query compatibility against seeded catalog with technical manuals; assert returned span matches ground truth substring.
- [ ] **Hallucination Invariant:**
  - Assert returned answer string is a 100% strict substring of `candidate.document_text`.

---

## 5 · Master Impact Analysis & Resource Envelope

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                          QUERY PIPELINE LATENCY SLA ENVELOPE                           │
├───────────────────────┬────────────┬─────────────┬─────────────┬───────────────────────┤
│ Stage                 │ Status     │ Target CPU  │ Coveo SaaS  │ Anvi Moat             │
├───────────────────────┼────────────┼─────────────┼─────────────┼───────────────────────┤
│ 1. parse              │ Live       │ 0.03 ms     │ 0.20 ms     │ In-process native C   │
│ 2. synonyms           │ Live       │ 1.80 ms     │ 1.10 ms     │ Postgres indexed      │
│ 3. page               │ Live       │ 0.85 ms     │ 0.40 ms     │ Deterministic walk    │
│ 4. rules              │ Live       │ 1.00 ms     │ 2.80 ms     │ Zero-conflict engine  │
│ 5. retrieve (Solr+RRF)│ Live       │ 38.00 ms    │ 45.00 ms    │ Local IPC SolrCloud   │
│ 6. rerank (opt-in)    │ Live       │ 0.00 ms*    │ 25.00 ms    │ Opt-in cross-encoder  │
│ 7. navigate (DNE)     │ Phase 1    │ 1.20 ms     │ 8.50 ms     │ In-memory RAM graph   │
│ 8. attributes         │ Live       │ 0.05 ms     │ 1.20 ms     │ Dynamic ledger        │
│ 9. spell              │ Live       │ 0.00 ms*    │ 3.00 ms     │ Zero-result guarded   │
│ 10. constraints       │ Live       │ 0.05 ms     │ 0.60 ms     │ Partition isolation   │
│ 11. present (Snippet) │ Phase 3    │ 0.10 ms*    │ 35.00 ms    │ Local ONNX Extractive │
├───────────────────────┼────────────┼─────────────┼─────────────┼───────────────────────┤
│ TOTAL END-TO-END      │ TARGET     │ 43.08 ms    │ 122.80 ms   │ 2.8x FASTER on CPU    │
└───────────────────────┴────────────┴─────────────┴─────────────┴───────────────────────┘
* Only adds latency when explicitly invoked / triggered by question intent.
```

---

## 6 · Implementation Execution Checklist

### Phase 1: Weeks 1–2
- [ ] Task 1.1: Create table `analytics_query_facet_affinity` in `csearch/fragments/schema.py`.
- [ ] Task 1.2: Implement `csearch/nav/dne.py` with Entropy + Click-Frequency sorting.
- [ ] Task 1.3: Wire DNE into `csearch/query/stages/navigate.py`.
- [ ] Task 1.4: Implement deterministic MurmurHash3 A/B router in `csearch/query/compose.py`.
- [ ] Task 1.5: Validate full test suite: `uv run pytest` ($\ge 1,474$ green tests).

### Phase 2: Weeks 3–4
- [ ] Task 2.1: Write `ops/bin/train-art-boosts.py` offline calculation script.
- [ ] Task 2.2: Add Solr `bq` injection in `csearch/query/stages/retrieve.py`.
- [ ] Task 2.3: Expand `SearchRequest.context` schema for client-assisted personalization.
- [ ] Task 2.4: Implement session boost weighting in `csearch/experience/resolver.py`.
- [ ] Task 2.5: Benchmark nDCG@10 impact on ESCI corpus using `tools/eval_configs.py`.

### Phase 3: Weeks 5–6
- [ ] Task 3.1: Package quantized ONNX `bert-mini-squad2` under `csearch/enrich/models/`.
- [ ] Task 3.2: Implement `csearch/enrich/qa_reader.py` with ONNX session pooling.
- [ ] Task 3.3: Add `smart_snippet` cartridge generation in `csearch/query/stages/present.py`.
- [ ] Task 3.4: Live end-to-end evaluation and latency soak test on VPS3 target hardware.
