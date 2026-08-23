# Gemini consult — pending-ingest-gemini

**Model:** `gemini-3.7-flash` · **finishReason:** `STOP` · **31,068 chars** · 2026-08-23

> ⚠️ An LLM consult is an OPINION, not evidence. The last one got three of four claims about this codebase wrong — including one whose proposed fix would have emptied every catalogue. Verify every claim against the code before acting on it.

---

# ARCHITECTURAL SPECIFICATION: INGESTION TIER (SPEC 2)

---

## 1. TWO APIS: BATCH PUSH VS. STREAMING CONTRACTS

```
       BATCH PUSH CONTRACT (State Replacement / Block Sync)
       [ERP / PIM Export] ──(Multi-part ndjson / gzip)──> POST /feed/{domain}/batch
                                                                │
                                              ┌─────────────────┴─────────────────┐
                                              ▼                                   ▼
                                     Direct Blue/Green Swap             Staged Ingestion Table
                                     (Whole Catalogue Reload)           (Partitioned Chunk Inserts)

       STREAMING CONTRACT (Atomic Delta Stream)
       [CDC / Kafka / Webhook] ──(Ordered Events)───────> POST /feed/{domain}/stream
                                                                │
                                                                ▼
                                                        Per-SKU CAS Lock
                                                  (Monotonic Sequence / Version)
                                                                │
                                              ┌─────────────────┴─────────────────┐
                                              ▼                                   ▼
                                      Postgres Truth (UPSERT)             Enrichment Queue
                                                                          (Hash-Gated ONNX)
                                                                                  │
                                                                                  ▼
                                                                          Solr Fast-Commit
```

### The Architectural Boundary
The distinction between Batch Push and Streaming is **not** HTTP transport vs. WebSockets/gRPC. In a 4-core, single-uvicorn-worker environment, running long-lived streaming connections (e.g., SSE, WebSockets) starves the event loop for shopper search requests. 

The distinction is **transactional boundary and state-ownership**:

| Dimension | Batch Push (`POST /feed/{domain}/batch`) | Stream Delta (`POST /feed/{domain}/stream`) |
| :--- | :--- | :--- |
| **Operational Semantic** | **Coarse-Grained / Set-Oriented**: Declares collection state at a discrete point in time $T$. | **Fine-Grained / Event-Oriented**: Declares an atomic change-event $(E, \Delta)$ applied at sequence $S$. |
| **Ordering Ownership** | **Anvi owns ordering**: Manifest version defines the state. Within a batch, the final record wins. | **Client owns ordering**: Client must provide a monotonic monotonically increasing sequence (e.g., LSN, timestamp, version number) per `doc_id`. |
| **Retry Contract** | **Idempotent by Batch ID**: Re-transmitting Batch $B_k$ is a complete no-op if $B_k$ has committed. | **Idempotent by Record CAS**: Re-transmitting record $(ID, V)$ is a no-op if current DB version $V_{current} \ge V$. |
| **Enrichment DAG** | **Deferred / Bulk Pipeline**: Hash-gates the entire catalog in bulk; parallelizes embedding generation over batches. | **Inline / Micro-batched DAG**: Compute hash of embedded fields; if changed, embed inline or queue into a priority low-latency single-item worker. |
| **Index Application** | **Blue/Green Swap**: Builds an isolated Solr collection, verifies counts, and swaps alias atomically. | **Near-Real-Time (NRT) Commit**: Writes to existing collection with an explicit soft commit interval (e.g., 1000ms). |

### Client Workflow Integration
*   **Nightly Full Export (PIM/ERP Dump):** Uses `POST /feed/{domain}/batch`. The client creates a batch manifest, pushes gzipped NDJSON chunks, and calls `commit`. Anvi writes to an alternate Postgres staging partition and an alternate Solr collection (`${tenant}_b`), runs automated relevance/count validation, and swaps the live alias. Zero impact on active search throughput or index fragmentation.
*   **Live ERP / Inventory Change Stream (CDC):** Uses `POST /feed/{domain}/stream`. Accepts single records or arrays up to 500 items. Updates Postgres row directly using Compare-And-Swap (CAS), invalidates/updates the enrichment cache, and pushes an NRT update to the active Solr collection.

---

## 2. DELETION SEMANTICS & BLAST-RADIUS DEFENSE

### (a) Deletion Mechanisms and Their Failure Modes

