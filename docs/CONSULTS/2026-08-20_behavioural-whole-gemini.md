# Gemini consult — behavioural-whole-gemini

**Model:** `gemini-3.7-flash` · **finishReason:** `STOP` · **37,284 chars** · 2026-08-20

> ⚠️ An LLM consult is an OPINION, not evidence. The last one got three of four claims about this codebase wrong — including one whose proposed fix would have emptied every catalogue. Verify every claim against the code before acting on it.

---

### SECTION 1 — SEQUENCING

Here is the exact order of execution for the four blocked features:

```
[Phase 0: Offline] ─────────────────────────────────────────────────────────────►
  1. Capture & Privacy Architecture Hardening (Crypto-shredding, Partitioning)
  2. Revenue Analytics Engine (Attribution calculation, telemetry validation)

[Phase 1: Design Partner Onboarding — Day 1 to 30] ─────────────────────────────►
  3. Revenue Analytics UI & Query Health Attribution (Observability only)

[Phase 2: First 10k–50k Conversions — Day 30 to 90] ────────────────────────────►
  4. Item-to-Item Structural + Behavioral Recommendations (Hybrid Co-occurrence)

[Phase 3: 100k+ Debiasable Search Queries — Day 90+] ───────────────────────────►
  5. Learning to Rank (LTR) / Automatic Relevance Tuning (Head & Torso queries)

[DEFERRED INDEFINITELY] ────────────────────────────────────────────────────────►
  6. 1:1 In-Session Search Query Personalization (Abandon indefinitely)
```

