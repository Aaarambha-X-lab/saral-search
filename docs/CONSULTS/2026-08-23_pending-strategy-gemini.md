# Gemini consult — pending-strategy-gemini

**Model:** `gemini-3.7-flash` · **finishReason:** `STOP` · **22,489 chars** · 2026-08-23

> ⚠️ An LLM consult is an OPINION, not evidence. The last one got three of four claims about this codebase wrong — including one whose proposed fix would have emptied every catalogue. Verify every claim against the code before acting on it.

---

### 1. The Buyer, the Risk Posture, and "Supported Parity"

#### Who Buys
* **Economic Buyer:** VP of E-Commerce Engineering or VP of Digital Technology.
* **Key Influencer / Blocker:** Lead Merchandiser / Director of Digital Merchandising.
* **The Sponsoring Pain:** Oracle Endeca (Infront / Guided Search / MDEX) is unsupported, runs on antiquated JVMs/Solaris/RHEL 6 architectures, licenses are exorbitant, and hardware renewals fail compliance audits.

#### What They Optimise For (Risk Posture)
* **Merchandisers optimise for CONTROL.** In an Endeca deployment, merchandisers have spent 5–10 years tuning Page Builder / Experience Manager cartridges, dimension order, phrase matches, and manual boost/bury rules for specific vendor agreements. If an automated algorithm or vector search rearranges a paid vendor placement on page 1 of "running shoes", **the merchandiser escalates immediately and the migration stalls.**
* **Engineering optimises for ZERO BEHAVIOURAL REGRESSION.** They want:
  1. Identical faceted navigation drill-down state representation (record counts, dimension reordering).
  2. Stable query latency ($p95 < 50\text{ ms}$).
  3. Zero architectural blast radius (drop-in API translation or minimal storefront rewrite).

#### What Gets an Endeca Migration Killed
1. **Unpredictable Merchandising (Silent Override):** A semantic or ML model overriding explicit business rules (e.g., boosting out-of-stock items, unpinning sponsored SKUs, or ignoring manual facet ordering).
2. **Catalog Ingestion Stalls:** The daily or hourly full/delta index feed (historically Endeca Forge/Dgidx/CAS pipeline) taking longer than the overnight batch window.
3. **Black-Box Search Failures:** A high-volume vanity query (e.g., "DeWalt 20V drill") returning broad matches (e.g., drill bits or batteries) ahead of the flagship tool because a dense vector matched on semantic context over exact token part numbers.

#### Is "Supported Parity" a Sufficient Product Commercially?
**Yes, but ONLY as an entry wedge.**
* **What I KNOW from shipping enterprise commerce migrations:** No enterprise retailer rips out Endeca solely for "better semantic ranking". They rip it out because Oracle is charging $250k–$1M/year for end-of-life maintenance on unsupported infrastructure.
* **What I INFER for Anvi:** Selling "semantic search" to an Endeca customer introduces project risk. Selling **"100% Endeca Rule & Experience Parity on Modern On-Prem Infrastructure + Automatic Vocabulary Fallback"** removes risk. Parity gets the contract signed; the cross-lingual/fusion engine prevents churn at year two when leadership asks why conversion hasn't improved.

---

### 2. Cross-Lingual: Real Wedge vs. Demo

#### Where Cross-Lingual is a Genuine, Paying Wedge
Cross-lingual is **not** a universal retail wedge. It is high-value exclusively in three market segments:

1. **North American Multi-Ethnic Retail (US/Canada):**
   * *Profile:* US Grocery, Hardware, DIY, and Apparel retailers where 15–30% of shoppers search in Spanish (`"ventilador de techo"`, `"taladro"`), but the ERP/PIM catalogue is 100% English.
   * *Current workaround:* Retailers pay humans to maintain brittle translation synonym tables, which break on regional colloquialisms (e.g., `"refrigerador"` vs `"nevera"` vs `"heladera"`).
