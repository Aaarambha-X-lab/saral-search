# Anvi Search — Engineering Roadmap & v2.0 Product Backlog

> **Architectural North Star:** **PostgreSQL 17 is the single Source of Truth.** Search indices (**Apache Solr 10.0** today; **OpenSearch 3.x** joining as a dual-engine target) are **disposable projections** isolated strictly behind the [`IndexAdapter`](../src/csearch/index/adapter.py) protocol (`tests/test_layering.py` enforces zero engine leakage into `query/`, `rules/`, `experience/`, or `nav/`).

This document defines the official, prioritized v1.1 → v2.0 engineering roadmap across **five core pillars**:

1. **Pillar 1 — Storefront Relevance, Multi-Select Faceting & Table-Stakes (`v1.1`)**
2. **Pillar 2 — Kafka-Based 3-Lane Partial Indexing across Solr 10 & OpenSearch 3 (`v1.2`)**
3. **Pillar 3 — Dual-Engine OpenSearch 3.x Adapter & Vector Quantization (`v1.2–v1.3`)**
4. **Pillar 4 — Coveo-Class Automatic Relevance Tuning (ART v2), DNE, ITD & Fast LTR (`v1.3–v1.4`)**
5. **Pillar 5 — Complete Merchandiser Workbench Solutioning with Live Search (`v1.4–v2.0`)**

---

## Architectural ADR: Why Dual-Engine (`Apache Solr 10` + `OpenSearch 3.x`) Wins

Both **Apache Solr 10.0** and **OpenSearch 3.x (3.0–3.4+)** run on **Apache Lucene 10** and **JDK 21**, yet neither engine solves every enterprise commerce workload alone:

| Workload | Apache Solr 10.0 Strength | OpenSearch 3.x Strength & Gap | Anvi Unified Advantage |
| :--- | :--- | :--- | :--- |
| **Fast-Lane Partial Updates** (ERP/WMS stock & flash-sale pricing) | **True In-Place `docValues` Mutation** (`SolrAdapter.patch`) — updates numeric price/stock columns without reading `_source`, re-embedding, or creating deleted-doc tombstones. | **No true in-place partial updates**: `_update` reads `_source`, merges JSON, writes a new Lucene doc, and leaves segment tombstones. Furthermore, OpenSearch 3's native `ingestion-kafka` pull plugin **rejects `update`/`upsert` actions** (supports full-doc `index`/`create`/`delete` only). | Anvi's **Kafka 3-Lane Partial Indexing Daemon** coalesces duplicate `doc_id` ticks in memory, enforces Postgres monotonic watermarks, and dispatches **in-place `docValues` sets to Solr 10** or **compacted `_bulk` `detect_noop` updates (or Postgres-assembled full docs) to OpenSearch 3**. |
| **Dense & Sparse Neural Vector Scale** | Native Lucene 10 HNSW + 4/7-bit Scalar & 1-bit Binary Quantization. | Multi-engine **Faiss + Lucene 10** concurrent k-NN, `derived_source` (~3x vector disk savings, 30x faster cold starts), GPU index builds, and **Neural Sparse (SPLADE / Seismic)**. | `CSEARCH_ENGINE=solr\|opensearch` lets retailers run Solr 10 for extreme write-churn catalogs or AWS Managed OpenSearch 3 inside existing cloud VPCs. |
| **Multi-Select Commerce Faceting** | Native `{!tag=f}` / `{!ex=f}` disjunctive faceting + `{!collapse}` + dedicated bitset `filterCache`. | `post_filter` + scoped sub-aggregations + `eager_global_ordinals`. | Single `RetrievalPlan` contract in `csearch.model.plan` compiles cleanly to either engine with differential CI parity tests. |

---

## Pillar 1 · Storefront Relevance, Faceting & Search Table-Stakes (`v1.1` — P0)

