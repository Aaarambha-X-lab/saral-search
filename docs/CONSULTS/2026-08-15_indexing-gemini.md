# Indexing consult - gemini

Model `gemini-3.5-flash` - finish `STOP` - 28,614 chars

---

### 1. Schema Review: Critical Vulnerabilities & Failures at 1M SKUs

The proposed schema contains several architectural flaws that will cause data loss, indexing failures, or severe performance degradation at a scale of 1,000,000 SKUs per tenant.

```
                  +---------------------------------------+
                  |  FastAPI / Postgres (Source of Truth) |
                  +---------------------------------------+
                               /              \
         Lane A (Bulk/Schema) /                \ Lane B (In-Place Stock/Price)
                             v                  v
                 +---------------+          +---------------+
                 |  Solr Core A  |          |  Solr Core A  |
                 | (Blue/Active) |          | (Direct DV)   |
                 +---------------+          +---------------+
```

#### The Atomic Update / `stored=false` Data Loss Trap
Any field marked as `I=y S=n D=n` (such as `subtitle_{loc}`, `long_description_{loc}`, `features_{loc}`, `keywords_{loc}`, `review_text_{loc}`, and `component_titles_t`) **will be silently deleted** from a document whenever any non-in-place Atomic Update is performed on that document. 

In Apache Solr, an Atomic Update (which occurs on any field where `indexed=true` or `stored=true`, such as your proposed `list_price_f` and `sale_price_f` updates in Lane B) requires Solr to internally reconstruct the document from its existing index. If a field is neither `stored=true` nor has `docValues=true`, Solr cannot read its value from the existing Lucene segment. Consequently, it rebuilds the document without those fields, causing silent, permanent data loss for all search text fields during price updates.

#### The Price Field Lane B Conflict
You have placed `list_price_f` and `sale_price_f` in Lane B (fast-lane updates) but marked them as `I=y S=y D=y`. Because they are `indexed=true`, updates to them **cannot be executed as in-place updates**. They will trigger a full Atomic Update, forcing segment document deletion, reindexing, and triggering the data loss bug described above.

*Correction:* In Solr, fields with `indexed=false stored=false docValues=true` **can still be filtered, sorted, and faceted** (Solr uses DocValues directly for these operations). To make prices updatable in-place in Lane B without triggering document reconstruction:
*   Set price fields to `I=n S=n D=y`.
*   If you must return them in search results, either retrieve them via DocValues projection (`fl=list_price_f`) or hydrate them post-retrieval from Postgres/Redis.

#### Multi-Tenant Isolation Failure
Using a single Solr collection with `tenant_id` as a `HARD` filter (`I=y S=y D=n`) will fail at 1M SKUs across multiple tenants. 
*   **Noisy Neighbor Merges:** A heavy ingestion run for Tenant A forces segment merges that degrade search latency for Tenant B.
*   **Cache Pollution:** The `filterCache` and `documentCache` are shared across the collection; tenant-specific queries will evict each other's cache entries.
*   *Correction:* Implement a **Core-per-Tenant** or **Collection-per-Tenant** model. A scale of 1M SKUs per tenant is the ideal size for dedicated Solr cores.

---

### 2. The Availability Split

The split between `inv_total_i` (`n·n·y` / in-place) and `availability_s` (`y·y·n` / slow-lane filter) is a common but flawed pattern.

```
                     +----------------------------+
                     |  Inventory Change (Qty: 0) |
                     +----------------------------+
                                   |
                     +-------------+-------------+
                     |                           |
                     v                           v
             [ Lane B Update ]           [ Lane A Update ]
            (In-place: Qty = 0)         (Pending Schedule)
                     |                           |
                     v                           v
             +---------------+           +---------------+
             | inv_total_i=0 |           |availability_s |
             |  (Immediate)  |           |  ="IN_STOCK"  |
             +---------------+           +---------------+
                     \                           /
                      \                         /
                       v                       v
               +---------------------------------------+
               | Mismatch: Item filtered as IN_STOCK   |
               | but has 0 inventory (Ghost Stock)     |
               +---------------------------------------+
```