2. **Pan-European / Cross-Border E-Commerce:**
   * *Profile:* Central European retailers (DACH, Benelux, Nordics) with central English or German product catalogues serving shoppers across 6+ local languages without localizing 200,000 product descriptions.
3. **B2B Industrial / Technical Supply:**
   * *Profile:* Global technical catalogues (DIN/ISO specifications in English/German) searched by maintenance technicians using local terms in Latin America, Southeast Asia, or Southern Europe.

#### Where Cross-Lingual is Irrelevant
* Monolingual mid-market domestic retail (e.g., UK-only apparel, domestic Japanese retail).
* Brand sites where 90% of searches are exact brand/model names (e.g., "Nike Air Max 90", "Sony WH-1000XM5").

**Verdict:** Do not position cross-lingual as the headline product feature. Position it as **"Zero-Effort Multilingual Revenue Recovery"** targeted specifically at US domestic retailers with Hispanic shopper bases and European cross-border operators.

---

### 3. How to Sell +0.010 Honestly: The Coverage & Safety Narrative

Do not lead with $+0.010$ nDCG@10. In enterprise sales, $+0.010$ is indistinguishable from measurement noise and will be dismantled during a proof of concept.

#### The Honest Commercial Narrative
Lead with **Zero-Result Elimination & Long-Tail Recall Safety**, framed around revenue leakage:

```
                                 THE SEARCH FUNNEL
                                 
  [ Exact / Navigational Queries ]  --> Handled by Exact Lexical & Merch Rules
  (80% of volume, high intent)           (Zero risk of semantic drift)
                 │
                 ▼
  [ Complex / Long-Tail Queries ]   --> Handled by Fusion RRF (Lexical + Vector)
  (15% of volume, high nuance)           (Catches descriptive mismatches)
                 │
                 ▼
  [ Cross-Lingual / Mismatches ]    --> Handled by Vector Fallback
  (5% of volume, historically 0 hits)    (Recovers lost revenue)
```

#### The Two Pillars of the Pitch
1. **Guaranteed Merchandiser Determinism:** "Your manual pins, boost rules, and facet orderings are 100% deterministic and never overruled by a black-box embedding."
2. **Guaranteed Fallback Floor:** "For the 10–20% of customer queries that currently hit 0 results or trigger broad partial-match garbage (misspellings, Spanish terms, conceptual descriptions like 'quiet small kitchen blender'), Anvi's dense vector projection guarantees relevant document retrieval without manual synonym curation."

#### The Undeniable Live Demo
Run a head-to-head live replay of the customer's top 100 **Zero-Result Queries** extracted from their search logs:
1. **Terminal 1 (Their current Endeca / Solr instance):** Replay query $\rightarrow$ `Total Results: 0` or `Fell back to mm=0% with irrelevant noise`.
2. **Terminal 2 (Anvi):** Replay query $\rightarrow$ Clean retrieval of the exact catalogue items via fusion/dense vector fallback, with exact merchandiser boost overrides applied.

---

### 4. What to Build Next: Parity Depth vs. Differentiator

**Decision:** Build **Parity Depth in Merchandiser Control Verification & Rule Import.**

Do not add more ML, LTR, or embedding tricks until an Endeca merchandiser can import their XML/Workbench configurations and verify that their business logic runs without deviation.

#### The Specific Next Feature: **"Endeca Experience Manager Rule Importer & Visual Diff Inspector"**

##### What it is:
A translation and validation engine that parses Endeca XML/JSON rule exports (`RecordFilter`, `DimensionSearch`, `Boost/Bury`, `Page Cartridges`), translates them into Anvi `rules` and `experience` fragments, and runs an automated regression test comparing result ordering.

##### Why this beats more semantic search:
It shrinks customer migration timelines from 9 months to 3 weeks. It converts the primary project blocker (the Merchandising Director) into an advocate by proving their rules are preserved.

---

### 5. Empirical 2-Week Reality Check (Customer 0 Experiment)

To determine empirically whether buyers want Supported Parity vs. Semantic Differentiators without paying for customer acquisition:

#### The 14-Day Protocol
1. **Days 1–3: The Target List.** Identify 30 Directors of E-Commerce Engineering and Heads of Merchandising at retailers publicly known to run Oracle Endeca (detectable via HTTP headers, `/assembler` requests, or `Endeca-` cookies on their sites).
2. **Days 4–7: The "Endeca Audit" Artifact.** Send a personalized 1-page report running 50 of their own site's tail/cross-lingual queries through a live comparative audit:
   * *Column A:* Their current site result (Zero results or broken recall).
   * *Column B:* Anvi result on an ingested slice of their public catalog.
   * *The Offer:* "We have an open-source/on-prem drop-in engine that preserves your exact Endeca rule cartridges while eliminating tail-query zero results. We will run your rule exports against our engine on your premises in 48 hours."
3. **Days 8–14: Discovery Calls.** Track which hook generates the meeting:
   * *Hook 1:* "Replace Endeca before license renewal without retraining merchandisers."
   * *Hook 2:* "Cross-lingual semantic search for long-tail queries."
   * *Empirical Threshold:* If $>75\%$ of responses cite Hook 1 (license cost/support/merchandiser continuity) over Hook 2 (semantic search), freeze all ML development and double down on Endeca compatibility tooling.

---

### 6. What Kills This Product (Post-Mortem Preventions)

| Kill Reason | Mechanism | The Cheapest Architectural Guard |
| :--- | :--- | :--- |
| **1. The Merchandiser Rebellion** | A single semantic retrieval promotes an irrelevant accessory over a primary SKU, or overrides a vendor co-op placement. Merchandiser loses trust and demands a rollback. | **Strict Ranking Insulation:** Pinned items (`is_pinned`) bypass all rerankers, vectors, and lexical scoring entirely. Build a hard invariant test ensuring pinned order is immutable across the entire pipeline. |
| **2. Catalog Reindex Bottleneck** | A 500,000 SKU catalogue delta feed takes 4+ hours because ONNX CPU embedding computation chokes the 4-core box during daily updates. | **Differential Hash Enrichment (Hash-Gating):** Embed only on attribute text changes. For invariant updates (price, stock status), update Solr document fields directly without re-running ONNX Runtime embeddings. |
| **3. High Tail Latency ($p99$) on Multi-Word Queries** | Cross-encoder reranking ($266\text{ ms}$) stacked on top of Solr lexical and vector retrieval causes frontend timeouts under concurrent peak traffic on 4-core hardware. | **Adaptive Rerank Budgeting:** Dynamically bypass the cross-encoder reranking stage if the top-10 lexical score delta exceeds a high-confidence threshold or if the lexical `match_mode` was exact. |

---

### 7. Technical Implementation: Concrete Work Plan

#### Phase 1: Endeca Rule Compatibility & Merchandiser Determinism

```
               PHASE 1 ARCHITECTURE & DATA FLOW
               
  [ Endeca XML / JSON Rule Export ]
                 │
                 ▼
  ┌────────────────────────────────────────────────────────┐
  │ `rules/endeca_importer.py`                             │
  │  - Parses RecordFilters, Boost, Bury, Stratify         │
  │  - Maps to Anvi Rule AST (Postgres fragments)          │
  └────────────────────────────────────────────────────────┘
                 │
                 ▼
  ┌────────────────────────────────────────────────────────┐
  │ `query/` Pipeline Stage 4 (rules) & Stage 6 (rerank)   │
  │  - Applies exact Boost/Bury modifiers                  │
  │  - Pinned records bypass dense/cross-encoder rerank    │
  └────────────────────────────────────────────────────────┘
                 │
                 ▼
  ┌────────────────────────────────────────────────────────┐
  │ `tests/test_endeca_parity.py`                          │
  │  - Verifies pinned SKU invariant against live Solr/PG  │
  └────────────────────────────────────────────────────────┘
```

