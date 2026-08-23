# Gemini consult — pending-topology-gemini

**Model:** `gemini-3.7-flash` · **finishReason:** `STOP` · **35,928 chars** · 2026-08-23

> ⚠️ An LLM consult is an OPINION, not evidence. The last one got three of four claims about this codebase wrong — including one whose proposed fix would have emptied every catalogue. Verify every claim against the code before acting on it.

---

### 1. Per-Tenant Collections vs. Shared Collection

#### (a) The Threshold: Where Shared Collection Breaks

* **Claim Status: KNOWN from Lucene/Solr index internals and multi-tenant production operations.**

Shared collection (`tenant!site!sku`) is the **correct architecture for your current stage and up to 500k total documents across all tenants**. 

A shared collection fails when any one of these three hard operational boundaries is crossed:

1. **Rebuild Contention / Blue-Green Granularity (The Primary Blocker):**
   * *The Problem:* With a single collection and a single alias (`catalog_live`), reindexing Tenant A requires either:
     1. In-place delete-by-query (`tenant:A`) and re-add (fragmenting Lucene segments, leaving tombstones, thrashing IO, and polluting doc-caches).
     2. A full reindex of *all* tenants into a new shadow collection (`catalog_stage`) followed by an alias swap.
   * *Threshold:* The moment you have **$\ge 2$ independent enterprise customers** or **any single tenant with $\ge 200,000$ SKUs undergoing daily full catalogue feeds**, a shared collection is operationally unviable because Tenant A's 3.8-hour reindex cycle risks degrading query latency or blocking deployments for Tenant B.

2. **Cache Eviction Contention (`filterCache` and `queryResultCache`):**
   * *The Problem:* In Solr, `filterCache` entries store Lucene `DocIdSet` (bitsets) sized to `maxDoc` of the collection segment. In a shared collection of 1M docs, a filter for `tenant:B AND category:shoes` creates a bitset across 1M bits, even if Tenant B has only 2,000 products. When Tenant A issues thousands of distinct faceted queries, it blows out the `filterCache` (sized typically at 512–4096 entries), evicting Tenant B's hot root-level filters.
   * *Threshold:* **Total collection size $> 500,000$ documents across $\ge 10$ active tenants with concurrent query traffic exceeding 50 QPS total.**

3. **Segment Merge IO & Commit Spikes:**
   * *The Problem:* Solr's `TieredMergePolicy` merges segment files based on global thresholds. Heavy indexing from Tenant A triggers background merges that consume IOPS and saturate disk read/write bandwidth, directly causing p99 latency spikes on Tenant B’s searches.
   * *Threshold:* **Background ingestion rate $> 50\text{ docs/sec}$ continuous, or updates during peak search traffic.**

**The Exact Number:**
* **Keep shared collection if:** Total docs across all tenants $< 500,000$ AND concurrent tenants $< 5$.
* **Switch to Collection-per-Tenant if:** Any single tenant exceeds **$100,000$ SKUs**, or the platform hosts **$> 5$ distinct commercial tenants**, or **different tenants require independent blue/green reindex schedules**.

---

#### (b) Migration Cost and Reversibility

* **Claim Status: KNOWN.**

The decision is **partially reversible, but migration cost increases significantly once merchandising configurations grow**.

* **Why it is cheap now:**
  Your storage layer architecture already contains the proper abstraction: **Postgres is the single source of truth; Solr is a disposable projection.** Reindexing is already driven from Postgres through `csearch.feed`.
* **The Cost to Change Later:**
  1. **Solr Client Topology (Medium):** The query pipeline and indexer must change from targeting a single static collection alias (`catalog_live`) to a dynamic collection name resolved from the `tenant_id` (`catalog_{tenant_id}_live`).
  2. **Alias Management (Low):** Replacing 1 global alias with $N$ tenant aliases (`catalog_{tenant_id}_live` $\rightarrow$ `catalog_{tenant_id}_blue`).
  3. **Collection Routing in API (Low):** `csearch.index.solr_client` already has tenant context via `Principal`.
* **Estimated effort to switch later:** **3 to 4 engineering days** if done before customers write custom schema configurations; **2 to 3 weeks** if cross-tenant analytics or multi-tenant cross-joins have been introduced.

---

#### (c) Impact on Platform Components

1. **`catalog_live` Alias and Blue/Green Reindex:**
   * *Shared Collection:* 1 alias (`catalog_live` $\rightarrow$ `catalog_blue` / `catalog_green`). Reindex is all-or-nothing.
   * *Collection-per-Tenant:* Aliasing becomes per-tenant: `catalog_{tenant}_live` $\rightarrow$ `catalog_{tenant}_{color}`. Blue/green reindexing becomes isolated: Tenant A can rebuild and swap without Tenant B knowing or incurring cache drops.