#### What Breaks
If `inv_total_i` drops to `0` via an in-place update in Lane B, but `availability_s` remains `"IN_STOCK"` because Lane A has not run, a query filtering on `availability_s:IN_STOCK` will still return the product. If the UI then prevents purchase because stock is `0`, this creates a broken user experience ("Ghost Stock"). If the search engine sorts by stock, the item appears at the bottom but is still present in filtered lists.

#### The Staleness Window
The staleness window is the duration between the Lane B write and the next Lane A execution. If Lane A runs hourly, the window is up to 60 minutes. In high-velocity commerce, this leads to overselling or false out-of-stock states.

#### The Standard Resolution
Eliminate `availability_s` as an indexed field entirely. Instead, derive availability dynamically at query time using a Solr function query or a DocValues range filter over the in-place updatable fields:

```ldif
# Filter for in-stock items directly using DocValues (highly performant)
fq={!frange l=1}inv_total_i
# Or combine with backorderable flags
fq=({!frange l=1}inv_total_i OR backorderable_b:true)
```

Because `inv_total_i` is `D=y`, this filter runs directly against DocValues, bypassing the inverted index, executing in sub-millisecond times, and ensuring zero staleness.

---

### 3. Ingestion Lanes & Step Mapping

Three lanes are appropriate, but their steps must be designed to avoid processing bottlenecks and data corruption.

```
LANE A: [Claim] -> [Validate] -> [Monotonic] -> [Orphan Park] -> [Merge] -> [Enrich] -> [Map] -> [B/G Build] -> [Verify] -> [Swap]
LANE B: [Claim] -> [Validate] -> [Monotonic] -----------------------------------------> [Map] -> [Direct In-Place Write]
LANE C: [Claim] -> [Validate] -> [Monotonic] -> [Resolve Deps] -----------------------> [Map] -> [Direct Atomic Write]
```

#### Lane A: Catalogue (Full Projection)
*   **Trigger:** Daily/hourly bulk catalog sync, schema changes, or structural product updates.
*   **Steps:**
    1.  **Receive claims:** POST `/feed/(domain)`
    2.  **Validate:** Schema conformity, language completeness.
    3.  **Monotonic guard:** Drop stale replays via Postgres-backed version checks.
    4.  **Orphan park/replay:** Hold variants whose parents are missing.
    5.  **Precedence merge:** Resolve supplier overrides into a canonical document.
    6.  **Hash-gated enrichment:** Compute embeddings (`text_vector`) only if text fields have changed.
    7.  **Map to Solr fields:** Prepare full JSON payload.
    8.  **Blue/Green build:** Index into a side collection (e.g., `tenant_green`).
    9.  **Verify:** Assert minimum document counts and sanity-check key categories.
    10. **Alias swap:** Point `tenant_active` to `tenant_green`.

#### Lane B: Fast (In-Place Updates Only)
*   **Trigger:** Real-time stock transactions, price shifts, popularity score changes.
*   **Steps:**
    1.  **Receive claims:** Real-time event stream (e.g., Kafka/RabbitMQ consumer in FastAPI).
    2.  **Validate:** Minimal (verify SKU exists, value is numeric).
    3.  **Monotonic guard:** Ensure update timestamp is newer than the last processed update for this SKU.
    4.  **Map to Solr fields:** Map to in-place target fields only (`inv_total_i`, `list_price_f`, `sale_price_f`, `popularity_f`).
    5.  **Direct In-Place Write:** Send update payload directly to the active collection with `commitWithin`.
*   **Skipped Steps (from the original 8):** Skips Steps 4 (Orphan park), 5 (Precedence merge), 6 (Enrichment), and 8 (B/G build/swap). These are skipped because Lane B must bypass heavy calculations and write directly to existing documents.