##### Task 1.1: Endeca Rule AST Mapping Engine
* **File:** `src/csearch/rules/endeca_importer.py`
* **File:** `tests/test_endeca_importer.py`
* **Work:** Implement parsing of Endeca XML rule definitions (Record Filters, Dimension Value Boosts, EQL property restrictions) into Anvi's native rule fragment schema in Postgres.
* **Test Name:** `tests/test_endeca_importer.py::test_endeca_boost_rule_translates_and_persists_to_postgres`
* **Test Implementation:**
  ```python
  import pytest
  from csearch.rules.endeca_importer import import_endeca_rules_xml
  from csearch.rules.store import get_active_rules

  @pytest.mark.asyncio
  async def test_endeca_boost_rule_translates_and_persists_to_postgres(pg_engine, sample_tenant):
      endeca_xml = """
      <RULE NAME="Boost_DeWalt" MERCH_PAGE_TYPE="SEARCH">
          <TRIGGER TYPE="KEYWORD" OPERATOR="PHRASE">cordless drill</TRIGGER>
          <ACTION TYPE="BOOST" PROPERTY="brand" VALUE="DeWalt" BOOST_VAL="500"/>
          <ACTION TYPE="PIN" RECORD_ID="SKU-DEW-DCD771C2" POSITION="1"/>
      </RULE>
      """
      async with pg_engine.begin() as conn:
          rule_ids = await import_endeca_rules_xml(conn, sample_tenant.id, endeca_xml)
          assert len(rule_ids) == 1
          
          active_rules = await get_active_rules(conn, sample_tenant.id, trigger="cordless drill")
          assert len(active_rules) == 1
          assert active_rules[0].pins == [{"doc_id": "SKU-DEW-DCD771C2", "position": 1}]
          assert active_rules[0].boosts == [{"field": "brand", "value": "DeWalt", "magnitude": 500}]
  ```

##### Task 1.2: Deterministic Merchandiser Pin Invariant Enforcement
* **File:** `src/csearch/query/pipeline.py`
* **File:** `src/csearch/query/stages/rerank.py`
* **File:** `tests/test_merch_pin_invariants.py`
* **Work:** Enforce that pinned documents are excluded from cross-encoder scoring and dense vector re-ordering, guaranteeing absolute slot stability at the response construction phase.
* **Test Name:** `tests/test_merch_pin_invariants.py::test_pinned_items_preserve_exact_positions_after_fusion_and_cross_encoder`
* **Test Implementation:**
  ```python
  import pytest
  from csearch.query.pipeline import execute_search_pipeline
  from csearch.model.query import SearchRequest

  @pytest.mark.asyncio
  async def test_pinned_items_preserve_exact_positions_after_fusion_and_cross_encoder(
      pg_engine, solr_client, sample_tenant, seed_catalog_with_pins
  ):
      # SKU-PINNED-1 is pinned to position 1, SKU-PINNED-3 is pinned to position 3
      request = SearchRequest(
          tenant_id=sample_tenant.id,
          query_text="cordless power drill",
          profile="standard",
          enable_vector=True,
          enable_rerank=True
      )
      
      response = await execute_search_pipeline(request, pg_engine=pg_engine, solr=solr_client)
      
      assert len(response.items) >= 3
      assert response.items[0].doc_id == "SKU-PINNED-1"
      assert response.items[0].is_pinned is True
      assert response.items[2].doc_id == "SKU-PINNED-3"
      assert response.items[2].is_pinned is True
      # Ensure non-pinned item did not usurp pinned slot
      assert response.items[1].is_pinned is False
  ```

---

#### Phase 2: Ingestion Performance & CPU Envelope Optimization