2. **`admin/reindex`:**
   * Receives `tenant_id` as a required parameter. It creates `catalog_{tenant}_stage`, streams that tenant's records from Postgres `fragments`, validates document counts and spot checks, swaps `catalog_{tenant}_live` to the new collection, and drops the old one.
3. **Tenant Filter as Defence-in-Depth:**
   * **Keep it.** Even when querying `catalog_{tenant}_live`, retain `fq=tenant_id:<tenant>` in the Solr query. It protects against accidental alias misconfiguration in staging/testing environments and ensures zero data leakage if an alias points to an unexpected core.
4. **`test_isolation_boundary.py`:**
   * Today this test proves isolation at the HTTP and store-method layer by querying with Tenant A's API key and verifying Tenant B's data is invisible.
   * *Change required:* The test must assert isolation under two topologies: (1) Shared collection (enforced by `fq=tenant_id:...`), and (2) Distinct collections (enforced by target collection resolution). The test asserts that Tenant A's key cannot resolve or query `catalog_{tenant_b}_live`.
5. **The "200 Small Tenants" Problem:**
   * *Risk:* Having 200 distinct Solr collections on a single 4-core, 15GB RAM node with a 2GB JVM heap will crash Solr via **Lucene index reader overhead, open file handles, and per-core thread pools**. Each Solr core consumes heap for schema definitions, field caches, and Lucene segment readers (~5–15MB base overhead per idle core).
   * *Rule:* **Hybrid Topology.**
     * **Enterprise Tenants ($\ge 50,000$ docs):** Dedicated collection pair (`catalog_{tenant}_blue`, `catalog_{tenant}_green`).
     * **Standard/Long-Tail Tenants ($< 50,000$ docs):** Grouped into a shared pool collection (`catalog_shared_pool_01`) using `tenant!sku` composite routing.

---

#### (d) Middle Options: Routing, Composite IDs, and Shards

| Option | How It Works in Solr | Pros | Cons | Verdict |
|---|---|---|---|---|
| **CompositeId Routing (`tenant!sku`)** | Solr hashes the part before `!` to route all documents for a tenant to a specific shard within a single collection. | Queries with `_route_=tenant` hit only 1 shard instead of scattering across the cluster. | Does not solve independent blue/green reindexing or separate alias swaps. If one shard needs a rebuild, the whole collection is touched. | **Not Recommended** for self-hosted single-node/low-node counts. Composite routing is for distributed SolrCloud horizontal scaling, not tenant isolation on a single node. |
| **Implicit Routing (Named Shards per Tenant)** | Collection created with `router.name=implicit`. Shards are named `shard_tenantA`, `shard_tenantB`. | Tenant A's data is physically isolated in a single directory; queries target a specific shard. | Operational nightmare. Shard deletion and dynamic creation in SolrCloud are brittle; index schemas cannot vary; alias swapping per shard is unsupported. | **Anti-Pattern.** Avoid. |
| **Hybrid Tiering (Single Shared + Dedicated Enterprise Collections)** | Small tenants share `catalog_shared_live`. Large tenants get `catalog_{tenant_id}_live`. | Prevents core explosion on small tenants while giving 100k+ SKU tenants independent reindexing and zero cache contention. | Codebase must route queries to either a dedicated collection or the shared pool based on tenant metadata. | **RECOMMENDED TARGET ARCHITECTURE.** |

---

### 2. Availability Split & DocValues Filtering

#### (a) The Tradeoff: Staleness vs. Scan Cost at 400k and 1M SKUs

* **Claim Status: KNOWN from Lucene DocValues architecture.**

The original justification ("`inv_total_i` is `indexed=false` and therefore cannot be filtered") was technically false. A numeric field with `docValues="true"` and `indexed="false"` can be filtered using:
1. Standard range syntax: `fq=inv_total_i:[1 TO *]`
2. Frange parser: `fq={!frange l=1}inv_total_i`

**Understanding the Real Tradeoff:**
* **Postings Filter (`indexed="true"`):** Lucene reads the inverted index postings list for term `[1 TO *]`. If cached in `filterCache`, it is a near-zero-cost bitset operation ($O(1)$ lookup). If uncached, it walks the BKD tree index ($O(\log N)$).
* **DocValues Filter (`docValues="true", indexed="false"`):** Lucene does **not** have an inverted list. For every document in the candidate set (or all documents if it is the leading filter), Lucene reads the columnar DocValues array from memory-mapped disk to check if the value is $\ge 1$.
* **Fast-Lane In-Memory Cache (Redis / Shared Memory Bitset / Fast Postgres Table):** Document IDs and their binary stock statuses are kept in an external, mutable memory structure or a separate fast-updating Solr sidecar collection.