#### Lane C: Relations (Dependency-Driven)
*   **Trigger:** Bundle component changes, variant axis additions (e.g., a new color added to a style).
*   **Steps:**
    1.  **Receive claims:** Relation change events.
    2.  **Validate:** Verify referential integrity in Postgres.
    3.  **Monotonic guard:** Standard version check.
    4.  **Resolve dependencies:** Query Postgres to fetch all sibling variants and rebuild the variant array or parent titles.
    5.  **Map to Solr fields:** Construct relational fields (`variant_ids`, `axis_vals_{axis}`, `component_titles_t`).
    6.  **Direct Atomic Update:** Send atomic update payload to the active collection.
*   **Skipped Steps:** Skips Steps 6 (Enrichment) and 8 (B/G build/swap). This ensures relational updates do not trigger full re-indexing of static content.

---

### 4. Partial Updates at 1M SKUs

#### In-Place vs. Atomic Updates

| Feature | In-Place Update | Atomic Update |
| :--- | :--- | :--- |
| **Internal Solr Action** | Modifies DocValues sidecar files directly on disk. | Marks old document as deleted; re-indexes a fully reconstructed new document. |
| **Segment Merge Impact** | Zero. No new documents or deletions are created. | High. Generates deleted documents, forcing background segment merges. |
| **Field Requirements** | Target fields must be `indexed=false stored=false docValues=true`. | Target fields can be `indexed=true` or `stored=true`. All *other* fields must be reconstructible. |
| **CPU / IO Cost** | Extremely low (limited to updating numeric/boolean arrays). | High (CPU bound on tokenization, IO bound on writing new segments). |

#### Commit Strategy
*   **Never** issue hard commits (`commit=true`) from the ingestion client.
*   Use `commitWithin` on every Lane B and Lane C write request. For 1M SKUs, set `commitWithin=5000` (5 seconds). This allows Solr to batch incoming updates into a single memory segment.
*   Configure `solrconfig.xml` with:
    *   `autoSoftCommit`: `maxTime=10000` (10 seconds). This makes updates visible to searchers without writing to disk.
    *   `autoCommit` (Hard Commit): `maxTime=60000` (60 seconds) and `openSearcher=false`. This flushes segments to disk and truncates the transaction log without invalidating search caches.

#### Segment Merge Impact & Update Rate Thresholds
At 1M SKUs, if you run atomic updates at more than **100 updates/second**, Solr will suffer from CPU throttling and search latency spikes due to segment merge storms. The Lucene `TieredMergePolicy` will constantly trigger background threads to merge small segments containing high ratios of deleted documents.

If your update rate exceeds **50 updates/second for Atomic Updates** or **1,000 updates/second for In-Place Updates**, you must implement **Micro-Batching** in your FastAPI layer:
*   Buffer incoming updates in Redis.
*   Every 2 seconds, flush buffered updates as a single bulk JSON update request to Solr.

---

### 5. Document Granularity

For a commerce platform with 1,000,000 SKUs, **Variant-as-Document** is the correct architecture.

```
Variant-as-Document (Recommended)
+--------------------------------------------------+
| Doc ID: SKU_RED_SM                               |
| Parent ID: PROD_123                              |
| Brand: Nike  | Color: Red  | Size: SM            |
+--------------------------------------------------+

Parent + Child Blocks (High Ingest Penalty)
+--------------------------------------------------+
| Parent Doc: PROD_123                             |
| Brand: Nike                                      |
|   +--------------------------------------------+ |
|   | Child Doc: SKU_RED_SM                      | |
|   | Color: Red  | Size: SM                     | |
|   +--------------------------------------------+ |
+--------------------------------------------------+
```

#### Comparison Matrix