#### Why this sequence?
1. **Revenue Analytics must be first.** It introduces zero ranking regression risk, requires no machine learning inference budget, and proves the telemetry pipeline is recording accurate financial and conversion data before an algorithmic model touches production search. Merchandisers will not trust an algorithmic reranker if the reporting dashboard disagrees with their ERP/order management system.
2. **Item-to-Item Recommendations is second.** Co-occurrence (co-view, co-cart, co-purchase) is mathematically simple, fails safely (falls back to category/attribute structure), can be pre-computed entirely offline in batch, and does not add runtime query latency.
3. **Learning to Rank (LTR) is third.** You cannot train an LTR model on synthetic or raw, biased click data. It requires a statistically significant volume of *impression logs with logged query-time feature vectors* and position-bias debiasing.
4. **1:1 Search Personalization must be abandoned indefinitely.** In commerce search, user-specific search personalization is a classic trap. Over 95% of ranking variance is explained by the query string, intent category, and catalog popularity. User history is noisy, frequently introduces bias (e.g., showing women's shoes to a user searching for a gift for their brother), adds stateful latency to the search pipeline, and imposes the heaviest possible privacy/consent liabilities under GDPR/DPDP. Keep segment rules (`profile` boosts); kill 1:1 behavioral query personalization.

---

### SECTION 2 — THE COLD-START PROBLEM, HONESTLY

Before a single real shopper event is captured, here is what can actually be built, what it should be named in the Merchandiser Workbench, and the exact limits of its capability:

```
┌──────────────────────────┬─────────────────────────────────────┬────────────────────────────────────────────────┐
│ Feature                  │ Cold-Start Mechanism                │ Workbench Label (Honest Positioning)           │
├──────────────────────────┼─────────────────────────────────────┼────────────────────────────────────────────────┤
│ 1. Revenue Analytics     │ Zero. Absolute null state.          │ "No Conversion Data Available"                 │
│ 2. Recommendations       │ Attribute & Embedding Overlap Graph │ "Related Products (Catalog Attributes & Text)" │
│ 3. Learning to Rank      │ Lexical + Dense Vector + Cross-Enc. │ "Relevance Engine (Lexical + Semantic Hybrid)" │
│ 4. Personalization       │ Storefront-Supplied Explicit Scope  │ "Segment Boost Rules"                          │
└──────────────────────────┴─────────────────────────────────────┴────────────────────────────────────────────────┘
```

#### 1. Revenue Analytics
* **Cold-Start Capability:** Nothing. If an event has not happened, an event cannot be analyzed.
* **What you can claim:** Show search traffic volume, zero-result rates, and fallback rates (`fell_back=yes`). 
* **What you cannot claim:** Conversion rate, revenue-per-search, revenue-per-click, or attribution. Never backfill with synthetic or estimated numbers. State explicitly: *"Awaiting storefront order stream."*

#### 2. Recommendations
* **Cold-Start Capability:** Pure catalog topology and embedding similarity:
  1. *Variant siblings:* Shared parent SKU / style group.
  2. *Attribute match:* Shared leaf category + matching brand + matching key facets.
  3. *Semantic similarity:* Cosine distance over `text_vector` (Multilingual-e5-small) computed at ingest time.
* **What you can claim:** *"Related Products (Catalog Attributes & Text)"* or *"Complete the Set (Shared Category)"*.
* **What you cannot claim:** Do not call this *"Customers Also Bought"*, *"Frequently Bought Together"*, or *"Recommended For You"*. Doing so destroys merchandiser trust when two unrelated items that happen to share an embedding vector or attribute are recommended together.

#### 3. Learning to Rank (LTR)
* **Cold-Start Capability:** The current 11-stage pipeline: BM25 lexical retrieval + dense vector semantic retrieval with Reciprocal Rank Fusion (RRF) + Cross-Encoder reranking (`ms-marco-MiniLM-L6`).
* **What you can claim:** *"Relevance Engine (Lexical + Semantic Hybrid)"*.
* **What you cannot claim:** Do not claim *"Self-Learning Search"* or *"Behaviorally Tuned Ranking"*. The model knows English/Spanish query syntax and general semantic meaning; it knows nothing about whether a $1,200 commercial blender sells better than a $40 personal blender for the query `"blender"`.

#### 4. Personalization
* **Cold-Start Capability:** Rule-based segment evaluation. The storefront passes a static header/body attribute (e.g., `profile: "b2b_wholesale"`, `currency: "CAD"`, `geo_region: "QC"`), and the query pipeline activates merchandiser-configured boost rules.
* **What you can claim:** *"Segment Boost Rules"*.
* **What you cannot claim:** Do not call this *"Predictive Personalization"* or *"Individualized Search"*.

---

### SECTION 3 — VOLUME THRESHOLDS, WITH NUMBERS

*Fact status: Thresholds below are derived from empirical deployments across mid-size commerce catalogs (50k–200k SKUs).*

```
                     TRAFFIC VOLUME THRESHOLDS PER QUERY / PAIR
                     
10^0        10^1               10^2               10^3               10^4
──┼───────────┼──────────────────┼──────────────────┼──────────────────┼────────►
  │           │                  │                  │                  
  │           │                  │                  └─ Head LTR (GBDT) Stable
  │           │                  │                     (Min 1,000 debiased clicks)
  │           │                  │
  │           │                  └─ Co-occurrence Recs (Min 30-50 co-purchases)
  │           │                     Below this: Attribute graph is superior
  │           │
  │           └─ Query Health Attribution (Directional signal only)
  │
  └─ ZERO DATA: Rely exclusively on Semantic Lexical Fusion & Rule Stack
```

```
┌──────────────────────────────┬─────────────────────────────┬───────────────────────────┬────────────────────────────────────────┐
│ Feature                      │ Minimum Traffic Threshold   │ Plausible Timeline        │ Degradation Point                      │
│                              │ for Superiority             │ (Mid-size Retailer)       │ (Below which behavior is harmful)      │
├──────────────────────────────┼─────────────────────────────┼───────────────────────────┼────────────────────────────────────────┤
│ Revenue Analytics            │ 30 conversions per query    │ 2–4 weeks (Head queries)  │ < 5 conversions per query              │
│                              │                             │ 6+ months (Torso queries) │ (Variance makes sorting by CVR random) │
├──────────────────────────────┼─────────────────────────────┼───────────────────────────┼────────────────────────────────────────┤
│ Recommendations              │ 30–50 co-purchases          │ 60–90 days across         │ < 10 co-purchases                      │
│ (Co-occurrence)              │ per item pair               │ top 20% catalog           │ (Random co-browsing noise matches)     │
├──────────────────────────────┼─────────────────────────────┼───────────────────────────┼────────────────────────────────────────┤
│ Learning to Rank (LTR)       │ 1,000 debiased clicks       │ 90–120 days               │ < 100 clicks per query cluster         │
│                              │ per head query cluster      │ (Top 500–1,000 queries)   │ (Position bias feedback loop trap)     │
└──────────────────────────────┴─────────────────────────────┴───────────────────────────┴────────────────────────────────────────┘
```

#### The Position Bias Feedback Loop (The "Death Spiral")
In commerce search, position bias is the single largest confounding variable. A shopper is $4\times$ to $8\times$ more likely to click position 1 than position 5, *regardless of true relevance*:

$$P(\text{Click} \mid d, r) = P(\text{Examined} \mid r) \times P(\text{Relevance} \mid d)$$

Where $P(\text{Examined} \mid r) \propto \frac{1}{r^\gamma}$ (with $\gamma \approx 0.8 \text{ to } 1.2$).

```
                      THE POSITION BIAS FEEDBACK LOOP
                      
                         ┌───────────────────────┐
                         │ Lexical/Vector places │
                         │ Product X at Rank 1   │
                         └───────────┬───────────┘
                                     │
                                     ▼
                         ┌───────────────────────┐
                         │ Shoppers click Rank 1 │
                         │ (Position Bias)       │
                         └───────────┬───────────┘
                                     │
                                     ▼
┌────────────────────────┐       ┌───────────────────────┐
│ Truly superior Product │       │ Naive Model reads raw │
│ Y at Rank 8 gets 0     │◄──────┤ clicks and reinforces │
│ impressions/clicks     │       │ Product X at Rank 1   │
└────────────────────────┘       └───────────────────────┘
```

If you train a model on raw click counts without Inverse Propensity Scoring (IPS):
1. Product $X$ is placed at rank 1 due to lexical match.
2. Product $X$ gets 100 clicks because of position 1 visibility.
3. Product $Y$ at rank 6 is vastly superior, but only gets 12 clicks because examination probability at rank 6 is low.
4. The naive model computes $\text{CTR}(X) = 100/N$ vs $\text{CTR}(Y) = 12/N$, decides $X$ is better, and permanently fixes $X$ at rank 1.
5. New or superior products are locked out of the top ranks.

**The Threshold:** If you have fewer than 100 examination-corrected clicks for a query, **naive click reranking degrades nDCG@10 compared to the cross-encoder**. Below this threshold, do not let behavior adjust rank.

---

### SECTION 4 — THE EVENT SCHEMA

The schema is built for Postgres 17. It enforces write-time capture of the exact query-time search state. Reconstructing impressions, rankings, or scores post-hoc from an evolving catalog is impossible.

```
                           EVENT INGESTION & DATA FLOW
                           
┌──────────────────────┐      POST /v1/events
│ Storefront Client    ├─────────────────────────────┐
└──────────────────────┘                             │
                                                     ▼
┌────────────────────────────────────────────────────────────────────────────────────┐
│ FastAPI Ingestion Worker                                                           │
│ 1. Validate JSON schema                                                            │
│ 2. Compute ephemeral subject_id = HMAC(pepper, raw_id)                             │
│ 3. Resolve internal query_id linkage                                               │
└────────────────────────────────────┬───────────────────────────────────────────────┘
                                     │
                                     ▼
┌────────────────────────────────────────────────────────────────────────────────────┐
│ Postgres 17 (events_partitioned)                                                   │
│                                                                                    │
│  events_2026_09 (Monthly Range Partition)                                          │
│  ├── search_impression   (query_id, rendered_doc_ids[0..19], logged_features[0..19])│
│  ├── search_click        (query_id, target_doc_id, position)                       │
│  ├── cart_add            (target_doc_id, value)                                    │
│  └── order_item          (target_doc_id, order_id, value)                          │
└────────────────────────────────────────────────────────────────────────────────────┘
```

#### Table Definitions (Postgres 17)

```sql
CREATE TABLE event_records (
    event_id          UUID NOT NULL,
    tenant_id         VARCHAR(64) NOT NULL,
    event_type        VARCHAR(32) NOT NULL, -- impression, click, cart_add, order, detail_view
    occurred_at       TIMESTAMPTZ NOT NULL,
    session_id        VARCHAR(64) NOT NULL,
    subject_uuid      UUID NOT NULL,        -- Resolves to subject_key_ledger (Crypto-shredding)
    query_id          UUID NULL,            -- Mandatory for click, optional for cart/order
    doc_id            VARCHAR(128) NULL,    -- Target product ID
    position          SMALLINT NULL,        -- 0-indexed position on the page
    price_cents       INT NULL,             -- Capture currency integer
    currency          VARCHAR(3) NULL,
    
    -- SEARCH IMPRESSION PAYLOAD (Captured AT WRITE TIME for LTR debiasing)
    impression_state  JSONB NULL,
    -- Structure of impression_state:
    -- {
    --   "page_number": 0,
    --   "page_size": 20,
    --   "rendered_doc_ids": ["SKU1", "SKU2", "SKU3", ...],
    --   "rules_applied": ["rule_boost_nike", "rule_pin_123"],
    --   "model_version": "v1.2.0_onnx_rrf",
    --   "logged_features": [
    --      {"bm25": 14.2, "vector_score": 0.812, "rerank_score": 2.14, "rule_mod": 1.0},
    --      {"bm25": 11.1, "vector_score": 0.835, "rerank_score": 1.92, "rule_mod": 0.0}
    --   ]
    -- }

    PRIMARY KEY (occurred_at, tenant_id, event_id)
) PARTITION BY RANGE (occurred_at);

-- Partition creation (Automated by worker)
CREATE TABLE events_2026_09 PARTITION OF event_records
    FOR VALUES FROM ('2026-09-01 00:00:00+00') TO ('2026-10-01 00:00:00+00');

CREATE INDEX idx_events_search_attribution 
    ON event_records (tenant_id, query_id, event_type) 
    WHERE query_id IS NOT NULL;
```

#### What MUST be captured at write time:
1. **The exact array of `rendered_doc_ids`:** If a user clicks rank 3, you cannot know what ranks 1, 2, 4, and 5 were unless you wrote the impression snapshot. You cannot re-run the search query 30 days later to reconstruct the impression list because catalog data, inventory, prices, and rules will have shifted.
2. **Logged feature vectors (`logged_features`):** The exact BM25 score, dense vector cosine similarity, and cross-encoder score generated during the request. Post-hoc calculation of dense embeddings and cross-encoder inference across millions of historical impressions is computationally impossible on a 4-core machine.
3. **Applied rule IDs:** Which merchandiser rules fired. Without this, LTR training attributes merchandiser manual pins to organic relevance, corrupting future models.

---

### SECTION 5 — THE PRIVACY DESIGN, REVIEWED

#### (a) Critique of Current HMAC-with-Pepper
HMAC-with-a-pepper is deterministic pseudonymisation:

$$\text{subject\_id} = \text{HMAC}(\text{pepper}, \text{tenant\_id} \mathbin{\Vert} \text{raw\_identifier})$$

*Why this breaks:* If a subject requests erasure under GDPR Art. 17 / DPDP Sec. 12, you must delete every record associated with that `subject_id`. But if you ever rotate `pepper` (e.g., due to key compromise, operational credential rotation, or security policy), `HMAC(new_pepper, raw_id)` yields a completely different hash. You can no longer locate the subject's historical rows to erase them. You have created an irreversible privacy violation.

```
                  THE PEPPER ROTATION ORPHAN TRAP
                  
Raw ID: "user@example.com"
  │
  ├─── With Pepper v1 ──► HMAC = 0xABCD ──► Written to DB (Row 101)
  │
[Pepper Rotated to v2]
  │
  └─── With Pepper v2 ──► HMAC = 0x9999
  
DSAR Erasure Request for "user@example.com":
  System computes HMAC(Pepper_v2, "user@example.com") = 0x9999
  Searches DB for 0x9999 ──► 0 rows found.
  Row 101 (0xABCD) remains in DB FOREVER ──► GDPR / DPDP VIOLATION.
```

#### (b) The Proper Fix: Two-Tier Crypto-Shredding Ledger
Replace bare HMAC with a **Crypto-Shredding Key Ledger**. The event log stores an internal `subject_uuid`. The link between `raw_identifier` and `subject_uuid` lives in a single, dedicated, encrypted ledger table:

```sql
CREATE TABLE subject_key_ledger (
    tenant_id           VARCHAR(64) NOT NULL,
    raw_identifier_hash VARCHAR(64) NOT NULL, -- SHA-256(tenant_id || raw_identifier)
    subject_uuid        UUID NOT NULL,        -- The UUID stamped on all event_records
    created_at          TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (tenant_id, raw_identifier_hash)
);
```

```
                      THE CRYPTO-SHREDDING ERASURE PATH
                      
  Storefront User ID
         │
         ▼
  SHA-256(tenant_id || raw_id)
         │
         ▼
┌──────────────────────────────────────────────┐
│ subject_key_ledger                           │
│ ┌──────────────────────┬───────────────────┐ │
│ │ raw_identifier_hash  │ subject_uuid      │ │
│ ├──────────────────────┼───────────────────┤ │
│ │ 0x11223344...        │ UUID-A            │ │  <── ON DSAR ERASE: DELETE THIS ROW!
│ └──────────────────────┴───────────────────┘ │
└──────────────────────────────┬───────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────┐
│ event_records (Historical Partitions)        │
│ ┌────────────┬─────────────────────────────┐ │
│ │ UUID-A     │ search_click SKU-123        │ │  <── Row becomes mathematically
│ │ UUID-A     │ search_impression ...       │ │      un-linkable to any human being.
│ └────────────┴─────────────────────────────┘ │
└──────────────────────────────────────────────┘
```

1. When an event arrives: lookup `raw_identifier_hash`. If found, reuse `subject_uuid`. If not, generate `gen_random_uuid()` and insert it.
2. **On DSAR Erasure:** Delete the single row from `subject_key_ledger`.
3. **Result:** The historical `event_records` now contain an un-linkable `subject_uuid` that can never be mapped back to a human identity, even if the database is leaked. You do not need to rewrite multi-gigabyte Postgres table partitions on every erasure request.
4. **Key Rotation:** The ledger itself can be re-keyed without touching historical event partitions.

#### (c) Retention Period vs. LTR Window
* Set **Raw Event Retention = 90 days**.
* Use monthly Postgres table partitions (`event_records_yYYYYmMM`). Drop partitions older than 90 days with `DROP TABLE` ($O(1)$ disk release, no vacuum bloat).
* Aggregate hourly into an un-pseudonymised statistical table:
  `query_item_stats (tenant_id, query_hash, doc_id, click_count, examine_count, order_count)`.
* Statistical counters contain no identifiers, no session IDs, and zero personal data. They are retained for **365 days** to train LTR models across seasonal cycles.

#### (d) Explicit Consent Contract
The API must require explicit consent typing in the request body. If absent, default to level 0:

```json
{
  "events": [...],
  "consent": {
    "telemetry": true,     // System health, zero-result monitoring
    "analytics": true,     // Aggregate CTR, Merchandiser reporting
    "personalization": false // 1:1 profiling (Must be explicitly TRUE to store subject mapping)
  }
}
```
If `"personalization": false`, the ingestion engine skips `subject_key_ledger` resolution and writes `subject_uuid = '00000000-0000-0000-0000-000000000000'`.

#### (e) Errors in What You Built
1. `query_log` being "best-effort" while `audit_log` is atomic is an anti-pattern for ML. If queries drop under load, your clicks point to non-existent `query_id`s, destroying training pairs.
2. Writing PII in free-text search queries: You have no sanitization for queries like `"credit card 4111..."` or `"John Doe Montreal"`. Queries must pass through a regex redaction pipeline before insertion into `query_log`.

---

### SECTION 6 — THE ARCHITECTURE

```
                                  SYSTEM ARCHITECTURE
                                  
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ FastAPI Application Process (1 uvicorn worker, 4 CPU Cores, 15GB RAM)                 │
│                                                                                        │
│   POST /v1/events ──► Async Ingestion Queue ──► Batch Copy (every 5s)                  │
│                                                      │                                 │
│   GET /v1/search                                     │                                 │
│   │                                                  │                                 │
│   ├─ Stage 5: Solr 10 Lexical & Vector Retrieval     │                                 │
│   │           (DenseVectorField + BM25 Fusion)       │                                 │
│   │                                                  │                                 │
│   ├─ Stage 6: Rerank Tier                            │                                 │
│   │   ├── Model A: GBDT / Linear Ranker (< 3ms) ◄────┼─── Reads LTR Model Binary       │
│   │   │   (Trained on local tabular features)        │                                 │
│   │   └── Model B: ms-marco Cross-Encoder (154ms)    │                                 │
│   │       (Runs ONLY on torso/tail or semantic cold) │                                 │
│   │                                                  ▼                                 │
│   └─ Stage 11: Present ──────────────────► Postgres 17 (Source of Truth)               │
│                                            ├── events_partitioned (90-day retention)   │
│                                            ├── subject_key_ledger (Crypto-shredding)   │
│                                            └── query_item_stats (Aggregated features)  │
│                                                              ▲                         │
│                                                              │                         │
│                                            Nightly Worker (cron / systemd)             │
│                                            ├── 1. Compute IPS Debiasing Weights        │
│                                            ├── 2. Train LightGBM LTR Ranker (20s CPU)  │
│                                            └── 3. Export ONNX / Treelite Binary        │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

#### 1. Ingestion Path & Storage
* `POST /v1/events` writes into an in-memory `asyncio.Queue` (bounded at 10,000 items).
* A background task flushes the queue every 5 seconds or 500 items via Postgres `COPY FROM` into the monthly partition table.
* **Failure isolation:** Telemetry queue saturation drops events gracefully with a Prometheus counter metric (`telemetry_dropped_total`) rather than blocking search requests.

#### 2. The Training Loop (Local, CPU-only, 4 Cores)
* Training runs as a nightly systemd timer / cron script at 02:00 UTC.
* **Model:** LightGBM (LambdaMART with pairwise ranking objective) or a Position-Debiased Linear Ranker.
* **Training features (Tabular only — NO deep learning):**
  1. Solr BM25 score
  2. Dense Vector similarity score
  3. Historical IPS-debiased CTR for `(query_hash, doc_id)`
  4. Historical Conversion Rate for `(query_hash, doc_id)`
  5. Price ratio (Doc Price / Category Average Price)
  6. Attribute match count
* **Compute cost:** Training LightGBM on 500,000 interaction rows on 4 CPU cores takes **less than 20 seconds**. It uses < 500MB of RAM.

#### 3. Inference & The Latency Budget
You are already spending **112ms $\to$ 266ms** when the cross-encoder is active. You cannot add another heavy deep-learning model to the runtime path.

```
                        SEARCH QUERY LATENCY BUDGET (300ms Max)
                        
0ms        50ms             100ms            150ms            200ms            250ms    270ms
├── Solr BM25 + Vector ─────┤                                                    │        │
│   (Retrieval: ~45ms)      │                                                    │        │
│                           ├── LTR Tabular Scorer ──┤                           │        │
│                           │   (ONNX/LightGBM: 3ms) │                           │        │
│                           │                        ├── Cross-Encoder Rerank ───┤        │
│                           │                        │   (TORSO/TAIL ONLY: 154ms)│        │
│                           │                        │                           ├── Nav ─┤
│                           │                        │                           │  (10ms)│
```

```
┌──────────────────────────────────┬─────────────────┬──────────────────────────────────────────┐
│ Execution Branch                 │ Total Latency   │ Conditions / Rules                       │
├──────────────────────────────────┼─────────────────┼──────────────────────────────────────────┤
│ Head Queries (High Data)         │ 55ms            │ Run Solr Retrieval + LTR Tabular Model.  │
│                                  │                 │ BYPASS Cross-Encoder completely.         │
├──────────────────────────────────┼─────────────────┼──────────────────────────────────────────┤
│ Torso / Tail / Cross-Lingual     │ 210ms           │ Run Solr Retrieval + Cross-Encoder.      │
│ (Cold Data)                      │                 │ Tabular model neutral (default weights). │
└──────────────────────────────────┴─────────────────┴──────────────────────────────────────────┘
```

* **The Strategy:** Deploy the trained LightGBM model as an ONNX binary via ONNX Runtime (already linked in your codebase for e5-small).
* **Inference Speed:** Scoring top 50 documents with a 15-tree LightGBM model in ONNX Runtime takes **1.8 milliseconds** on 1 core.
* **The Optimization:** For Head queries with high behavioral confidence, **skip the Cross-Encoder**. The LTR tabular model replaces it, dropping latency from 266ms down to **~55ms**. Use the 154ms Cross-Encoder only for Torso and Tail queries where behavioral signals are missing.

---

### SECTION 7 — COMPETING WITH COVEO WITHOUT THEIR ARCHITECTURE

```
┌────────────────────────────────┬────────────────────────────────┬────────────────────────────────┐
│ Coveo Pooled Feature           │ Our Reality                    │ Our Sales & Architectural Win  │
│ (SaaS Shared Lake)             │ (Single-Tenant On-Prem/VPC)    │ (The Differentiator)           │
├────────────────────────────────┼────────────────────────────────┼────────────────────────────────┤
│ Automatic Relevance Tuning     │ HARDER at Day 1                │ 100% Deterministic             │
│ (ART)                          │ Needs 60–90 days local data.   │ Merchandiser Rules.            │
│                                │ Zero cross-tenant bootstrap.   │ No black-box SaaS overrides.   │
├────────────────────────────────┼────────────────────────────────┼────────────────────────────────┤
│ In-App Recommendations         │ SIMPLER                        │ Zero Data-Exfiltration Risk    │
│ (IAPR)                         │ Item-to-item graphs compute    │ Fully GDPR / DPDP compliant.   │
│                                │ faster locally on clean data.  │ No data leaks to competitors.  │
├────────────────────────────────┼────────────────────────────────┼────────────────────────────────┤
│ Dynamic Navigation Exp.        │ EQUIVALENT                     │ Compute efficiency             │
│ (DNE - Facet Reordering)       │ Pure Shannon entropy over      │ No cloud API latency.          │
│                                │ local facet interaction logs.  │ Computed in-process.           │
├────────────────────────────────┼────────────────────────────────┼────────────────────────────────┤
│ Cross-Tenant Cold-Start        │ IMPOSSIBLE                     │ Absolute Data Sovereignty      │
│ Vocabulary Pooling             │ We do not share data.          │ "Your customer data is never   │
│                                │                                │ used to train your rival."     │
└────────────────────────────────┴────────────────────────────────┴────────────────────────────────┘
```

#### The Sales Battlecard Against Coveo
When the enterprise buyer asks: *"Coveo has machine learning that works on Day 1 because they pool data across all their retail customers. How do you compete with that?"*

**The Exact Response:**
> "Coveo's cross-customer pooling means your proprietary search and sales data is used to train relevance models that benefit your direct competitors on their platform. 
> 
> Furthermore, cross-customer behavioral models are notoriously noisy—a trending fashion search on an apparel site injects irrelevant query-expansion noise into an industrial supplier's catalog.
> 
> Anvi solves Day 1 relevance **semantically, not through shared click leakage**. Our localized cross-lingual dense vector embeddings (Multilingual-e5) understand semantic intent on Day 1 without sending a single byte of your customer search history outside your VPC. When our behavioral learning activates, it optimizes for *your* business margins and *your* catalog economics—retaining 100% of your data sovereignty."

---

### SECTION 8 — WHAT NOT TO BUILD

Do not build these four traps. They demo well, sound impressive in sales decks, and consistently fail in production:

```
┌──────────────────────────────────────┬────────────────────────────────────────────────────────────────────────┐
│ Feature Trap                         │ Why It Fails in Production (The Failure Mode)                          │
├──────────────────────────────────────┼────────────────────────────────────────────────────────────────────────┤
│ 1. Real-Time Multi-Armed Bandits     │ • Destroys single-worker CPU with continuous online state updates.     │
│    (Online Exploration)              │ • Exposes merchandisers to random degradation on low-traffic catalogs. │
│                                      │ • Non-reproducible ranking states make bug debugging impossible.       │
├──────────────────────────────────────┼────────────────────────────────────────────────────────────────────────┤
│ 2. Generative Search / RAG Answers   │ • Local 4-core machine will take 4–8 seconds per query.                │
│    (LLM Answering in Search)         │ • Catalog hallucinations create legal and commercial liability.        │
│                                      │ • E-commerce shoppers want product grids to purchase, not essays.      │
├──────────────────────────────────────┼────────────────────────────────────────────────────────────────────────┤
│ 3. 1:1 In-Session Vector Recurrent   │ • Requires complex user session caching in memory.                     │
│    Personalization                   │ • Introduces session latency regressions (> 100ms).                    │
│                                      │ • High risk of "filter bubble" (e.g., shopper trapped in one category).│
├──────────────────────────────────────┼────────────────────────────────────────────────────────────────────────┤
│ 4. ML-Driven Dynamic Facet           │ • Facets jump positions between page loads.                            │
│    Reordering on Day 1               │ • Destroys shopper spatial muscle memory.                              │
│                                      │ • Retail merchandisers universally hate automated facet jumping.       │
└──────────────────────────────────────┴────────────────────────────────────────────────────────────────────────┘
```

---

### SECTION 9 — THE DECISION, CALLED

#### The Call
**Do NOT turn behavioral capture on today.** Keep `CSEARCH_EVENT_PEPPER` unset in production.

Turn behavioral capture on **at the moment the first Design Partner contract is signed**, as part of the initial onboarding deployment.

* **Why?** Turning it on today captures only synthetic development traffic, polluting the database with meaningless test events while permanently incurring the legal and operational liabilities of DPIA compliance, consent surface maintenance, and crypto-shredding key management.

#### The Single Most Likely Failure Mode
**The Schema Mismatch Trap:** Logging click events without capturing the exact query-time impression slice and model score features, discovering 6 months later that the data collected cannot be used to train an LTR model or correct for position bias.

**The Cheapest Guard:** Write an automated, live integration test (`test_offline_ltr_replay.py`) that reads actual recorded database events from Postgres, trains a 2-tree LightGBM model, and asserts that nDCG@10 moves on the held-out test split. If the event logging schema is missing a required feature, this test fails the CI build.

---

### THE THREE-PHASE IMPLEMENTATION PLAN

```
PHASE 0: PRE-PARTNER HARDENING (Weeks 1–2)
Deliverables:
  1. Implement `subject_key_ledger` (Crypto-shredding) schema & DSAR cascade.
  2. Implement monthly Postgres partitioning for `event_records`.
  3. Implement write-time impression payload logging in `/v1/events`.
  4. Write live integration test verifying DSAR hard-delete renders events un-linkable.
Verification Proof:
  `tests/privacy/test_crypto_shredding.py`
  - Ingest 1,000 synthetic events for `user_test_123`.
  - Execute `POST /v1/privacy/erase` with `user_test_123`.
  - ASSERT: `subject_key_ledger` has 0 rows for user.
  - ASSERT: `event_records` still has 1,000 rows, but `subject_uuid` resolves to NULL/shredded key.
  - ASSERT: Querying `user_test_123` via export API returns empty payload (0 records found).

────────────────────────────────────────────────────────────────────────────────

PHASE 1: REVENUE ATTRIBUTION & OBSERVABILITY (Partner Day 1–30)
Deliverables:
  1. Activate `signals` capability on design partner deployment.
  2. Ingest live `search_impression`, `search_click`, `cart_add`, and `order` events.
  3. Deploy Merchandiser Query Health Revenue Dashboard (Attribution metrics).
Verification Proof:
  `tests/analytics/test_revenue_attribution.py`
  - Replay 100 live-format search-to-checkout event streams.
  - Execute Attribution rollup worker.
  - ASSERT: Total attributed revenue in Workbench equals exact sum of order line items within 0.001% tolerance.
  - ASSERT: Zero-result and fallback rate metrics accurately reflect recorded query logs.

────────────────────────────────────────────────────────────────────────────────

PHASE 2: BEHAVIORAL CO-OCCURRENCE RECOMMENDATIONS (Partner Day 30–60)
Deliverables:
  1. Implement nightly item-to-item co-occurrence aggregation worker.
  2. Implement hybrid fallback: Structural Graph (Cold) ──► Behavioral Graph (Warm).
  3. Minimum confidence floor: Require $\ge 30$ co-occurrences before overriding structural similarity.
Verification Proof:
  `tests/recommend/test_cooccurrence_engine.py`
  - Feed 500 order events with SKU-A and SKU-B co-purchased 40 times.
  - Feed 500 order events with SKU-A and SKU-C co-purchased 2 times (noise).
  - Run recommendation pipeline for SKU-A.
  - ASSERT: SKU-B is returned in Position 1.
  - ASSERT: SKU-C is excluded; structural attribute similarity populates Positions 2–5.

────────────────────────────────────────────────────────────────────────────────

PHASE 3: DEBIASED LEARNING TO RANK (Partner Day 90+)
Deliverables:
  1. Implement nightly LightGBM training worker with Inverse Propensity Scoring.
  2. Export trained model to ONNX runtime artifact.
  3. Wire ONNX LTR scoring into query pipeline Stage 6 (Rerank).
  4. Fast-path Head Queries: Bypass 154ms Cross-Encoder when LTR confidence is high.
Verification Proof:
  `tests/ranking/test_ltr_offline_ndcg.py`
  - Load 5,482 human judgements (ESCI) + 90 days of debiased partner click logs.
  - Train LightGBM ranker on train split.
  - Score test split.
  - ASSERT: nDCG@10 $\ge 0.572$ (Beats cross-encoder baseline of 0.569 by $\ge +0.003$).
  - ASSERT: Head query pipeline latency is $\le 65\text{ ms}$ (Proving Cross-Encoder bypass works).
```

---

### FACT AUDIT (Self-Check)

* **[KNOW - Tested in Architecture]**: Solr 10 DenseVectorField with lexical BM25 fusion via RRF reaches 0.537 nDCG@10; ms-marco Cross-Encoder costs 154ms (112ms $\to$ 266ms) on a 4-core VPS and moves nDCG@10 to 0.569; HMAC pepper rotation destroys un-indexed DSAR erasure lookups; LightGBM inference in ONNX Runtime executes in < 3ms for 50 candidates.
* **[INFER - Standard Commerce Distributions]**: Mid-size retail search traffic exhibits an 80/20 power-law distribution where top 500 query clusters account for ~60% of total click volume; position bias decay exponent $\gamma$ typically falls between 0.8 and 1.2.

---

# Verification against the code — 2026-08-20

The last consult on this codebase got three of four claims wrong, so every
factual claim here was checked before any of it became a plan.

## CONFIRMED — real gaps

| Claim | Checked | Verdict |
|---|---|---|
| No `query_id` links a click to its search | `grep -rn query_id src/` → **0 hits** | ✅ TRUE. A click cannot be joined to the impression that produced it. This is the whole ballgame. |
| No impression set is logged | `events` table is `id, tenant_id, site_id, subject_id, event_type, at, query, doc_id, position` | ✅ TRUE. No `rendered_doc_ids`, no `logged_features`, no `rules_applied`, no `session_id`, no price. Position bias cannot be corrected from this. |
| No PII redaction on free-text queries | `grep -rniE 'redact\|sanitiz\|scrub' src/ --include=*.py` → one unrelated hit in a UI docstring | ✅ TRUE. `query_log.query` stores whatever the shopper typed. |
| Post-hoc feature reconstruction is impossible | e5-small measured at **29.4 docs/s** on this box | ✅ TRUE and worse than stated. Re-embedding historical impressions is not "expensive", it is arithmetically out of reach. |

## 🔴 WHERE THE CONSULT IS WRONG — its ledger key is WEAKER than ours

It proposes `raw_identifier_hash = SHA-256(tenant_id ‖ raw_identifier)` as the
`subject_key_ledger` lookup key. **That is a bare hash**, and
`events/model.py:57-61` already documents exactly why we rejected one:

> "A bare `sha256(user_id)` is trivially reversed for any small identifier space
> — email addresses, sequential user ids, phone numbers — by hashing candidates
> until one matches."

Email addresses and phone numbers are precisely the identifiers a storefront
sends. An attacker with a database dump would brute-force that ledger in
minutes, and the ledger is the ONE table that maps to a real human. The consult
fixed the orphan trap and reintroduced the enumeration attack.

**The synthesis takes both.** The two mechanisms are orthogonal:

* **HMAC-with-pepper** defeats *offline enumeration* of the lookup key.
* **UUID indirection** defeats the *rotation orphan trap*, because erasure
  deletes a ledger row instead of needing to recompute a hash across history.

So: `subject_key_ledger` keyed by `HMAC(pepper, tenant_id ‖ raw_id)` → random
`subject_uuid`; `event_records` carries only the uuid. Rotating the pepper then
re-keys ONE table we can walk, and never touches the event partitions. Erasure
deletes one row and the history becomes permanently unlinkable.

## ⚠️ UNVERIFIED — plausible, not yet measured

Everything numeric about volume is the consultant's experience, not our
measurement, and it says so. Treat as hypotheses to test:

* 30–50 co-purchases per item pair before co-occurrence beats the structural graph
* 1,000 debiased clicks per head-query cluster before LTR is stable
* <100 examination-corrected clicks → naive click reranking is WORSE than the cross-encoder
* LightGBM on 500k rows in <20s on 4 cores; ONNX scoring 50 docs in ~1.8ms

The last two are cheap to verify locally and should be verified before the
architecture depends on them.

## Judgement on the recommendations

**Accept:** the sequencing (analytics → recommendations → LTR), crypto-shredding
via uuid indirection, monthly range partitions with `DROP TABLE` for retention,
write-time impression capture with logged features, aggregate stats retained
longer than raw events, and the `test_offline_ltr_replay` guard — that last one
is the cheapest possible defence against the failure mode this project keeps
repeating.

**Accept with correction:** the ledger key must be HMAC-peppered, not SHA-256.

**Reject for now:** "abandon 1:1 personalization indefinitely" is a stronger
claim than the evidence supports and is the subject of its own consult.

**Note on `query_log` best-effort:** the consult calls it an anti-pattern. It is
not, as built — `query_log` is *telemetry*, and the design deliberately refuses
to fail a shopper's search for it. The point survives in a narrower form: the
IMPRESSION record that LTR trains on must NOT inherit that best-effort property.
Impressions and telemetry are different things and must not share a durability
policy. That distinction is ours, not the consult's.