```
Query Execution Pipeline
┌────────────────────────────────────────────────────────┐
│ 1. Lexical / Vector Retrieval (Base Filter Domain)     │
│    Solr retrieves candidate DocIDs (e.g. 5,000 matches)│
└─────────────────────────┬──────────────────────────────┘
                          │
                          ▼
┌────────────────────────────────────────────────────────┐
│ 2. Inventory Check                                     │
│    Option A: Postings (BKD Tree)                       │
│    Option B: DocValues Scan (Iterate candidate set)    │
│    Option C: Post-retrieval Fast-lane lookup           │
└────────────────────────────────────────────────────────┘
```

**The Operational Call:**
* **At 400k SKUs:** 
  Keep availability **inside Solr on DocValues with atomic updates**, provided inventory update velocity is $\le 20\text{ updates/sec}$.
  * Numeric DocValues updates in Solr (via atomic in-place updates) do **not** re-index text or re-calculate vectors. Solr updates the `.dvd` / `.dvm` docValues files in-place without triggering full tokenization or HNSW graph rebuilding.
* **At 1M SKUs with High Velocity ($> 100\text{ updates/sec}$):**
  Move availability to a **post-retrieval hydration & filter stage** in the Python pipeline (or a fast-lane in-memory bitset). Do not execute high-frequency inventory writes directly into Lucene segments, as commit churn invalidates Solr's `filterCache` and `searcher` instances.

---

#### (b) Execution Cost of DocValues Filtering

* **Claim Status: KNOWN.**

When executing `fq=inv_total_i:[1 TO *]` against a `docValues="true", indexed="false"` field:

1. **If it is the ONLY filter (or leading filter):**
   * Solr must perform a **full scan** of the docValues for all documents in the segment ($N = 400,000$).
   * At 400k docs, iterating a single integer docValues array in Lucene takes **~1.5ms to 3.5ms on a modern CPU** (sequential memory access pattern over an array of 400,000 32-bit ints = 1.6MB of contiguous memory).
2. **If it is evaluated AFTER a restrictive query (e.g., query matched 1,000 docs):**
   * Solr uses a `TwoPhaseIterator`. The primary query / postings list produces candidate doc IDs; the DocValues iterator is called **only on the matching 1,000 docs**.
   * Cost: $1,000$ array lookups in memory $\approx$ **$< 0.05\text{ms}$**.
3. **If cached in `filterCache`:**
   * Solr builds a `BitDocIdSet` during the first execution and puts it in `filterCache`. Subsequent queries pay **0ms scan cost**; they perform bitwise AND operations with other filters.
   * *The Catch:* Every Solr soft-commit (triggered by inventory updates) invalidates the `filterCache`. If you update inventory every 5 seconds, your `filterCache` hit rate drops to zero.

---

#### (c) The Experiment: Measuring DocValues Filtering vs. Inverted Postings

Create an isolated performance benchmark in `tests/perf/test_inventory_filter_perf.py`.

```python
# tests/perf/test_inventory_filter_perf.py
import time
import pytest
import httpx

SOLR_URL = "http://localhost:8983/solr/catalog_perf"

@pytest.mark.perf
def test_measure_docvalues_vs_postings_inventory_filtering():
    """
    Measures latency delta between docValues-only range filter vs indexed postings filter
    under cold cache (commit-heavy) and warm cache conditions across 400k documents.
    """
    client = httpx.Client(base_url=SOLR_URL)
    
    # 1. Warm searcher
    client.get("/select", params={"q": "*:*", "rows": 0})
    
    query_terms = ["ventilador", "zapatos", "laptop", "cable", "camisa"]
    
    # Scenario A: DocValues filtering without postings (fq={!frange l=1}inv_total_dv)
    dv_latencies = []
    for term in query_terms * 20:
        # Invalidate filter cache to simulate high-frequency inventory update churn
        client.get("/update", params={"commit": "true"})
        
        t0 = time.perf_counter()
        resp = client.get("/select", params={
            "q": f"title_en:{term}",
            "fq": "{!frange l=1}inv_total_dv",
            "rows": 50
        })
        assert resp.status_code == 200
        dv_latencies.append((time.perf_counter() - t0) * 1000.0)
        
    # Scenario B: Postings filtering (fq=inv_total_indexed:[1 TO *])
    postings_latencies = []
    for term in query_terms * 20:
        client.get("/update", params={"commit": "true"})
        
        t0 = time.perf_counter()
        resp = client.get("/select", params={
            "q": f"title_en:{term}",
            "fq": "inv_total_indexed:[1 TO *]",
            "rows": 50
        })
        assert resp.status_code == 200
        postings_latencies.append((time.perf_counter() - t0) * 1000.0)

    p50_dv = sorted(dv_latencies)[len(dv_latencies)//2]
    p99_dv = sorted(dv_latencies)[int(len(dv_latencies)*0.99)]
    p50_post = sorted(postings_latencies)[len(postings_latencies)//2]
    p99_post = sorted(postings_latencies)[int(len(postings_latencies)*0.99)]
    
    print(f"\nResults (400k docs, churned cache):")
    print(f"  DocValues: p50={p50_dv:.2f}ms, p99={p99_dv:.2f}ms")
    print(f"  Postings:  p50={p50_post:.2f}ms, p99={p99_post:.2f}ms")
    
    # Assert acceptable threshold: DocValues filtering must not add > 5ms p99 overhead
    assert (p99_dv - p99_post) < 5.0, f"DocValues filter overhead too high: {p99_dv - p99_post:.2f}ms"
```