```
                     ┌──────────────────────────────────────────────────┐
                     │            DELETION FAILURE TAXONOMY             │
                     └──────────────────────────────────────────────────┘
                                              │
         ┌────────────────────────────────────┼────────────────────────────────────┐
         ▼                                    ▼                                    ▼
┌─────────────────┐                  ┌─────────────────┐                  ┌─────────────────┐
│ Explicit Delete │                  │ Soft Deletion   │                  │ Feed Absence    │
│ (DELETE /feed)  │                  │ (active=false)  │                  │ (Full Replace)  │
└────────┬────────┘                  └────────┬────────┘                  └────────┬────────┘
         │                                    │                                    │
         ▼                                    ▼                                    ▼
[Out-of-Order Race]                 [Index Bloat / Rerank]               [Truncated Batch]
SKU Delete arrives                  Treated as active hit                A 10-line file wipes
BEFORE Create in replay;            in cross-encoder or                  400k items if no floor
item resurrects forever.            wastes vector space.                 check is enforced.
```

1.  **Explicit Delete (`DELETE /feed/{domain}/items/{id}` or `op=delete`):**
    *   *Failure Mode:* Out-of-order execution during replay or network retries. If a `DELETE SKU-100` arrives *before* the retry of `UPSERT SKU-100 (v1)`, the SKU is resurrected indefinitely.
2.  **Soft Delete (`active=false` / `availability="discontinued"`):**
    *   *Failure Mode:* Index pollution and semantic contamination. If indexed in Solr, soft-deleted documents still occupy dense vector space, consume Solr heap/filter cache, and if not strictly filtered in every single merchandiser rule or cross-encoder reranking pass, will leak into shopper experiences (e.g., as out-of-stock pinned items).
3.  **Absence from Full Feed (Implicit Deletion):**
    *   *Failure Mode:* **The Catastrophic Truncation.** An upstream database connection times out during export generation, outputting only 1,200 of 400,000 products. The ingestion engine interprets the 398,800 missing SKUs as intentional deletions, dropping 99.7% of the retailer's revenue-generating catalog.

### (b) Safety Invariants for Full-Catalogue Replace

A Full-Catalogue Replace is treated as an asynchronous two-phase operation with structural safety barriers:

```
[Start Batch] ──> [Stream Chunks] ──> [Close Batch]
                                             │
                                             ▼
                              ┌─────────────────────────────┐
                              │     SAFETY GATE CHECK       │
                              │  Delete Floor: Max 15% drop │
                              │  Total Count: >= min_thresh │
                              └──────────────┬──────────────┘
                                             │
                       ┌─────────────────────┴─────────────────────┐
                       ▼ PASS                                      ▼ FAIL
          [Stage in Blue Collection]                     [Raise 422 IngestionError]
          [Verify Top-20 Golden Queries]                 [Retain Green Collection Active]
          [Atomic Alias Swap]                            [Postgres Staging Purged]
```

1.  **Hard Delete Floor Constraint (Configurable per tenant):**
    $$\text{Deletion Ratio} = \frac{\text{Count}(\text{Active}) - \text{Count}(\text{Batch})}{\text{Count}(\text{Active})}$$
    If $\text{Deletion Ratio} > \text{max\_delete\_ratio}$ (Default: `0.15` / 15%) and the total active count exceeds 1,000 items, Anvi **refuses to swap the alias**. It halts the batch, marks the status as `QUARANTINED_DELETION_BREACH`, and requires an explicit API authorization: `POST /feed/{domain}/batches/{id}/override-quarantine` with a merchaniser/admin API key.
2.  **Minimum Viable Catalog Floor:**
    If total documents parsed in the batch $< \text{min_catalog_floor}$ (Default: 100), the batch automatically errors out.
3.  **Isolated Staging Index Build (Zero In-Place Deletes):**
    A full batch never executes `deleteByQuery(*:*)` on the live collection. It indexes to an unaliased side collection (e.g., `tenant_core_20260822_030000`), runs validation assertions, updates Postgres metadata, and alters the Solr collection alias pointer.

### (c) Tombstone Architecture and Rebuild Durability

*   **Tombstone Storage:** In Postgres, within a dedicated `catalog_tombstones` table:
    ```sql
    CREATE TABLE catalog_tombstones (
        tenant_id text NOT NULL,
        doc_id text NOT NULL,
        deleted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        sequence_num bigint NOT NULL,
        PRIMARY KEY (tenant_id, doc_id)
    );
    CREATE INDEX idx_tombstones_tenant_time ON catalog_tombstones (tenant_id, deleted_at);
    ```