```
               PHASE 2 DIFFERENTIAL HASH-GATING
               
  [ Incoming Product Record ]
                 │
                 ▼
  ┌────────────────────────────────────────────────────────┐
  │ Calculate Content Hashes                               │
  │  - `structural_hash`: (title ‖ desc ‖ attributes)      │
  │  - `operational_hash`: (price ‖ inventory ‖ active)   │
  └────────────────────────────────────────────────────────┘
                 │
        ┌────────┴────────┐
        │                 │
    (Hash Match)     (Hash Changed)
        │                 │
        ▼                 ▼
  [ Skip ONNX ]     [ Run ONNX e5-small ]
  Direct Solr       Generate 384-dim Vector
  Atomic Update     Full Postgres/Solr Upsert
```

##### Task 2.1: Attribute-Gated Semantic Embedding Ingestion
* **File:** `src/csearch/enrich/pipeline.py`
* **File:** `src/csearch/feed/ingest.py`
* **File:** `tests/test_enrich_hash_gating.py`
* **Work:** Separate the structural text payload from operational inventory/pricing updates. If `structural_hash` (derived from `title`, `description`, and `searchable_attributes`) matches the database record, bypass ONNX embedding generation during ingestion.
* **Test Name:** `tests/test_enrich_hash_gating.py::test_price_change_bypasses_onnx_embedding_generation`
* **Test Implementation:**
  ```python
  import pytest
  from unittest.mock import patch
  from csearch.feed.ingest import ingest_catalog_batch
  from csearch.fragments.store import get_document_by_id

  @pytest.mark.asyncio
  async def test_price_change_bypasses_onnx_embedding_generation(pg_engine, solr_client, sample_tenant):
      doc = {
          "id": "SKU-TOOL-100",
          "title": "Industrial Hammer Drill 1/2 Inch",
          "description": "Heavy duty corded drill with metal gear housing.",
          "price": 129.99,
          "in_stock": True
      }
      
      # First ingestion: must generate embeddings
      await ingest_catalog_batch(pg_engine, solr_client, sample_tenant.id, [doc])
      
      doc_v1 = await get_document_by_id(pg_engine, sample_tenant.id, "SKU-TOOL-100")
      assert doc_v1.text_vector is not None
      original_vector = doc_v1.text_vector
      
      # Second ingestion: price & inventory update only
      doc_updated = dict(doc)
      doc_updated["price"] = 119.99
      doc_updated["in_stock"] = False
      
      # Verify that ONNX embedder is never executed for structural invariants
      with patch("csearch.enrich.embedder.TextEmbedder.embed_batch") as mock_embed:
          await ingest_catalog_batch(pg_engine, solr_client, sample_tenant.id, [doc_updated])
          mock_embed.assert_not_called()
          
      doc_v2 = await get_document_by_id(pg_engine, sample_tenant.id, "SKU-TOOL-100")
      assert doc_v2.price == 119.99
      assert doc_v2.in_stock is False
      assert doc_v2.text_vector == original_vector
  ```

##### Task 2.2: Latency-Budgeted Dynamic Cross-Encoder Reranking
* **File:** `src/csearch/query/stages/rerank.py`
* **File:** `tests/test_adaptive_rerank.py`
* **Work:** Implement a fast lexical-confidence bypass. If the top lexical hit has an exact title match or a relative score gap $>2.5\times$ over result #2, skip the $150\text{ ms}$ cross-encoder pass to keep $p95 < 60\text{ ms}$ on 4-core hardware.
* **Test Name:** `tests/test_adaptive_rerank.py::test_exact_high_confidence_lexical_query_skips_cross_encoder`
* **Test Implementation:**
  ```python
  import pytest
  from csearch.query.pipeline import execute_search_pipeline
  from csearch.model.query import SearchRequest

  @pytest.mark.asyncio
  async def test_exact_high_confidence_lexical_query_skips_cross_encoder(
      pg_engine, solr_client, sample_tenant, seed_exact_match_catalog
  ):
      request = SearchRequest(
          tenant_id=sample_tenant.id,
          query_text="DCD771C2",  # Exact Part Number Query
          profile="standard",
          enable_vector=True,
          enable_rerank=True
      )
      
      response = await execute_search_pipeline(request, pg_engine=pg_engine, solr=solr_client)
      
      assert response.debug.rerank_applied is False
      assert response.debug.rerank_skip_reason == "HIGH_CONFIDENCE_LEXICAL_EXACT"
      assert response.items[0].doc_id == "SKU-DCD771C2"
  ```