| Metric | Variant-as-Document | Product-as-Document (Flattened) | Parent + Child Blocks |
| :--- | :--- | :--- | :--- |
| **Index Size (1M SKUs)** | ~3GB to 5GB (Very small) | ~1GB (Smallest) | ~4GB to 6GB |
| **Ingest Complexity** | Low (Standard flat indexing) | High (Requires complex array merges) | Extremely High (Nested syntax) |
| **Update Amplification** | Low (Updates touch single SKU) | High (Any variant change updates whole product) | Severe (Updating one child re-indexes entire block) |
| **In-Place Updates** | Fully supported | Impossible (Nested structures block in-place) | Highly complex and error-prone |

#### The Parent-Child Re-index Penalty
If you use Parent-Child nested documents (`_root_`, `_nest_path_`), an update to a single child's stock (`inv_total_i`) requires Solr to reindex the **entire block** (the parent and all sibling variants). If a product has 30 variants, updating the stock of one variant causes 31 document writes. This invalidates the benefits of Lane B.

#### Verdict
**Variant-as-Document** is the optimal choice. The data duplication (e.g., indexing the same brand and category path on all variants) is a minor issue at 1M SKUs, requiring less than 5GB of RAM to cache. You must commit to this design before onboarding your first customer, as transitioning from flat documents to nested blocks requires a complete rewrite of both query parsers and ingestion pipelines.

---

### 6. Solr 10 at Index Time

| Feature / Component | Status | Recommendation at 1M SKUs |
| :--- | :--- | :--- |
| **Update Request Processors (URPs)** | `[STABLE]` | **Use with caution.** Keep URP chains minimal. Do not use Javascript/Groovy script URPs; they degrade ingestion throughput. Perform all field mapping in Python/FastAPI. |
| **Signature / Dedup** | `[STABLE]` | **Do not use.** Do not use `SignatureUpdateProcessorFactory` in Solr. Deduplication must be handled in Postgres and validated in FastAPI using the monotonic guard. |
| **Document Classification** | `[RECENT]` | **Do not use.** Solr's built-in document classifier is slow and hard to train. Perform categorization in your enrichment step (Step 6) using Python. |
| **Field Mutation URPs** | `[STABLE]` | **Do not use.** Avoid `RegexReplaceProcessorFactory` or `TrimFieldUpdateProcessorFactory`. These operations are faster and easier to test when implemented in Python. |
| **Language Detection URP** | `[STABLE]` | **Do not use.** Your ingestion feed already specifies the locale. Explicitly map text to `title_en` or `title_es` in FastAPI rather than relying on Solr to detect the language. |
| **DenseVectorField HNSW** | `[RECENT]` | **Critical.** For `text_vector` (384 float dimensions), configure the HNSW parser in `schema.xml` with: <br>`vectorDimension="384"`<br>`similarityFunction="cosine"`<br>`M="16"` (Max connections per node)<br>`efConstruction="100"` (Trade-off: index time vs. recall accuracy). |

---

### 7. Unit of Measure (UoM) Architecture

The proposed design (`uom`, `uom_conv_f`, `price_basis`, `unit_price_f`) works only under a specific condition: **one SKU represents exactly one sellable UoM.**

```
Variant-as-Document UoM Mapping
+-----------------------------------------------------------------+
| SKU: SKU-123-BOX                                                |
| Title: 10mm Bolts (Box of 100)                                  |
| Price: $10.00  | UoM: Box  | Conv: 100  | Unit Price: $0.10     |
+-----------------------------------------------------------------+
| SKU: SKU-123-PALLET                                             |
| Title: 10mm Bolts (Pallet of 10000)                             |
| Price: $800.00 | UoM: Pallet | Conv: 10000 | Unit Price: $0.08  |
+-----------------------------------------------------------------+
```

#### The B2B Industrial Trap
In B2B, a single product page often allows ordering the *same* SKU in multiple units of measure (e.g., "Each", "Box of 100", "Pallet"). If you attempt to model these as dynamic fields or JSON arrays inside a single Solr document, you cannot support accurate sorting or filtering by price.