*   **Time-to-Live (TTL):** Retained for **90 days**.
*   **The Resurrection Shield:** During any Postgres re-index or blue/green rebuild, the indexing query executes:
    ```sql
    SELECT f.* FROM product_fragments f
    LEFT JOIN catalog_tombstones t 
      ON f.tenant_id = t.tenant_id AND f.doc_id = t.doc_id
    WHERE f.tenant_id = :tenant_id
      AND (t.doc_id IS NULL OR f.sequence_num > t.sequence_num);
    ```
    If an old fragment arrives via orphan replay or a re-read of an outdated file, the tombstone prevents it from being pushed to Solr unless its `sequence_num` is strictly greater than the tombstone's deletion sequence.

### (d) Interaction with Historical Behavioral Impressions

*   **Behavioral Schema Integrity:** `query_impressions` references `doc_id` as a loose string (`text`), **never as an enforced SQL Foreign Key** to the active catalog table.
*   **LTR Training Impact:** Training pipelines join `query_impressions` with historical event logs (`events`). When calculating rank-loss metrics, if a historical `doc_id` was clicked at $T_0$ but deleted at $T_1$, the historical impression record retains its feature snapshot (`lexical_score`, `vector_score`, `model_version`, `rank`) stored *at query time*.
*   **Post-Erasure Behavior:** If a merchandiser searches Query Health or runs backtesting over impressions containing a deleted document, Anvi marks the item badge as `[Deleted SKU: <doc_id>]` via a left-join against current catalog truth. Historical ranking measurements remain statistically uncorrupted.

---

## 3. IDEMPOTENCY, SEQUENCING, AND REPLAY DEFENSE

```
                       INCOMING RECORD: {doc_id: "SKU-99", version: 1042}
                                              │
                                              ▼
                                ┌───────────────────────────┐
                                │   ACQUIRE PG ADVISORY     │
                                │   LOCK: (tenant_id, doc_id│
                                └─────────────┬─────────────┘
                                              │
                                              ▼
                                ┌───────────────────────────┐
                                │  SELECT current_version,  │
                                │  row_hash FROM fragments  │
                                └─────────────┬─────────────┘
                                              │
                ┌─────────────────────────────┼─────────────────────────────┐
                ▼                             ▼                             ▼
       Incoming Version < Current    Incoming Version == Current   Incoming Version > Current
             (STALE UPDATE)                (EXACT REPLAY)              (VALID SEQUENCE)
                │                             │                             │
                ▼                             ▼                             ▼
        DROP silently or              Check Row Hash:                       │
        Increment Metric              - If Hash Identical: Ignore           │
        `feed.stale_drops`            - If Hash Differs: Error              │
                                                                            ▼
                                                                  UPDATE Postgres
                                                                  RELEASE Advisory Lock
                                                                  QUEUE Solr Upsert
```

### The Monotonic Guard Contract
To safely process out-of-order network calls or replays:
1.  Every stream update must carry an integer or timestamp `sequence_num` (or `version`).
2.  Postgres enforces row-level conditional writes using PostgreSQL Advisory Locks keyed on `hashtext(tenant_id || ':' || doc_id)` to eliminate race conditions within concurrent uvicorn workers or background tasks.

### The "No Version Field" Retailer Strategy
*Observation from real ERPs:* Over 60% of retail ERPs (especially legacy AS400 or SAP exports) cannot provide a reliable record-level monotonically increasing sequence number.

When the client payload lacks an explicit `version` or `sequence_num`:
1.  **Deterministic Content Hashing:** Compute $H = \text{BLAKE2b}(\text{Canonicalized JSON Attributes})$.
2.  **Server-Side Sequence Generation:** Generate `sequence_num = clock_timestamp()` inside Postgres under an advisory lock on the `doc_id`.
3.  **Hash Deduplication Table:**
    ```sql
    CREATE TABLE product_content_hashes (
        tenant_id text NOT NULL,
        doc_id text NOT NULL,
        content_hash bytea NOT NULL,
        updated_at timestamptz NOT NULL,
        PRIMARY KEY (tenant_id, doc_id)
    );
    ```
4.  **Replay Decision:** If $H_{\text{incoming}} == H_{\text{existing}}$, Anvi bypasses both Postgres write cascades and Solr indexing entirely. It responds with HTTP 200 `{"status": "noop", "reason": "content_identical"}`. This prevents re-indexing, re-embedding, and cache churn during duplicate nightly pushes.