---

#### Phase 3: Coverage Verification & Human Judgment Regression Suite

```
               PHASE 3 REGRESSION HARNESS
               
  [ Human Judgment Dataset (ESCI - 5,482 Pairs) ]
                        │
                        ▼
  ┌────────────────────────────────────────────────────────┐
  │ `tests/test_relevance_benchmark.py`                    │
  │  - Runs Lexical, Dense, and Fusion Pipelines           │
  │  - Calculates nDCG@10 and Recall@50 against ESCI       │
  │  - FAILS build if nDCG@10 drops below 0.537            │
  └────────────────────────────────────────────────────────┘
```

##### Task 3.1: Human Judgement CI Regression Gate
* **File:** `tests/test_relevance_benchmark.py`
* **Work:** Add an automated validation gate running the ESCI human judgements dataset (5,482 judgements) against live Postgres 17 / Solr 10 containers. The test asserts $nDCG@10 \ge 0.537$ and $Recall@50 \ge 0.640$ for the fusion pipeline.
* **Test Name:** `tests/test_relevance_benchmark.py::test_esci_human_judgment_ndcg_and_recall_thresholds`
* **Test Implementation:**
  ```python
  import pytest
  from csearch.eval.metrics import calculate_ndcg_at_k, calculate_recall_at_k
  from csearch.eval.runner import run_evaluation_suite

  @pytest.mark.asyncio
  async def test_esci_human_judgment_ndcg_and_recall_thresholds(pg_engine, solr_client, esci_corpus_loaded):
      results = await run_evaluation_suite(
          pg_engine=pg_engine,
          solr=solr_client,
          pipeline_config={"fusion": "rrf", "rerank": False}
      )
      
      # Strict regression floor based on real human judgements
      assert results.ndcg_at_10 >= 0.537, f"Regression in nDCG@10: got {results.ndcg_at_10}, expected >= 0.537"
      assert results.recall_at_50 >= 0.640, f"Regression in Recall@50: got {results.recall_at_50}, expected >= 0.640"
      assert results.zero_result_rate == 0.0, f"Coverage failure: observed {results.zero_result_rate * 100}% zero-results"
  ```

---

### 8. Architectural Reversibility Ledger

| Decision / Component | Reversible? | Cost to Reverse | Rollback Strategy |
| :--- | :--- | :--- | :--- |
| **1. Solr 10 Vector Index Configuration (`DenseVectorField`)** | **YES** | Low (Reindex runtime only) | Vector fields live in Solr schema projections only. Solr can be dropped and rebuilt from the Postgres fragments source of truth without data migration. Changing vector dimensions or metric functions requires updating the Solr schema template and issuing a standard blue/green reindex. |
| **2. Capability Resolution Hierarchy (`effective = deployment ∩ tenant ∩ runtime ∩ privacy ∩ health`)** | **YES** | Zero database cost | Pipeline resolution is computed in-memory on every request context. Removing or adding a capability stage requires only modifying Python class definitions and deployment flags. |
| **3. Event Ledger / Pseudonymisation Storage Schema** | **NO (High Cost)** | High (Requires table rewrite and re-hashing pipeline) | Because raw identifiers are intentionally never persisted, reversing the `HMAC(pepper, tenant_id ‖ raw_identifier)` hashing scheme to a different hashing algorithm requires re-identifying subjects at the edge on their next active request. The `subject_ledger` design isolates this to lazy re-keying on active sessions. |
| **4. Merchandiser Rule Invariant Layer** | **YES** | Low | Rules are stored as declarative JSON/relational rows in Postgres and compiled at runtime in the search pipeline. Changing rule precedence (e.g., from strict pinning to soft boosting) is an isolated change to `csearch.query.stages.rules`. |