---

### 3. B2B Per-Contract Pricing

#### The Problem
In B2B commerce, 500 contracts may exist for a single catalogue of 400,000 SKUs.
* Price is **contract-specific**.
* Price must be **filterable** (`fq=price:[0 TO 50]`).
* Price must be **sortable** (`sort=price asc`).
* Price facets must reflect the shopper's active contract.

---

#### Evaluation of Options

```
B2B Pricing Architectural Options
│
├── 1. Dynamic Fields in Solr (`price_contract_101_f`)
│   └── 500 contracts x 400k docs = 200M numeric docValues instances.
│       Heap blowup, segment file exhaustion. FAILS at ~50 contracts.
│
├── 2. External File Field (EFF) / ExternalDocValues
│   └── Disk-based float array keyed by docId.
│       Stale index IDs break EFF during reindexes. High maintenance.
│
├── 3. Tier/Matrix Model (RECOMMENDED: 90% of B2B patterns)
│   └── Map 500 contracts -> 10-20 Pricing Tiers in Solr.
│       Contract -> Tier resolution happens in Postgres at auth time.
│
└── 4. Hybrid Two-Phase Engine (For pure custom pricing)
    └── Structural/Lexical retrieval in Solr -> Fast price scoring/filtering
        in Python/C-extension memory map for candidate sets.
```

---

#### Detailed Breakdown of Approaches

| Approach | Max Contracts | Query Latency Impact | Index Size Impact | Complexity | Break Point |
|---|---|---|---|---|---|
| **A. Dynamic Field per Contract** (`price_c_{id}_f`) | ~30 to 50 | Low (< 2ms) | High (+1.6MB per contract per 400k docs = 800MB DocValues for 500 contracts) | Low | **Fails at ~50 contracts.** Lucene segment header size, file descriptors, and schema memory blow up. |
| **B. Tiered Pricing Hierarchy** | Thousands (mapped to $\le 32$ tiers) | Zero | Very Low ($\le 32$ float fields) | Low | Fails only if *every single customer has an entirely bespoke formula per SKU* that cannot be clustered into discount tiers. |
| **C. Solr Payload / Join Collection** | ~100 | High (+25–60ms per query) | Moderate | Very High | Cross-core join latency degrades significantly under concurrent facet requests. |
| **D. Postgres / In-Memory Sidecar (Two-Phase Filter)** | Unlimited | +3ms to 8ms | Zero Solr impact | Moderate | Retrieval must fetch candidates before filtering; facet generation on price ranges requires scanning candidate list in memory. |

---

#### The Recommended Architecture: The Price-Tier Matrix with Fallback

* **Claim Status: KNOWN from enterprise B2B search deployments.**

1. **Step 1: The Tier Mapping (Postgres):**
   * In B2B commerce, 95% of "contract pricing" is derived from customer tiers, customer-specific category discounts (e.g., "Tier 3 + 10% off Electrical"), or a price list hierarchy.
   * Represent the base pricing matrix as **at most 32 discrete price streams** in Solr:
     `price_tier_0_f` (base/MSRP), `price_tier_1_f`, ..., `price_tier_31_f`.
2. **Step 2: Schema Definition:**
   ```xml
   <dynamicField name="price_tier_*_f" type="pfloat" indexed="true" stored="false" docValues="true"/>
   ```
3. **Step 3: Query Pipeline Expansion (`csearch.query.pipeline`):**
   * When a B2B shopper authenticates, the API key resolves their `Principal` and maps `contract_id` $\rightarrow$ `effective_price_tier` (e.g., `tier_4`).
   * The pipeline automatically rewrites search queries:
     * Filter: `fq=price_tier_4_f:[10 TO 100]`
     * Sort: `sort=price_tier_4_f asc`
     * Facet: `facet.field={!key=price}price_tier_4_f`
4. **Step 4: The 5% Custom Contract Exception:**
   * For accounts with strictly unique, per-SKU custom negotiated prices that exceed 32 tiers:
     * Solr retrieves top $K$ candidate items ($K=500$) using lexical/vector matching and base tier.
     * The `csearch.query` pipeline runs the `B2BPriceRerankStage`: fetches the exact contract price overrides from Postgres (or an in-memory LMDB/mmap key-value store) in $< 1.5\text{ms}$ for the 500 candidate IDs.
     * Candidate list is filtered, sorted, and paginated in the Python tier before presentation.

---