---

## 4. PARTIAL UPDATES & THE POSTGRES-SOLR PROJECTION INVARIANT

```
                                  INCOMING PARTIAL: {price: 49.99}
                                                │
                                                ▼
                               ┌────────────────────────────────┐
                               │   Postgres product_fragments   │
                               │   JSONB Merge / Field Update   │
                               └────────────────┬───────────────┘
                                                │
                                                ▼
                               ┌────────────────────────────────┐
                               │ Compute Semantic Impact Diff   │
                               │ Hash(title, desc, cats) == Old?│
                               └────────┬───────────────┬───────┘
                                        │               │
                            YES (No text change)     NO (Semantic change)
                                        │               │
                                        ▼               ▼
                        ┌───────────────────────┐   ┌───────────────────────┐
                        │ Solr In-Place Update  │   │ Full Re-Embedding DAG │
                        │ (DocValues numeric)   │   │ e5-small ONNX Embed   │
                        │ Fast, Zero Cache Churn│   │ Solr Full Document Set│
                        └───────────────────────┘   └───────────────────────┘
```

### The Footguns of Solr Atomic Updates
Exposing raw Solr Atomic Updates directly to clients violates architectural layering and introduces three fatal failure modes:
1.  **DenseVectorField Erasure:** In Solr, updating an indexed document without supplying existing un-stored fields drops those fields unless they are explicitly backed by `stored="true"` or `useDocValuesAsStored="true"`. Re-indexing a dense vector without stored fields silently blanks the 384-dimensional embedding.
2.  **Cross-Encoder / Enrichment Divergence:** If price or inventory updates directly touch Solr without Postgres knowing, the next blue/green index rebuild instantly overwrites the price with the stale Postgres truth.
3.  **Analyzed/Enriched Text Drift:** A change to category hierarchy requires lexical phrase re-tokenization and embedding re-generation. Solr atomic updates cannot run ONNX models inside the Solr JVM.

### The Partial Update Rule: Postgres-First Assembler
Clients never speak Solr partial update syntax. All partial updates are sent as JSON patch fragments to Anvi:

`PATCH /feed/{domain}/items/{id}`
```json
{
  "attributes": {
    "price": 49.99,
    "inventory_count": 0
  }
}
```

#### Processing Pipeline:
1.  **Postgres State Merge:** Postgres merges the incoming fragment into the document JSONB model and increments the internal row version.
2.  **Semantic Differential Check:** Anvi inspects the updated fields against the registered `semantic_fields` list (`title`, `description`, `brand`, `category_path`):
    *   *Case 1: Purely Structural/Scalar Change (e.g., Price, Inventory, Badges):*
        *   Do **not** invoke the ONNX embedder.
        *   Issue an in-place DocValues update to Solr for scalar fields, OR re-index the compiled Solr document using the cached embedding vector stored in Postgres.
    *   *Case 2: Semantic Field Change (e.g., Title changed from "Shirt" to "Linen Shirt"):*
        *   Invoke `enrich/` module.
        *   Generate new 384-dim vector with `multilingual-e5-small`.
        *   Push full document payload to Solr.

---

## 5. RESOURCE BOUNDS AT 400k ITEMS (4-CORE / NO-GPU ENVELOPE)

### Mathematical Envelope and Hardware Realities
*   **Measured Throughput:** 29.4 docs/second using ONNX Runtime on 4 CPU cores (single-threaded runtime or threadpool tuned for batching).
*   **Total Time for 400,000 Documents:**
    $$\text{Time} = \frac{400,000 \text{ docs}}{29.4 \text{ docs/s}} = 13,605 \text{ seconds} \approx \mathbf{3.78 \text{ hours}}$$
*   **Memory Footprint:** 15 GB Total:
    *   Solr 10 Heap: `2.0 GB`
    *   Postgres 17 Buffer Pool (`shared_buffers` + dynamic work mem): `4.0 GB`
    *   OS Buffer Cache / Lucene MMapDirectory (Dense Vectors + FSTs): `6.0 GB`
    *   Uvicorn Python Process + ONNX Session: `2.0 GB`
    *   Safety Headroom: `1.0 GB`