| ID | Deliverable | Modules Affected | Acceptance & Verification Gate |
| :--- | :--- | :--- | :--- |
| **RM-01** | **Multi-Select Disjunctive Faceting (`excludeTag`)** — OR within a facet dimension (`Brand: Nike OR New Balance`) and AND across dimensions (`Color: Black`), preserving non-zero sibling counts on active facets. | `src/csearch/model/plan.py`, `src/csearch/index/solr.py`, `src/csearch/nav/engine.py`, `web/` | Selecting a brand filter keeps sibling brand facet counts populated; 100% tenant-isolated (`tests/api/test_isolation_boundary.py`). |
| **RM-02** | **Dynamic Numeric Range & Histogram Facets** — Single-pass price range buckets/sliders (`price_flt_f_*`), discount bands, and cumulative rating buckets (`4★ & up`). | `src/csearch/model/plan.py`, `src/csearch/index/solr.py`, `src/csearch/nav/model.py` | Single retrieval round trip returns range buckets + `[min, max]` bounds inside `refinements`. |
| **RM-03** | **Phrase Proximity (`pf` / `pf2` / `pf3`), Exact-Match Module & Intelligent Term Detection (ITD)** — Wire dynamic `exact_match_i` scoring, phrase-slop boosts, and automatic query-to-attribute/brand extraction (Coveo-style ITD extending `AttributeResolveStage`). | `src/csearch/index/solr.py`, `src/csearch/query/stages/attributes.py`, `src/csearch/query/stages/retrieve.py` | Measurable `nDCG@10` lift on the 5,482-judgement Amazon ESCI benchmark (`tools/eval_configs.py`) with `0 ms` p95 regression. |
| **RM-04** | **3-Tier Typo-Tolerant Predictive Query Suggestions (PQS)** — Upgrade autocomplete from raw title prefix matching to return: (1) typo-corrected popular queries, (2) category-scoped suggestions (*`"running shoes" in Men's Footwear`*), and (3) instant top-4 product cards in `< 15 ms`. | `src/csearch/query/suggest.py`, `src/csearch/observe/querylog.py`, `src/csearch/api/routes/search_routes.py` | Misspelled prefix `"runing sh"` resolves high-converting query + category suggestions while honoring `tenant_id`, `entitlement_tokens`, and `exclude_from_search_b`. |
| **RM-05** | **Multilingual Lexical Analyzer Pack** — Expand beyond `title_en` / `title_es` with Devanagari/Hindi, German compound-word decompounding, French, Arabic, and CJK analyzers paired with `multilingual-e5-small`. | `ops/solr/configsets/catalog/conf/managed-schema.xml`, `src/csearch/query/stages/parse.py` | Regional & European queries receive full lexical BM25 + 384-d vector hybrid scoring. |

---

## Pillar 2 · Kafka-Based 3-Lane Partial Indexing (`Solr 10` + `OpenSearch 3`) (`v1.2` — P0)

Anvi already implements the **3-lane partial indexing core** (`Lane A` multi-source fragment assembly in `feed/service.py`, `Lane B` in-place `docValues` fast-lane in `feed/fast_lane.py`, `Lane C` bundle stock boundary crossing in `feed/relations.py`) and the multi-worker PostgreSQL monotonic watermark guard (`feed/watermark.py`). Pillar 2 pairs that engine with a high-throughput **Kafka / Redpanda streaming plane**:

| ID | Deliverable | Modules Affected | Acceptance & Verification Gate |
| :--- | :--- | :--- | :--- |
| **RM-06** | **Kafka / Redpanda 3-Lane Consumer Daemon** — Dedicated streaming worker subscribing to `anvi.catalog.v1` (Lane A), `anvi.fastlane.v1` (Lane B price/inventory/velocity), and `anvi.relations.v1` (Lane C bundle stock boundaries), plus dead-letter routing to `anvi.dlq.v1` on schema or `NotInPlaceUpdatableError` violations. | `src/csearch/feed/kafka_consumer.py`, `ops/bin/run-kafka-indexer.py`, `docker-compose.kafka.yml` | Crash-safe manual offset commit *after* Postgres watermark + engine write; malformed messages route to `anvi.dlq.v1` without stalling partition consumption. |
| **RM-07** | **Windowed `doc_id` Coalescing & Batched `patch_many()`** — Compact bursty ERP/WMS ticks per `(tenant_id, doc_id)` over a tunable `250ms–1000ms` micro-window to the single highest `source_version`, verify watermarks in one batched SQL statement, and execute bulk partial updates via `IndexAdapter.patch_many()`. | `src/csearch/index/adapter.py`, `src/csearch/index/solr.py`, `src/csearch/feed/fast_lane.py`, `src/csearch/feed/watermark.py` | Sustains `10,000+ ticks/sec` with `0` stale out-of-order overwrites, `0` dropped fields on Solr 10, and `80–95%` segment-tombstone reduction on OpenSearch 3 (`_bulk` `update` with `detect_noop: true` or Postgres-assembled full-doc output for `ingestion-kafka`). |
| **RM-08** | **Micro-Batched Async ONNX Enrichment Worker (Lane A)** — Dynamic batch-32 CPU ONNX embedding for catalog content updates arriving over Kafka so multi-million-SKU initial loads and PIM bursts never block HTTP search workers. | `src/csearch/enrich/embedder.py`, `src/csearch/feed/service.py` | `>= 5,000 docs/min` sustained CPU embedding throughput on 4–8 vCPUs; content-hash gate skips unchanged titles/descriptions automatically. |