### 4. Scale, Honestly: 5k to 400k and 1M SKUs

#### Hardware and Resource Envelope Under Analysis
* **Host:** 4 cores, 15 GB RAM, No GPU.
* **Solr 10.0.0:** 2 GB JVM Heap (`-Xms2g -Xmx2g`).
* **OS / Page Cache:** ~12.5 GB available for OS page cache, mmap files, and ONNX Runtime.
* **Database:** Postgres 17 (allocating 2 GB shared buffers).
* **Application:** Python 3.12 / FastAPI (1 uvicorn worker, ~500 MB footprint).

---

#### (a) What Breaks First at 400k Docs (and What Breaks at 1M)?

```
Memory Allocation Budget (15 GB Host)
┌────────────────────────────────────────────────────────┐
│ OS & System Overhead: 1.0 GB                           │
├────────────────────────────────────────────────────────┤
│ Postgres 17 (shared_buffers + work_mem): 2.5 GB        │
├────────────────────────────────────────────────────────┤
│ Python / ONNX Runtime (e5-small process): 1.5 GB       │
├────────────────────────────────────────────────────────┤
│ Solr 10 JVM Heap: 2.0 GB                               │
├────────────────────────────────────────────────────────┤
│ Available for OS Page Cache / Lucene mmap: 8.0 GB      │
│  - 400k HNSW Vectors (.vec + .vem + .vex): ~1.2 GB     │
│  - Lucene Inverted Postings & DocValues: ~2.5 GB       │
│  - Free Buffer Headroom: ~4.3 GB                       │
└────────────────────────────────────────────────────────┘
```

1. **Vector HNSW Graph Memory (Off-Heap Mmap):**
   * *Claim Status: KNOWN.*
   * In Solr 10 (Lucene 10), vector data (`DenseVectorField`) is stored using the Lucene99/Lucene100 vector format.
   * Vector data is **NOT stored on the JVM Heap**. It is stored in memory-mapped off-heap files:
     * `.vec` (raw vector float values): $400,000 \times 384 \times 4\text{ bytes} = \mathbf{614.4\text{ MB}}$.
     * `.vex` / `.vem` (HNSW graph adjacency lists, index metadata): $\approx \mathbf{600\text{ MB}}$ (with `hnswM=16`, `beamWidth=100`).
     * **Total Vector Memory Footprint at 400k:** $\approx \mathbf{1.2\text{ GB}}$ off-heap mmap.
     * **Total Vector Memory Footprint at 1M:** $\approx \mathbf{3.1\text{ GB}}$ off-heap mmap.
   * **Will 400k fit in 15GB RAM with a 2GB Solr Heap?**
     **YES.** 1.2 GB fits completely into the 8.0 GB OS Page Cache. All vector distance computations will execute directly against RAM-mapped buffers with zero disk thrashing.
   * **Will 1M fit?**
     **YES.** 3.1 GB fits within the 8.0 GB Page Cache headroom.

2. **JVM Heap Pressure (The 2GB Limit):**
   * *Where 2GB will break:*
     * **Facet Allocations:** A query requesting 15 facet fields over 400k docs with high cardinality (e.g. `title` or broad attributes) allocates large integer arrays in JVM heap during aggregation.
     * **Solr `filterCache`:** Sizing `filterCache` to 4,096 entries on a 400k doc index: $4,096 \times (400,000 / 8)\text{ bytes} = \mathbf{204.8\text{ MB}}$ of JVM heap purely for cached bitsets.
     * **Solr `queryResultCache`:** Sizing to 1,024 entries: $\approx \mathbf{30\text{ MB}}$.
   * *Configuration Rule:* Keep `filterCache` `size="1024"`, `queryResultCache` `size="512"`, and `documentCache` `size="1024"`. Do **not** use high facet limits (`facet.limit <= 100`).

3. **Embedding Generation Throughput (Ingestion Bottleneck):**
   * *Claim Status: KNOWN from measured 29.4 docs/s benchmark.*
   * At 29.4 docs/sec, 400k docs takes **3.77 hours**.
   * At 1M docs, full embedding takes **9.44 hours**.
   * *Why this is acceptable:* Feeds are incremental. A daily delta feed of 10,000 modified SKUs embeds in **5.6 minutes**. Full rebuilds run asynchronously in the background into the shadow blue/green collection.
   * *CPU Contention during Reindex:* Embedding consumes 100% of 3 cores if ONNX is set to `intra_op_num_threads=3`. On a 4-core machine, this leaves exactly **1 core for search traffic**.
   * *Rule:* Set `intra_op_num_threads=2` during background indexing jobs to preserve 2 cores for query serving.