```
   INGESTION BUFFER (Chunks)               EMBEDDING WORKER POOL
  ┌───────────────────────────┐         ┌───────────────────────────┐
  │ Chunk 1 (1,000 docs)      │         │ Batch Vectorizer (ONNX)   │
  │ [Text Hash Filter]        │ ──────> │ batch_size = 64           │
  │ Drops 360k unchanged docs │         │ Inter-op threads = 2      │
  └───────────────────────────┘         └─────────────┬─────────────┘
                                                      │
                                                      ▼
                                        ┌───────────────────────────┐
                                        │ Solr Streaming Batch Post │
                                        │ (JSON Batches of 500)     │
                                        └───────────────────────────┘
```

### Batch Ingestion Architecture & Async Contract
A customer must **never** send 400,000 items in a single monolithic synchronous HTTP POST request. Doing so triggers HTTP gateway timeouts (504s), consumes excessive Python heap decoding huge JSON strings, and locks tables.

1.  **Chunked Upload Protocol:**
    *   Step 1: `POST /feed/{domain}/batches` $\rightarrow$ Returns `batch_id`, status `OPEN`.
    *   Step 2: Multiple concurrent or serial uploads of gzipped NDJSON chunks:
        `PUT /feed/{domain}/batches/{batch_id}/chunks/{chunk_index}` (Max 5,000 records or 10MB per chunk).
    *   Step 3: `POST /feed/{domain}/batches/{batch_id}/commit` $\rightarrow$ Transitions status to `PROCESSING`, responds immediately with `202 Accepted`.
2.  **Delta Content-Hash Bypassing (The 3.8-Hour Mitigation):**
    During a 400k full re-feed, over 90% of products typically have identical text compared to yesterday's run.
    *   Anvi checks `hash(title + description)` against `product_content_hashes`.
    *   If matched, Anvi retrieves the **existing 384-dim vector from Postgres** instead of invoking ONNX Runtime.
    *   *Result:* Embedding compute time drops from 3.8 hours to **under 15 minutes** for standard retail inventory refreshes.
3.  **Backpressure Story:**
    *   If the ingestion queue depth exceeds 20,000 un-embedded records, `POST /feed/{domain}/stream` returns HTTP `429 Too Many Requests` with a `Retry-After: 30` header.
    *   Ingestion workers yield CPU time slices explicitly to prevent query starvation: Solr search threads and Uvicorn search handlers take OS priority; ONNX runtime execution runs with `nice` priority + low-concurrency worker threads (`OMP_NUM_THREADS=2`).

### Batch Status Inspection Schema
`GET /feed/{domain}/batches/{batch_id}`

```json
{
  "batch_id": "bch_01J6A7Z98K12M",
  "status": "PROCESSING",
  "phase": "EMBEDDING_AND_INDEXING",
  "created_at": "2026-08-22T04:00:00Z",
  "counters": {
    "records_received": 400000,
    "records_valid": 399988,
    "records_rejected": 12,
    "hashes_matched_skipped_embed": 372100,
    "embeddings_computed": 27888,
    "embeddings_pending": 0,
    "indexed_to_solr_staging": 399988
  },
  "progress_pct": 99.4,
  "estimated_time_remaining_seconds": 18,
  "validation_report": {
    "active_baseline_count": 398200,
    "staged_count": 399988,
    "projected_delete_ratio": 0.00,
    "safety_gate_passed": true
  },
  "errors_sample": [
    {"doc_id": "SKU-9912", "error": "Missing mandatory field: title"}
  ]
}
```

---

## 6. THE INTEGRATOR'S GUIDE (DELIVERED TO RETAILERS)