#### The Correct Index Design
Each sellable UoM must be indexed as a **distinct variant document** in Solr.
*   `sku`: `SKU-123-BOX` and `SKU-123-PALLET` are indexed as separate documents.
*   `product_id`: Both share `PROD-123` to group them on the product detail page.
*   `unit_price_f`: Calculated during ingestion (`sale_price_f / uom_conv_f`) and indexed as `I=n S=n D=y` (In-place updatable). This allows range filtering and sorting on unit prices (e.g., "Show me the cheapest option per 100g").

---

### 8. Contract Pricing

Your proposal to index price tiers and hydrate exact contract prices post-retrieval is correct, but requires clear performance boundaries.

```
                   +----------------------------+
                   |  Solr Search Query         |
                   +----------------------------+
                                 |
                                 v (Returns Top 48 SKUs)
                   +----------------------------+
                   |  FastAPI Hydration Layer   |
                   +----------------------------+
                    /            |             \
                   /             |              \
                  v              v               v
            [Redis Cache]  [Redis Cache]   [Redis Cache]
            (SKU:Cust A)   (SKU:Cust B)    (SKU:Cust C)
                  \              |              /
                   \             |             /
                    v            v            v
                   +----------------------------+
                   |  Hydrated JSON Response    |
                   +----------------------------+
```

#### Hydration Bottleneck Thresholds
*   **Result Set Size:** Hydration is fast only when applied to the **currently rendered page** (e.g., 24 to 48 products). 
*   **Latency:** Fetching contract prices for 48 SKUs from a fast in-memory store (Redis or KeyDB) using pipeline reads (`MGET`) takes **< 2 milliseconds**.
*   **The Bottleneck:** If the query layer attempts to hydrate prices for sorting or filtering across the entire search result set (e.g., 10,000 matches), the system will bottleneck. You cannot perform 10,000 key-value lookups per search query without increasing latency past 100ms.

#### The Index Rule
The index must carry the **maximum possible discount price** or **standard tier prices** as fallback fields. If a user must filter by "Price < $50", the filter runs against the standard tier price in Solr. The exact contract price is then hydrated on the returned page. If strict contract-price filtering is required, you must map customers to a limited set of "Price Groups" (e.g., 10 groups) and index those groups as separate fields (`price_grp_f_{id}`).

---

### 9. Store-Level Inventory Scaling (`quantity_by_location`)

Your proposed design (`inv_loc_{id}_i` as `n·n·y`) **does not scale** if you have thousands of store locations.

#### Why it Fails
If you have 1,000 stores, adding a dynamic field per store results in 1,000 fields per document. Across 1,000,000 SKUs, this creates **1 billion DocValues fields**. This causes:
*   Severe JVM Heap exhaustion due to field cache overhead.
*   Slow segment merges, as Solr must merge 1,000 DocValues files per segment.
*   Slow cluster state propagation.

#### The Correct Index Design
Do not index individual store quantities as separate fields in Solr. Use one of these patterns:

```
Option A: Multi-Valued Availability List (For filtering only)
+--------------------------------------------------+
| SKU: SKU-123                                     |
| stores_in_stock_mv: [ "S-101", "S-204", "S-999" ]| (I=y S=n D=n)
+--------------------------------------------------+

Option B: Regional Aggregation
+--------------------------------------------------+
| SKU: SKU-123                                     |
| qty_region_east_i: 450                           | (I=n S=n D=y)
| qty_region_west_i: 12                            |
+--------------------------------------------------+
```

*   **Option A: Multi-Valued Availability List (Filter-only):** Index a single multi-valued string field `stores_in_stock_mv` containing only the IDs of stores where the SKU has stock > 0.
    *   *Update Strategy:* Use Lane B to append/remove store IDs. Filtering for store availability is fast: `fq=stores_in_stock_mv:S-101`.