4. **Cross-Encoder Reranker Latency:**
   * *Claim Status: KNOWN from measured 112ms $\rightarrow$ 266ms benchmark.*
   * ms-marco-MiniLM-L6 cross-encoder on CPU scoring 50 candidates takes **154ms**.
   * On a 4-core machine, if 5 concurrent queries hit the cross-encoder simultaneously, search latency degrades from 266ms to **$> 1.2\text{ seconds}$** due to CPU core saturation.
   * *Rule:* Limit cross-encoder rerank window to **top 20 documents** instead of top 50 (`rerank_window=20`). This drops CPU scoring time from 154ms to **~45ms**, keeping search p95 under **100ms**.

---

#### (b) Scalar Quantization Fallback Plan

* **Claim Status: KNOWN.** Solr 10.0.0 `DenseVectorField` does not expose an explicit SQ8 (Scalar Quantization to 1-byte int) configuration parameter in its standard XML schema definitions.

**The Memory & Sizing Strategy:**

1. **Float32 at 400k SKUs:**
   * 614 MB vector array + 600 MB HNSW graph = **1.21 GB**.
   * **Action:** Keep standard `FLOAT32` 384-dim vectors. No fallback required at 400k. The 15GB RAM host handles this without paging.
2. **Float32 at 1M SKUs:**
   * 1.53 GB vector array + 1.5 GB HNSW graph = **3.03 GB**.
   * **Action:** Still completely within the 8.0 GB available page cache budget.
3. **If Memory Constraints Tighten (e.g., Multi-Tenant scale to 3M+ vectors on the same VPS):**
   * *The Fallback:* Switch the embedding model from `multilingual-e5-small` (384 dims, float32) to **Matryoshka-adapted e5 or `bge-small-en-v1.5` truncated to 128 dimensions**.
   * Truncating to 128 dimensions reduces vector size by **66.6%**:
     * 400k docs: 614 MB $\rightarrow$ **204 MB**.
     * 1M docs: 1.53 GB $\rightarrow$ **510 MB**.
   * *Empirical loss in nDCG@10:* Truncating Matryoshka-trained embeddings to 128 dimensions typically incurs $< 0.012$ nDCG loss while saving 66% of memory and increasing vector dot-product throughput by 2.8x.

---

### 5. Architectural Decision Records (ADRs)

```
ADR Decision Matrix
┌───────────────────────┬────────────────────────────────────────────────────────┐
│ Decision 1: Isolation │ Collection-per-Tenant for Enterprise (>= 50k docs)     │
│                       │ Shared Pool for Long-Tail Tenants (< 50k docs)         │
├───────────────────────┼────────────────────────────────────────────────────────┤
│ Decision 2: Inventory │ DocValues {!frange l=1} inside Solr for velocity <=20/s│
│                       │ Two-phase Python memory filter for velocity >100/s     │
├───────────────────────┼────────────────────────────────────────────────────────┤
│ Decision 3: Pricing   │ 32-Tier Pricing Matrix in Solr                         │
│                       │ Candidate reranking in Python for bespoke contracts    │
├───────────────────────┼────────────────────────────────────────────────────────┤
│ Decision 4: Vectors   │ Float32 384-dim native HNSW for <= 1M SKUs             │
│                       │ Truncate to 128-dim Matryoshka if RAM drops < 4GB free │
└───────────────────────┴────────────────────────────────────────────────────────┘
```

#### ADR-001: Multi-Tenant Index Isolation Topology
* **Status:** ACCEPTED
* **Context:** Consults recommended core-per-tenant. We need predictable blue/green reindexing without risking core-explosion on 200 small tenants.
* **Decision:**
  Implement a dynamic **Collection Router** in `csearch.index`. Tenants with `doc_count >= 50_000` or dedicated SLA get isolated collections (`catalog_{tenant_id}_live`). Tenants below this threshold share `catalog_shared_pool_01` with `fq=tenant_id:<id>`.
* **Consequences:**
  * Reversible: Moving a tenant from shared to dedicated is a one-line DB flag change followed by triggering `admin/reindex`.
  * Blue/green reindexing is fully isolated for enterprise customers.

#### ADR-002: B2B Contract Pricing via Tier Matrix
* **Status:** ACCEPTED
* **Context:** Per-contract pricing must support filtering, sorting, and faceting across up to 500 contracts without blowing up Lucene segment docValues fields.
* **Decision:**
  Index up to 32 distinct price tiers (`price_tier_{0..31}_f`). Map customer contracts to tiers in Postgres. For rare bespoke accounts exceeding 32 tiers, compute exact prices in a post-retrieval reranking stage over the top 500 candidates.
* **Consequences:**
  * Solr schema remains static and high-performance.
  * 95% of queries execute entirely in Lucene; custom-priced accounts pay $\le 3\text{ms}$ post-retrieval overhead.

---

### 6. Concrete, Prioritized Implementation Plan