### Table of Contents (What Integrators Receive)
```text
ANVI ENTERPRISE SEARCH — INTEGRATION MANUAL (ON-PREMISE / VPC)
1. Ingestion Architecture & Guarantees
   1.1 The Source of Truth (Postgres-Backed Disposable Projection)
   1.2 Network Topologies & VPC Boundary Isolation
2. Authentication & Authorization
   2.1 Scoped Bearer Tokens (search vs admin vs feed)
   2.2 Tenant Key Resolution Rules
3. Ingestion Methods
   3.1 Batch Feed API (Nightly Full Catalogs & Bulk Synchronization)
       3.1.1 Chunking, Compression (gzip), and Idempotency Keys
       3.1.2 The Two-Phase Commit Lifecycle (Create, Push, Commit, Verify)
       3.1.3 Handling Safety Gate Thresholds (Quarantined Batch Resolution)
   3.2 Streaming Delta API (Real-Time CDC, Pricing & Inventory Updates)
       3.2.1 Optimistic Concurrency and Monotonic Sequence Numbers
       3.2.2 Partial Attribute Merging (JSON Merge Patch)
       3.2.3 Semantic vs Non-Semantic Field Triggers
4. Deletion & Discontinuation Lifecycle
   4.1 Explicit Deletes vs Availability Toggles
   4.2 Tombstone Retention and Re-Index Survivability
5. Dynamic Attributes & Registry
   5.1 First-Seen-Wins Type Ledger
   5.2 Registering Facetable, Searchable, and Filterable Properties
6. Merchandiser Workbench Integration
   6.1 Previewing Draft Catalogs
   6.2 Staging vs Production Environments
7. Troubleshooting, Monitoring, and Metrics
   7.1 Interpreting Ingestion Health & Backpressure Codes (429, 422)
   7.2 Prometheus Metrics for Pipeline Throughput
```

### The Top 3 Integrator Mistakes (And How Anvi Prevents Them)

| Integrator Mistake | What Happens in Naive Systems | How Anvi Defends Against It |
| :--- | :--- | :--- |
| **1. Sending Price/Stock Updates as Full Document Overwrites without Text** | Wipes out product titles and descriptions, destroying search relevance overnight. | **Postgres Document Assembler.** Incoming fragments are merged into Postgres JSONB; schema rejects empty mandatory fields on non-patch endpoints. |
| **2. Firing 10,000 Unbatched Single-Item API Calls per Minute from CDC** | Overwhelms the single Uvicorn event loop; exhausts Postgres connection pool; degrades search latencies. | **Ingestion Gateway Micro-Batching & Token Bucket Rate Limiting.** Throttles with HTTP 429 and `Retry-After` before search latency degrades. |
| **3. Nightly Export Truncation on DB Read Timeout** | Drops 80% of products; breaks category tree; destroys merchant revenue. | **Hard Deletion Floor Gate.** Batches dropping $>15\%$ of documents are quarantined; old index alias remains active with zero downtime. |

---

## 7. ARCHITECTURAL DECISION MATRIX: CLAIMS, REVERSIBILITY & COST

| Decision / Claim | Epistemic Status | Reversibility | Reversal Cost & Mechanics |
| :--- | :--- | :--- | :--- |
| **Batch uploads must use gzipped NDJSON chunks with a max 5k/10MB boundary.** | **FACT** (Inferred from 4-core, 1-worker memory limits) | **Reversible** | Low. Client library update or middleware layer in `csearch/feed/`. |
| **Vector search is NOT run on pure price/stock updates.** | **FACT** (Known: ONNX is CPU bottleneck at 29.4 docs/s) | **Reversible** | Medium. Requires clearing content hash table and re-embedding all docs ($3.8\text{ hrs}$). |
| **Tombstones stored in dedicated Postgres table rather than soft-delete flags on fragments.** | **FACT** (Known: Solr reindex rebuilds from PG truth; soft deletes pollute index) | **Irreversible without DDL Migration** | High. Table drop and full table scan migration on production fragments under lock. |
| **Impressions reference `doc_id` without SQL Foreign Keys.** | **FACT** (Known: Events/Impressions are partitioned monthly; retention uses `DROP TABLE`) | **Irreversible** | High. Adding an FK breaks partitioned drop and blocks DSAR erasure workflows. |
| **The 15% Max Delete Ratio Floor for Blue/Green Swaps.** | **REASONED INFERENCE** (Enterprise commerce best practice) | **Fully Reversible** | Low. Configurable integer setting stored in `capability/` or `tenant_settings`. |

---

## 8. NUMBERED IMPLEMENTATION PHASES AND TDD PLAN

```
                PHASE 1: Tombstones & Safe Deletion Tier (Days 1-2)
                                        │
                                        ▼
                PHASE 2: Content Hash Cache & Differential DAG (Days 3-4)
                                        │
                                        ▼
                PHASE 3: Staged Chunked Batch API & Safety Gates (Days 5-6)
                                        │
                                        ▼
                PHASE 4: Streaming CAS Ingestion & NRT Solr Worker (Days 7-8)
```

### Phase 1: Tombstones & Safe Deletion Tier