*   **Option B: Regional Aggregation:** Group your thousands of stores into 5-10 logistical regions. Index only the regional stock levels (`qty_region_east_i`). Hydrate the exact store stock post-retrieval from Redis.

---

### 10. Deletes, Delists, and Tenancy

#### Hard vs. Soft Deletes
*   **Hard Deletes:** Sending `deleteByQuery` (`lifecycle_status:discontinued`) is slow. It marks documents as deleted in Lucene segments, which increases merge overhead and invalidates caches.
*   **Soft Deletes:** Use `exclude_b:true` (`I=y S=n D=y`) to immediately hide products from search queries.
*   **Clean-up Process:** Use FastAPI to apply soft deletes in real-time. Then, let the nightly Lane A Blue/Green rebuild purge discontinued items by omitting them from the new index build.

#### The Active Feed ID Pattern (For Feed Mismatches)
If a tenant sends a bulk feed, you can detect deleted items by comparing the feed contents with the index:
1.  Generate a unique `run_id` (e.g., UUID) at the start of the Lane A run.
2.  Index all incoming documents with `feed_run_id_s: [UUID]`.
3.  Once indexing is complete, issue a delete query: `deleteByQuery: tenant_id:T1 AND -feed_run_id_s:[UUID]`.
4.  This removes any items that were missing from the latest feed.

#### Tenant Isolation during Rebuilds
To rebuild a 1M SKU index for Tenant A without affecting Tenant B:
*   Configure **Collection-per-Tenant** (e.g., `tenant_A_active`, `tenant_B_active`).
*   During a rebuild for Tenant A, write data to a temporary collection: `tenant_A_rebuild`.
*   Once verified, swap the alias `tenant_A_active` to point to `tenant_A_rebuild`.
*   This keeps Tenant B's collections, caches, and performance stable.

---

### 11. Failure Points: Scaling from 5,000 to 1,000,000 SKUs

```
5k SKUs            50k SKUs             250k SKUs            500k SKUs            1M SKUs
--+-------------------+--------------------+--------------------+-------------------+-->
  |                   |                    |                    |                   |
  v                   v                    v                    v                   v
Atomic Updates      JVM Heap             Contract Hydration   Store Stock         B/G Rebuilds
fail on S=n fields  exhausted by HNSW    bottlenecks          causes OOM          take >4 hours
```

1.  **At ~10,000 SKUs:**
    *   *Failure:* Atomic updates on documents with `stored=false` fields will fail or cause data loss.
    *   *Fix:* Ensure all text fields are either `stored=true` or that updates are strictly in-place (`I=n S=n D=y`).
2.  **At ~50,000 SKUs:**
    *   *Failure:* JVM Heap exhaustion due to vector indexing. The HNSW algorithm for `text_vector` builds graphs in memory, which will trigger Out-Of-Memory (OOM) errors during segment merges if the heap is too small.
    *   *Fix:* Set Solr JVM Heap to at least 16GB and allocate off-heap memory for Lucene's direct buffers.
3.  **At ~250,000 SKUs:**
    *   *Failure:* Contract price hydration bottlenecks. If the application attempts to fetch contract prices for more than 100 SKUs per request, search response times will exceed 100ms.
    *   *Fix:* Limit page size to 48 items and use pipeline reads in Redis.
4.  **At ~500,000 SKUs:**
    *   *Failure:* Store-level inventory updates (`inv_loc_{id}_i`) cause OOM errors due to field cache bloat from having too many dynamic fields.
    *   *Fix:* Transition to regional stock fields or use a multi-valued `stores_in_stock_mv` field.
5.  **At ~1,000,000 SKUs:**
    *   *Failure:* Full Blue/Green rebuilds take over 4 hours because the system uses single-threaded database reads and sequential Solr writes.
    *   *Fix:* Implement parallelized partitioning in FastAPI (e.g., fetching and indexing 50,000 SKU chunks concurrently).