---

## Pillar 3 · Dual-Engine OpenSearch 3.x Adapter & Vector Quantization (`v1.2–v1.3` — P1)

| ID | Deliverable | Modules Affected | Acceptance & Verification Gate |
| :--- | :--- | :--- | :--- |
| **RM-09** | **`OpenSearch3Adapter` (`CSEARCH_ENGINE=solr\|opensearch`)** — Full `IndexAdapter` implementation for OpenSearch `3.x` using Faiss/Lucene 10 concurrent k-NN, `derived_source`, `pinned` query elevation, `collapse` variant rollup, dynamic `keyword` + `eager_global_ordinals` templates, and atomic `POST /_aliases` blue/green swaps. | `src/csearch/index/opensearch.py`, `ops/opensearch/index-template.json`, `src/csearch/api/config.py`, `src/csearch/api/deps.py` | `tests/test_layering.py` passes with zero leaks; switching `CSEARCH_ENGINE=opensearch` runs the entire 11-stage pipeline unchanged. |
| **RM-10** | **75% Vector RAM Reduction (Int8 Scalar & Binary Quantization)** — Upgrade Solr 10 `knn_384` to `ScalarQuantizedDenseVectorField` (`bits=7`) and configure OpenSearch 3 Faiss `fp16` / `sq` quantization + `derived_source`. | `ops/solr/configsets/catalog/conf/managed-schema.xml`, `ops/opensearch/index-template.json` | `>= 3x` vector memory savings with `< 0.005` `nDCG@10` delta on the Amazon ESCI benchmark. |
| **RM-11** | **Learned Sparse (`SPLADE` / OpenSearch 3 `neural_sparse`) & Multimodal Visual Search (`SigLIP` ONNX)** — Add learned sparse lexical expansion tokens for industrial/part synonyms and populate `image_vector` for text-to-image & photo-upload similarity search. | `src/csearch/enrich/sparse_embedder.py`, `src/csearch/enrich/vision_embedder.py`, `tests/index/test_engine_parity.py` | Differential CI parity suite + published Solr 10 vs. OpenSearch 3 latency/RAM/recall benchmark report. |

---

## Pillar 4 · Coveo-Class Automatic Relevance Tuning (ART v2), DNE & Fast LTR (`v1.3–v1.4` — P0/P1)

Anvi v1.0 ships **ART v1** ([`src/csearch/query/art.py`](../src/csearch/query/art.py) — empirical Beta-Binomial Bayesian CTR boosts per `(query_norm, doc_id)` trained via `tools/train_art_boosts.py` while strictly protecting merchandiser pins) and **DNE v1** ([`src/csearch/nav/dne.py`](../src/csearch/nav/dne.py) — Shannon entropy + click-affinity dynamic facet ordering). To match and surpass **Coveo Relevance Cloud (ART + DNE + ITD)** completely inside a customer's VPC:

| ID | Deliverable | Modules Affected | Acceptance & Verification Gate |
| :--- | :--- | :--- | :--- |
| **RM-12** | **ART v2 — Multi-Signal Conversion Weighting, Position-Bias IPS & Time Decay** — Upgrade ART from raw click CTR to weighted revenue/conversion utility (`click = 1.0`, `add_to_cart = 3.0`, `purchase = 8.0`) with **Inverse Propensity Scoring (IPS)** (so rank-1 position bias doesn't self-reinforce mediocre items) and exponential recency decay for seasonal shifts. | `src/csearch/query/art.py`, `src/csearch/events/store.py`, `tools/train_art_boosts.py` | Position-debiased ART boosts lift conversion-weighted `nDCG@10` without locking stale rank-1 products; merchandiser `elevate_ids` remain 100% immutable. |
| **RM-13** | **Semantic Cluster ART (Long-Tail & Cold-Query Generalization)** — Coveo's signature ART capability: map rare/unseen long-tail queries into `multilingual-e5-small` semantic query clusters so behavioral winners learned on `"waterproof trail running shoes"` automatically transfer to `"rain sneaker for mountain jogging"`. | `src/csearch/query/art.py`, `src/csearch/enrich/embedder.py` | Unseen tail queries within `cosine >= 0.86` of a trained head query inherit damped ART boosts automatically and explain the transfer in `diag.art`. |
| **RM-14** | **Sub-10ms ONNX LightGBM Learning-to-Rank (LTR) Stage** — Generalize across *new* SKUs with zero clicks by scoring top-100 candidates with an in-process ONNX GBDT model over 18 live features (BM25 score, vector cosine, phrase match, ART smoothed score, price competitiveness, stock depth, margin tier, Bayesian rating, 30-day velocity). | `src/csearch/query/stages/ltr.py`, `tools/train_ltr_onnx.py` | `< 8 ms` p95 CPU rescoring latency; outperforms pure RRF on cold SKUs and tail queries. |
| **RM-15** | **Closed-Loop DNE Auto-Trainer (Facet & Value Affinity Learning)** — Automatically populate `DNEEngine`'s `affinity_map` from live `query_impressions` + facet-refinement click telemetry, ordering both facet *dimensions* and top *values* per query intent. | `src/csearch/nav/dne.py`, `tools/train_dne_affinities.py` | Queries like `"4k monitor"` automatically float `Refresh Rate` and `Panel Type` facets above generic attributes. |

---

## Pillar 5 · Complete Merchandiser Workbench Solutioning with Search (`v1.4–v2.0` — P0/P1)

Turning `/workbench/` into a **complete Coveo Merchandising Hub (CMH) & OpenSearch Relevance Workbench replacement** tightly coupled with live search, Kafka ingestion health, and ART transparency:

| ID | Deliverable | Modules Affected | Acceptance & Verification Gate |
| :--- | :--- | :--- | :--- |
| **RM-16** | **Visual Rule, Campaign & Side-by-Side SERP Simulator in `/workbench/`** — Full visual authoring for Boost/Bury/Pin/Filter/Redirect rules (alongside Pages & Synonyms), scheduled date-window campaigns, one-click revision rollback UI, and a **split-screen Before vs. After Top-20 SERP diff** showing exact rank movements (`+4 ↑`, `Pinned 📌`, `ART +1.8x 🤖`) before publishing. | `src/csearch/workbench/views/`, `src/csearch/rules/store.py` | Merchandisers preview exact SERP rank deltas, facet shifts, and `diag` explanations live before saving a rule. |
| **RM-17** | **ART & AI Transparency Console + One-Click Merchandiser Override** — Dedicated `/workbench/art/` screen inspecting every active ART boost, click/cart/purchase evidence counts, semantic query cluster neighbors, and a one-click **"Freeze / Blacklist / Pin Override"** toggle when business strategy overrides ML. | `src/csearch/workbench/views/`, `src/csearch/query/art.py` | Zero "black-box AI" complaints: every ART boost is inspectable, auditable, and overridable in 1 click inside `/workbench/`. |
| **RM-18** | **Zero-Result, Low-CTR & Kafka Ingestion Control Tower in `/workbench/`** — Actionable merchandising inbox surfacing top zero-result queries (with 1-click *"Create Synonym"* or *"Create Redirect"* actions), low-CTR head queries, live **Kafka consumer lag / Lane B patch throughput / DLQ replay**, and blue/green reindex quarantine approvals. | `src/csearch/workbench/views/health.py`, `src/csearch/workbench/views/indexing.py` | Operators and merchandisers manage search quality, synonym gaps, and Kafka partial-indexing health from a single pane of glass. |
| **RM-19** | **Relevance Evaluation Studio, Two-Person Approval & Enterprise OIDC SSO** — Golden query-set runner comparing A/B pipelines (`Δ nDCG@10`, Zero-Result Rate, p95 latency), `Draft → Pending Review → Approved` governance workflow, Okta/Entra/Google OIDC SSO role mapping, plus `@anvi/react` headless storefront hooks & native MCP SSE server. | `src/csearch/workbench/`, `src/csearch/api/routes/agent_routes.py`, `packages/` | Enterprise governance items in `docs/ARCHITECTURE.md` §4 closed end-to-end with 100% audit lineage. |

---

## Execution Sequence

```mermaid
flowchart LR
    P1["<b>Phase 1 (v1.1)</b><br/>Storefront Faceting (`excludeTag` + Ranges)<br/>ITD + Phrase Boost + 3-Tier Autocomplete"]
    P2["<b>Phase 2 (v1.2)</b><br/>Kafka 3-Lane Partial Indexing Daemon<br/>Windowed Coalescing + `patch_many`"]
    P3["<b>Phase 3 (v1.2–1.3)</b><br/>Dual-Engine `OpenSearch3Adapter`<br/>Int8 Vector Quantization + Benchmark"]
    P4["<b>Phase 4 (v1.3–1.4)</b><br/>Coveo-Class ART v2 (IPS + Semantic Clusters)<br/>Closed-Loop DNE + Sub-10ms ONNX LTR"]
    P5["<b>Phase 5 (v1.4–2.0)</b><br/>Complete Workbench Solutioning<br/>Visual Rule Diff, ART Console, Kafka Tower & SSO"]

    P1 --> P2 --> P3 --> P4 --> P5
```