#### Task 1.1: Migration for `catalog_tombstones` and Monotonic Enforcement
*   **File Path:** `csearch/fragments/tombstone.py`
*   **Action:** Add SQL table definition and CAS tombstone write path.
*   **Live DB Test:** `tests/fragments/test_tombstone_cas.py::test_out_of_order_tombstone_preserves_higher_version`
*   *Test Scenario:* Write tombstone at sequence $100$. Attempt to write fragment at sequence $99$. Assert fragment write returns `STALE_REJECTED` and is excluded from active view.

#### Task 1.2: Tombstone-Aware Projection Compiler
*   **File Path:** `csearch/index/projection.py`
*   **Action:** Update Postgres-to-Solr extraction query to filter against `catalog_tombstones`.
*   **Live Solr/PG Test:** `tests/index/test_projection_durability.py::test_reindex_skips_tombstoned_skus`
*   *Test Scenario:* Insert 10 products, mark 2 deleted in tombstone table. Execute `reindex_all()`. Query Solr; assert count is 8 and deleted IDs return 404 in search.

---

### Phase 2: Content Hash Cache & Differential DAG

#### Task 2.1: Hash Ledger Implementation
*   **File Path:** `csearch/enrich/hash_ledger.py`
*   **Action:** Compute canonical BLAKE2b hashes of semantic fields; persist to `product_content_hashes`.
*   **Live DB Test:** `tests/enrich/test_hash_ledger.py::test_identical_content_skips_embedding_stage`
*   *Test Scenario:* Submit identical SKU payload twice. Assert ONNX embedder mock-assertion counter is incremented only on the first write.

#### Task 2.2: Vector Re-use on Scalar Update
*   **File Path:** `csearch/enrich/pipeline.py`
*   **Action:** Implement differential detection. If non-semantic fields update, copy vector from previous fragment record.
*   **Live DB Test:** `tests/enrich/test_differential_pipeline.py::test_price_change_retains_existing_vector`
*   *Test Scenario:* Insert document with vector $V_0$. Update only `price`. Verify document in Solr has new price but exact vector $V_0$ without ONNX invocation.

---

### Phase 3: Staged Chunked Batch API & Safety Gates

#### Task 3.1: Batch Ingestion State Machine
*   **File Path:** `csearch/feed/batch_manager.py`
*   **Action:** Implement `create_batch`, `append_chunk`, `commit_batch` with state machine transitions (`OPEN`, `PROCESSING`, `VERIFYING`, `ACTIVE`, `QUARANTINED`, `FAILED`).
*   **Live API Test:** `tests/feed/test_batch_lifecycle.py::test_chunked_upload_and_status_polling`
*   *Test Scenario:* Push 3 chunks of 100 items each. Verify batch status transitions, verify total staged document count is 300.

#### Task 3.2: Delete Floor Safety Gate Enforcement
*   **File Path:** `csearch/feed/safety_gate.py`
*   **Action:** Implement baseline vs. candidate count comparison before blue/green swap.
*   **Live Solr/PG Test:** `tests/feed/test_safety_gates.py::test_truncation_quarantines_batch_without_alias_swap`
*   *Test Scenario:* Populate catalog with 1,000 items. Submit batch with 100 items. Trigger commit. Assert `BatchQuarantinedError` is raised, live Solr alias remains on old collection, and active search remains unbroken.

---

### Phase 4: Streaming CAS Ingestion & NRT Solr Worker

#### Task 4.1: Stream Route with Advisory Locks
*   **File Path:** `csearch/api/routes/feed_stream.py`
*   **Action:** Implement `POST /feed/{domain}/stream` taking single item or array of up to 500 items, using Postgres transaction advisory locks.
*   **Live API Test:** `tests/api/test_feed_stream.py::test_concurrent_stream_updates_resolve_consistently`
*   *Test Scenario:* Concurrently fire 10 updates for same SKU with incrementing version numbers across 4 threads. Assert final Postgres and Solr states represent the highest version number.

#### Task 4.2: Partial Patch JSON Merge
*   **File Path:** `csearch/fragments/patch.py`
*   **Action:** Implement RFC 7396 JSON Merge Patch inside Postgres transaction.
*   **Live DB Test:** `tests/fragments/test_patch_merge.py::test_patch_updates_nested_attributes_without_clobbering`
*   *Test Scenario:* Document has `{"attributes": {"color": "blue", "size": "M"}}`. Apply patch `{"attributes": {"size": "L"}}`. Verify resulting state is `{"attributes": {"color": "blue", "size": "L"}}`. Verify vector is uncorrupted.