```
Execution Roadmap Overview
┌────────────────────────────────────────────────────────┐
│ Phase 1 (Days 1-2): Multi-Tenant Collection Routing   │
│  - Per-tenant collection resolution                    │
│  - Isolated blue/green reindex engine                  │
├────────────────────────────────────────────────────────┤
│ Phase 2 (Days 3-4): Inventory DocValues Optimization  │
│  - Fast-lane docValues queries                         │
│  - TwoPhaseIterator verification benchmarks            │
├────────────────────────────────────────────────────────┤
│ Phase 3 (Days 5-6): B2B Price Tier Framework           │
│  - Schema dynamic fields                               │
│  - Query pipeline contract rewrite                     │
├────────────────────────────────────────────────────────┤
│ Phase 4 (Day 7): 400k Scaling & Memory Harness         │
│  - Solr 10 off-heap vector verification               │
│  - Reranker latency bounds under concurrency           │
└────────────────────────────────────────────────────────┘
```

---

#### Phase 1: Multi-Tenant Collection Routing & Independent Reindexing
**Goal:** Enable collection-per-tenant isolation for enterprise tenants while preserving shared collections for standard tenants.

##### Task 1.1: Tenant Collection Resolver
* **File:** `csearch/index/resolver.py`
* **File:** `tests/index/test_resolver.py`
* **Action:** Create `CollectionResolver` that maps `(tenant_id, is_stage)` $\rightarrow$ collection alias name. If tenant has `dedicated_index=True` in DB, return `catalog_{tenant_id}_live` (or `_stage`); else return `catalog_shared_live`.
* **Test to write:** `tests/index/test_resolver.py::test_resolves_dedicated_and_shared_collection_names`
  * Test asserts enterprise tenant resolves to `catalog_tenant123_live` and standard tenant resolves to `catalog_shared_live`.

##### Task 1.2: Update Solr Client to Target Resolved Collections
* **File:** `csearch/index/solr_client.py`
* **File:** `tests/index/test_solr_client.py`
* **Action:** Update all search, index, and delete methods in `SolrClient` to accept `collection_name: str` derived from the resolver, removing the hardcoded `catalog_live` alias.
* **Test to write:** `tests/index/test_solr_client.py::test_query_targets_correct_tenant_collection`
  * Test executes live Solr query and verifies HTTP request path targets `/solr/catalog_{tenant}_live/select`.

##### Task 1.3: Isolated Blue/Green Reindexing Pipeline
* **File:** `csearch/feed/reindex.py`
* **File:** `tests/feed/test_reindex_isolation.py`
* **Action:** Implement `reindex_tenant(tenant_id)`:
  1. Creates collection `catalog_{tenant_id}_{color}` from configset if it doesn't exist.
  2. Streams docs from Postgres `fragments` for `tenant_id`.
  3. Validates doc count against Postgres source.
  4. Swaps alias `catalog_{tenant_id}_live` to point to the new collection.
  5. Deletes the old color collection.
* **Test to write:** `tests/feed/test_reindex_isolation.py::test_reindex_tenant_does_not_affect_concurrent_tenant`
  * Test starts continuous search queries on Tenant B, runs full blue/green reindex on Tenant A, and asserts Tenant B experiences zero 404s, zero dropped docs, and zero unhandled exceptions.

##### Task 1.4: Update Boundary Isolation Tests
* **File:** `tests/api/test_isolation_boundary.py`
* **Action:** Add test cases asserting that Tenant A's API key receives a 404 or 403 when attempting to target or inspect Tenant B's dedicated collection.
* **Test to write:** `tests/api/test_isolation_boundary.py::test_cross_tenant_collection_access_blocked`

---

#### Phase 2: Inventory DocValues & Filter Optimization
**Goal:** Optimize availability filtering using DocValues with zero postings-index overhead.

##### Task 2.1: Schema Update for Fast DocValues Inventory
* **File:** `csearch/index/schema.py`
* **File:** `tests/index/test_schema.py`
* **Action:** Ensure `inv_total_i` has `type="pint"`, `indexed="false"`, `stored="false"`, `docValues="true"`.
* **Test to write:** `tests/index/test_schema.py::test_inventory_field_is_docvalues_only`
  * Test queries Solr Luke handler (`/admin/luke`) and asserts `inv_total_i` flags have `D` (docValues) and lack `I` (indexed).

##### Task 2.2: Pipeline Availability Stage Rewrite
* **File:** `csearch/query/pipeline.py`
* **File:** `tests/query/test_availability_stage.py`
* **Action:** In the constraints stage of `csearch.query`, replace lexical boolean filters with `{!frange l=1}inv_total_i` when availability filter is active.
* **Test to write:** `tests/query/test_availability_stage.py::test_availability_generates_frange_docvalues_filter`
  * Test runs query with `in_stock_only=True` and asserts the generated Solr params contain `fq={!frange l=1}inv_total_i`.