---

### 12. Complete Ingestion Specification

#### Hardware Recommendation (Per 1M SKUs / Tenant)
*   **CPU:** 8 vCPUs (Optimized for concurrent segment merges and vector search calculations).
*   **RAM:** 32GB (16GB allocated to Solr JVM Heap, 16GB left for OS page cache).
*   **Disk:** 100GB NVMe SSD (High IOPS are required for concurrent writes and merges).

#### Ingest Flow Architecture

```
                                  [ FastAPI Ingestion Entry ]
                                               |
                     +-------------------------+-------------------------+
                     |                                                   |
                     v                                                   v
          [ Lane A: Bulk Catalog ]                           [ Lane B: Fast Stock/Price ]
                     |                                                   |
         Batch Size: 50,000 SKUs                            Batch Size: 1,000 SKUs (Redis Buffer)
         Write Target: Blue/Green Core                      Write Target: Active Core
         Commit: Hard commit on swap                        Commit: commitWithin=5000
```

#### Field Policy Configurations

```xml
<!-- schema.xml Definitions -->

<!-- Unique Identifiers -->
<field name="sku" type="string" indexed="true" stored="true" docValues="true" required="true"/>
<field name="product_id" type="string" indexed="true" stored="true" docValues="true"/>

<!-- Search Text: Must be stored=true to prevent data loss during atomic updates -->
<field name="title_en" type="text_en" indexed="true" stored="true" docValues="false"/>
<field name="title_es" type="text_es" indexed="true" stored="true" docValues="false"/>
<field name="keywords_en" type="text_en" indexed="true" stored="true" docValues="false" multiValued="true"/>

<!-- In-Place Updatable Fields: Must be indexed=false, stored=false, docValues=true -->
<field name="inv_total_i" type="int" indexed="false" stored="false" docValues="true"/>
<field name="list_price_f" type="float" indexed="false" stored="false" docValues="true"/>
<field name="sale_price_f" type="float" indexed="false" stored="false" docValues="true"/>
<field name="popularity_f" type="float" indexed="false" stored="false" docValues="true"/>

<!-- Dense Vector Field -->
<field name="text_vector" type="knn_vector" vectorDimension="384" similarityFunction="cosine" M="16" efConstruction="100"/>
```

#### FastAPI Update Payload Strategies

##### 1. In-Place Update (Lane B - Stock & Price)
This payload modifies only DocValues fields. It does not reindex the document or create deleted segments.

```json
[
  {
    "sku": "SKU-RED-SM",
    "inv_total_i": {"set": 142},
    "sale_price_f": {"set": 19.99}
  }
]
```

##### 2. Atomic Update (Lane C - Relations)
This payload modifies indexed fields. It requires all non-updated fields to be `stored=true` or have `docValues=true` to prevent data loss.

```json
[
  {
    "sku": "SKU-RED-SM",
    "variant_ids": {"set": ["SKU-RED-SM", "SKU-RED-MD", "SKU-RED-LG"]}
  }
]
```

#### Ingestion Step Configurations

```
                                  +-----------------------+
                                  | FastAPI Ingestion API |
                                  +-----------------------+
                                              |
                     +------------------------+------------------------+
                     |                                                 |
                     v                                                 v
         [ Lane A: Bulk Ingest ]                           [ Lane B: Fast Ingest ]
                     |                                                 |
         1. Parse Postgres DB                              1. Consume stock/price events
         2. Validate schema & locales                      2. Validate SKU existence
         3. Filter stale versions                          3. Apply monotonic timestamp check
         4. Generate 384-dim vector                        4. Buffer updates in Redis
         5. Map to Solr JSON payload                       5. Flush to Solr every 2 seconds
         6. Post to 'tenant_rebuild' collection               (Use commitWithin=5000)
         7. Verify document counts
         8. Swap alias 'tenant_active'
```