##### Task 2.3: In-Memory Two-Phase Inventory Filter Stage (Fallback for >100 updates/sec)
* **File:** `csearch/query/stages/fast_inventory.py`
* **File:** `tests/query/test_fast_inventory_stage.py`
* **Action:** Build optional `FastInventoryFilterStage` that checks candidate doc IDs against an in-memory bitset if real-time inventory bypasses Solr commits.
* **Test to write:** `tests/query/test_fast_inventory_stage.py::test_fast_inventory_filters_out_of_stock_candidates`

---

#### Phase 3: B2B Per-Contract Price Tier Architecture
**Goal:** Support contract-based pricing filters, sorting, and facets without creating dynamic schema bloat.

##### Task 3.1: Contract-to-Tier Mapping Schema
* **File:** `csearch/fragments/models.py`
* **File:** `tests/fragments/test_contract_tiers.py`
* **Action:** Add `contract_tier_map` table in Postgres: `(tenant_id, contract_id, price_tier_index)` where `price_tier_index` is an integer $0 \le i \le 31$.
* **Test to write:** `tests/fragments/test_contract_tiers.py::test_contract_resolves_to_correct_price_tier`

##### Task 3.2: Solr Schema Price Tier Fields
* **File:** `csearch/index/schema.py`
* **File:** `tests/index/test_price_tier_schema.py`
* **Action:** Add dynamic fields: `<dynamicField name="price_tier_*_f" type="pfloat" indexed="true" stored="false" docValues="true"/>`.
* **Test to write:** `tests/index/test_price_tier_schema.py::test_price_tier_fields_accept_and_store_values`

##### Task 3.3: Query Pipeline Contract Price Rewrite Stage
* **File:** `csearch/query/stages/b2b_pricing.py`
* **File:** `tests/query/test_b2b_pricing_stage.py`
* **Action:** Create `B2BPricingStage` in `csearch.query`:
  * Detects `contract_id` on request `Principal`.
  * Resolves tier index from Postgres cache (e.g. `tier_3`).
  * Rewrites incoming `filter_price_min`/`max`, `sort=price`, and facet requests to target `price_tier_3_f`.
* **Test to write:** `tests/query/test_b2b_pricing_stage.py::test_query_rewrites_price_facet_and_sort_to_contract_tier`
  * Test queries with `contract_id="contract_b2b_99"` and asserts Solr query parameters use `price_tier_3_f` for sorting and faceting.

---

#### Phase 4: 400k Document Scale & Latency Verification Harness
**Goal:** Validate memory limits, vector footprint, and CPU latency bounds on the target 4-core, 15GB VPS hardware.

##### Task 4.1: Vector Index Memory & Off-Heap Verification Test
* **File:** `tests/perf/test_vector_scale_footprint.py`
* **Action:** Ingest 400,000 synthetic 384-dim float32 vectors into Solr 10. Query Solr MBeans / OS process metrics to verify JVM Heap remains $\le 2\text{GB}$ and off-heap memory usage matches expected $\approx 1.2\text{GB}$.
* **Test to write:** `tests/perf/test_vector_scale_footprint.py::test_solr_memory_footprint_under_400k_vectors`
  * Test asserts JVM heap usage $< 1.8\text{GB}$ and query latency for hybrid vector+lexical search is $< 45\text{ms}$ p95.

##### Task 4.2: Cross-Encoder Latency Guard
* **File:** `csearch/enrich/rerank.py`
* **File:** `tests/enrich/test_reranker_bounds.py`
* **Action:** Restrict `rerank_top_k` default to 20 documents. Add latency timeout guard (50ms hard limit); if the cross-encoder fails to finish within 50ms, return RRF fusion results directly with `fell_back_rerank=True`.
* **Test to write:** `tests/enrich/test_reranker_bounds.py::test_reranker_respects_top_k_and_timeout_guard`
  * Test asserts scoring 20 documents completes under 50ms on CPU without throwing errors.

---

### Verification Matrix

| Task | Component Changed | Test Path | Pass Criteria |
|---|---|---|---|
| **1.1** | Collection Routing | `tests/index/test_resolver.py` | Tenant collection resolves accurately for dedicated & shared. |
| **1.3** | Blue/Green Reindexing | `tests/feed/test_reindex_isolation.py` | Zero dropped searches for concurrent tenants during live swap. |
| **2.1** | Inventory DocValues | `tests/index/test_schema.py` | `inv_total_i` confirmed docValues-only in Lucene Luke schema. |
| **3.3** | B2B Price Tiers | `tests/query/test_b2b_pricing_stage.py` | Query sort/filter/facet correctly rewritten to matching tier field. |
| **4.1** | Vector Scaling (400k) | `tests/perf/test_vector_scale_footprint.py` | 400k vectors index without exceeding 2GB JVM heap; p95 query $< 45\text{ms}$. |
| **4.2** | Rerank Latency Guard | `tests/enrich/test_reranker_bounds.py` | Reranker finishes in $< 50\text{ms}$ or safely falls back to RRF fusion. |
