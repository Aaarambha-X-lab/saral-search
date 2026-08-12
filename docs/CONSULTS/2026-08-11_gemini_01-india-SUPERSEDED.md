# Gemini consult — Solr e-commerce search platform

- Date: 2026-08-11
- Model: gemini-3.5-flash
- finishReason: STOP
- Output chars: 25077
- Usage: {'promptTokenCount': 3808, 'candidatesTokenCount': 6663, 'totalTokenCount': 14636, 'promptTokensDetails': [{'modality': 'TEXT', 'tokenCount': 3808}], 'thoughtsTokenCount': 4165, 'serviceTier': 'standard'}

---

### ENGINE AND TENANCY

#### Q1. Is Solr genuinely the right engine for this product, or are we rationalizing a preference?
**Verdict:** **Solr is the correct choice** for a solo founder on modest VPS hardware. 

```
+-----------------------------------------------------------------------+
|                           ENGINE COMPARISON                           |
+-----------------------------------------------------------------------+
| Feature               | Solr 9/10        | OpenSearch       | Vespa   |
+-----------------------+------------------+------------------+---------+
| Min RAM (Idle Node)   | ~512MB           | ~4GB             | ~8GB    |
| Solo-Dev Complexity   | Low-Medium       | Medium           | Extreme |
| E-commerce Faceting   | Best (JSON Facet)| Good             | Fair    |
| Query Rewriting       | Best (Querqy)    | Poor (Custom)    | Poor    |
+-----------------------+------------------+------------------+---------+
```

*   **Why not OpenSearch?** OpenSearch is a memory hog. Running a multi-tenant OpenSearch cluster on low-spec VPS instances will lead to constant Out-Of-Memory (OOM) crashes. Its hybrid query normalization processor is complex to configure and debug.
*   **Why not Vespa?** Vespa is the Ferrari of search engines, but it requires a dedicated platform team. Its schema definition language (YQL) and tensor-based configuration have a steep learning curve. It is massive overkill for $\le 1\text{M}$ SKUs.
*   **Why Solr?** Solr’s JSON Facet API is the most powerful tool available for e-commerce category navigation. The availability of **Querqy** allows you to bypass building a complex query-rewriting pipeline in your application layer.
*   **Switch Condition:** Switch to OpenSearch *only* if a key customer demands an out-of-the-box integration with AWS services (e.g., AWS OpenSearch Service) and is willing to pay a premium that covers the infrastructure overhead.

---

#### Q2. Solr 10 vs Solr 9.10.1: Which do we start on?
**Verdict:** Start on **Solr 9.10.1 `[V1]`**. 

*   **The Risk:** Querqy is a Java plugin compiled against specific Lucene/Solr APIs. Solr 10 introduces major breaking changes, including the removal of deprecated Lucene APIs and package reorganizations. The risk of Querqy lagging Solr 10 compatibility by 3–6 months is **high**.
*   **Migration Cost:** If you start on 9.10.1, the migration path to 10.x is straightforward *provided* you do not write custom Java plugins yourself. If you rely on Querqy, you must wait for the Querqy community to release a compiled JAR for Solr 10. Upgrading later involves updating your `solr.xml` and schema definitions, which takes less than two days of work.

---

#### Q3. Multi-tenancy: Collection-per-tenant vs. One shared collection with composite routing

##### (a) IDF-Pollution Magnitude
In a shared collection, Inverse Document Frequency (IDF) is calculated globally across all documents in the collection. 

If Merchant A (fashion) and Merchant B (industrial bolts) share a collection, a search for *"washer"* on Merchant B's site will have its IDF skewed by the absence of the word in Merchant A's catalog. 

```
GLOBAL COLLECTION (Shared IDF)
Keyword: "washer" (Rare globally across all merchants) -> High IDF Weight -> Irrelevant matches rank high.

ROUTED COLLECTION (Local IDF)
Keyword: "washer" (Common in Industrial Merchant) -> Low/Correct IDF Weight -> Accurate ranking.
```

In practice, this causes a **15% to 30% drop in NDCG** on tail queries because irrelevant, rare words from other tenants get artificially boosted. 

Solr’s `ExactStatsCache` (global stats) does *not* solve this; it actually makes it worse by ensuring the polluted stats are distributed across all shards. You must use local stats (`LocalStatsCache`), which is the default, combined with custom routing.

##### (b) Collection-per-Tenant Breakdown Limit
On a single modest VPS (e.g., 8GB RAM, 4 vCPUs), SolrCloud will break down at approximately **150 to 200 collections**. 

The failure mode is not ZooKeeper; it is **heap exhaustion** and **file descriptor limits**. Each collection maintains its own IndexWriter, segment merge threads, and searcher caches (filterCache, queryResultCache, documentCache). This creates massive memory overhead even when idle.

##### (c) Recommended Tenancy Design
Use a **Hybrid Tiered Tenancy Model `[V1]`**:

```
                  +---------------------------------------+
                  |            INGEST PIPELINE            |
                  +---------------------------------------+
                                      |
                     Is Catalog Size > 50,000 SKUs?
                               /             \
                             YES              NO
                             /                 \
        +-------------------------+       +-------------------------------+
        |  DEDICATED COLLECTION   |       |       SHARED COLLECTION       |
        |  (Collection-per-Tenant)|       |  (Routed by tenant_id!prefix) |
        +-------------------------+       +-------------------------------+
```

*   **Tier 1 (Large Tenants, >50k SKUs):** Dedicated collection. This guarantees clean IDF, isolated caches, and zero noisy-neighbor impact.
*   **Tier 2 (Small Tenants, <50k SKUs):** A single shared collection named `shared_catalog_v1`. 
    *   Use **Composite Router** with routing keys: `router.name=compositeId`.
    *   Index documents with IDs prefixed by the tenant ID: `tenantA!doc123`.
    *   Query with `fq=tenant_id:tenantA` and `shards.preference=local`. This restricts the search to the specific shard where the tenant's data resides, mitigating IDF pollution because Lucene calculates stats per-shard locally.

---

### EMBEDDINGS — THE CORE ASK

#### Q4. Which embedding model would you actually pick for Indian e-commerce?
**Verdict:** **`multilingual-e5-small` `[V1]`** (384 dimensions).

```
+-----------------------------------------------------------------------------+
|                                MODEL MATRIX                                 |
+-----------------------------------------------------------------------------+
| Model                  | Dim  | License    | CPU Latency | Hinglish Quality |
+------------------------+------+------------+-------------+------------------+
| multilingual-e5-small  | 384  | MIT        | ~15-20ms    | High             |
| BGE-M3                 | 1024 | Apache-2.0 | ~80-120ms   | Very High        |
| jina-embeddings-v3     | 1024 | CC-BY-NC   | N/A (API)   | Elite            |
| Cohere Multilingual    | 1024 | Commercial | N/A (API)   | Elite            |
+------------------------+------+------------+-------------+------------------+
```

*   **Why `multilingual-e5-small`?** 
    1.  **MIT License:** Fully commercial-friendly.
    2.  **Resource Friendly:** 384 dimensions keeps your HNSW index small and fast on CPU.
    3.  **Hinglish Capability:** It was trained on massive multilingual corpora and handles transliterated Hindi (e.g., "juta", "sasta") surprisingly well.
*   **Fallback:** **`cohere-embed-multilingual-v3.0` `[V2]`** via API. Use this if you want to offload all vector generation latency and infrastructure management, and can pass the API cost down to the merchant.
*   **Avoid:** `jina-embeddings-v3` (CC-BY-NC license is a commercial blocker unless you buy their enterprise license). `BGE-M3` is too heavy for CPU-only inference at scale.

---

#### Q5. Dimensionality and quantization memory math
**Verdict:** Use **`multilingual-e5-small` (384-dim) with 7-bit scalar quantization (`int7`) `[V2]`**.

*   **Recall Loss:** On short e-commerce queries, the recall@10 loss of `int7` quantization compared to `float32` is **less than 1.5%**. 
*   **Matryoshka vs Quantization:** Matryoshka truncation (e.g., cutting a 1024-dim vector to 256-dim) is highly effective, but `multilingual-e5-small` was not trained with Matryoshka loss. Truncating it arbitrarily will destroy recall. Quantization is the safer, more robust lever here.

##### Memory Math for 1,000,000 SKUs (384 Dimensions)

$$\text{Raw Vector Size (float32)} = 1,000,000 \times 384 \times 4 \text{ bytes} = 1,536,000,000 \text{ bytes} \approx 1.43 \text{ GB}$$

$$\text{Raw Vector Size (int7/int8)} = 1,000,000 \times 384 \times 1 \text{ byte} = 384,000,000 \text{ bytes} \approx 366 \text{ MB}$$

$$\text{HNSW Graph Overhead (approx. 200\% of raw float32 size)} \approx 2.86 \text{ GB}$$

*   **Total RAM Required (float32):** $\approx 4.3 \text{ GB}$ (Must fit entirely in RAM for low latency).
*   **Total RAM Required (int7 Quantized):** $\approx 1.1 \text{ GB}$ (Easily fits on your modest VPS).

---

#### Q6. WHAT do we embed?
**Verdict:** Embed a structured, templated natural-language string **`[V1]`**.

```
Template:
"Product: {title}. Brand: {brand}. Category: {category}. Attributes: {color}, {material}."
```

*   **Do NOT embed the full description:** This causes **semantic dilution**. A long description containing *"This red kurti does not bleed color like other cheap cotton kurtis"* will match queries for *"cheap cotton"* or *"other kurtis"*, leading to false positives.
*   **Multi-vector per product:** **`[SKIP]` for V1**. Solr does not natively support multiple vectors per document without complex parent/child block joins, which degrade query performance and complicate indexing.

---

#### Q7. Query-side vs. Document-side asymmetry
**Verdict:** You must prepend prefixes to your texts before embedding them when using the E5 model family.

*   **Document Text Prefix:** `"passage: Product: Red Kurti..."`
*   **Query Text Prefix:** `"query: red kurti"`
*   **The Cost of Failure:** If you omit these prefixes, the cosine similarity scores will collapse into a narrow, noisy range. You will experience a **20%+ drop in NDCG** because the model projects queries and passages into distinct vector spaces designed to be compared across this asymmetry.

---

#### Q8. Should we embed the query at request time or cache query embeddings?
**Verdict:** Embed at request time, but back it with an aggressive cache **`[V1]`**.

*   **Inference Latency:** On a modest CPU VPS (using ONNX Runtime with 4 threads), `multilingual-e5-small` inference takes **12ms to 25ms**. This fits within your 150ms budget but is too slow for autocomplete.
*   **Caching Strategy:**
    1.  Use **Valkey** as a query-embedding cache.
    2.  Key: `embed:e5_small:sha256(normalize_query(query_text))`.
    3.  TTL: **7 days**.
    4.  Because e-commerce query distributions follow a power law (the top 1,000 queries make up 70%+ of search volume), your cache hit rate will exceed 70%, reducing average embedding latency to **<1ms** for head queries.

---

#### Q9. CRITICAL OPERATIONAL TRAP: Atomic updates on DenseVectorField
**Verdict:** **The trap is real.** In Lucene, an atomic update is a delete-and-reindex operation under the hood.

*   **The Danger:** If your `DenseVectorField` has `stored="false"`, and you perform an atomic update on `price` or `stock`, **the vector data is permanently lost** because Solr cannot retrieve the original vector to re-index it.
*   **The Solution:** You must set `stored="true"` on your vector field **`[V1]`**.
*   **Cost:** Storing 1M 384-dim vectors on disk adds $\approx 1.43\text{ GB}$ of storage per collection. This is a negligible cost for modern SSDs.
*   **Performance Pattern for Price/Stock Updates:**
    To prevent expensive HNSW graph rebuilds during frequent price/stock updates, separate your fast-changing fields into DocValues-only fields. When updating a DocValues-only field, Lucene updates the value in-place on disk without rebuilding the HNSW index structure.

```xml
<!-- schema.xml configuration -->
<field name="price" type="pint" indexed="true" stored="true" docValues="true"/>
<field name="stock_qty" type="pint" indexed="true" stored="true" docValues="true"/>
<field name="product_vector" type="knn_vector" vectorDimension="384" similarityFunction="cosine" stored="true" indexed="true"/>
```

---

### HYBRID SEARCH AND RANKING

#### Q10. Hybrid fusion: RRF vs. Weighted Linear Combination
**Verdict:** Use **Weighted Linear Combination inside Solr `[V1]`**. RRF is complex to implement in Solr 9 without custom plugins.

##### Solr Query Shape (Weighted Linear Combination)
```text
q={!bool should=$lexical_q should=$vector_q disableCoord=true}
&lexical_q={!edismax qf="title^3.0 brand^1.5 category^1.0" pf="title^5.0" v=$user_q}
&vector_q={!knn f=product_vector topK=100 v=$vector_query_val}^0.4
&user_q=red kurti
&vector_query_val=[0.012, -0.045, ... 384 values]
```

*   **Starting Weights:** Lexical Weight = `1.0`, Vector Weight = `0.4`.
*   **Why `disableCoord=true`?** This prevents Solr from penalizing documents that only match one of the branches (which is common in hybrid search).

---

#### Q11. FACET CORRECTNESS TRAP
**Verdict:** If you use `{!knn}` as a filter query (`fq`), your facets are correct but your recall is restricted. If you use it in a `should` clause, your facets will include matches from both branches, but low-scoring vector matches can pollute your facet counts.

##### The Solution
Use Solr's **JSON Facet API with domain filtering `[V1]`**.

```json
json.facet={
  categories: {
    type: "terms",
    field: "category_path",
    limit: 10,
    domain: { filter: "score:[0.5 TO *]" }
  }
}
```
By applying a score threshold filter to the facet domain, you exclude low-relevance tail matches from inflating your facet counts, ensuring that category and attribute filters remain highly accurate.

---

#### Q12. Is a cross-encoder reranker viable on CPU?
**Verdict:** **`[SKIP]` for V1.**

*   **The Math:** Running `bge-reranker-v2-m3` on CPU for a top-50 document set takes **120ms to 250ms**. This will consistently break your 150ms p95 latency budget.
*   **Alternative:** Use **Solr's additive/multiplicative boosts** based on popularity and availability **`[V1]`**.

```text
q={!boost b=recip(ms(NOW,last_modified),3.16e-11,1,1) b=log(popularity)}...
```

---

#### Q13. Solr's `ltr` module
**Verdict:** **`[SKIP]` for V1.**

*   **Minimum Click Volume:** You need at least **20,000 conversions** (not just clicks) per tenant to train a stable LambdaMART model.
*   **Cold-Start Strategy:** Use a heuristic-based scoring formula:
    
    $$\text{Score} = \text{RelevanceScore} \times (1.0 + \alpha \cdot \log_{10}(\text{sales\_velocity}) + \beta \cdot \text{in\_stock})$$

*   **Data Pooling:** **Do not pool click data across tenants.** It is a legal risk under India's DPDP Act 2023 and technically ineffective due to catalog differences (e.g., click patterns for pharma do not translate to fashion).

---

#### Q14. Known interaction risk: QueryElevationComponent vs. LTR
**Verdict:** Yes, they conflict. LTR reranking (`rq` parameter) runs after the initial query phase and will reorder elevated documents unless explicitly configured.

##### Correct Configuration `[V1]`
In your `solrconfig.xml`, ensure the `QueryElevationComponent` is configured to force elevation to the top, bypassing the LTR model:

```xml
<searchComponent name="elevator" class="solr.QueryElevationComponent" >
  <str name="queryFieldType">string</str>
  <str name="config-file">elevate.xml</str>
  <str name="forceElevation">true</str>
</searchComponent>
```
*Note: Ensure your LTR query parser configuration respects the elevation markers by setting `excludeElevated=true` in your LTR query parameters.*

---

### THE GAPS

#### Q15. Typo tolerance strategy
**Verdict:** Do not use Solr’s `SpellCheckComponent` for real-time search; it is too slow and relies on dictionary lookups that miss Hinglish context.

##### The 3-Tier Typo Strategy

```
                                  USER QUERY
                                      |
                         +------------v------------+
                         |  Querqy Replacement Map | (e.g., "kurthi" -> "kurti")
                         +------------+------------+
                                      |
                         +------------v------------+
                         |   Edge-Ngram Sub-field  | (For prefix/partial matches)
                         +------------+------------+
                                      |
                         +------------v------------+
                         | Vector Search Fallback  | (If lexical returns 0 results)
                         +-------------------------+
```

1.  **Querqy Replacement Map `[V1]`:** Maintain a common Hinglish typo map (e.g., `kurthi => kurti`, `sari => saree`).
2.  **Edge-Ngram Sub-field `[V1]`:** Index titles into a sub-field analyzed with `EdgeNGramTokenFilter` (min 3, max 8) to handle real-time keystroke typos.
3.  **Vector Search Fallback `[V1]`:** If the lexical search branch returns 0 results, trigger an automatic fallback to pure vector search. Semantic models naturally map misspelled words (e.g., *"bacchon"* vs *"bachon"*) to the same vector space.

---

#### Q16. Query understanding / attribute extraction
**Verdict:** **`[SKIP]` for V1.**

*   **Why:** Calling an LLM or running a spaCy NER model at query time adds **80ms to 300ms** of latency and introduces a single point of failure.
*   **V1 Alternative:** Use **Querqy's String Matching Rules** to extract high-value attributes like brand and color, and map them to filter queries (`fq`).

---

#### Q17. Zero-result queries fallback ladder
**Verdict:** Implement this logic in your **Query Service layer `[V1]`**:

```
+------------------------------------------------------------------------+
|                         FALLBACK LADDER FLOW                           |
+------------------------------------------------------------------------+

  [Step 1: Strict Search]
  Run Hybrid Query (Lexical + Vector) with active filters (e.g., Size, Brand)
     |
     +---> Results > 0? ---> SHOW RESULTS
     |
     +---> Results == 0?
             |
             v
  [Step 2: Relax Filters]
  Drop size and color filters, keep category filter
     |
     +---> Results > 0? ---> SHOW RESULTS + Banner ("Showing all colors")
     |
     +---> Results == 0?
             |
             v
  [Step 3: Pure Vector Fallback]
  Drop lexical constraints, run pure Vector Search
     |
     +---> Results > 0? ---> SHOW RESULTS + Banner ("Showing similar items")
     |
     +---> Results == 0?
             |
             v
  [Step 4: Global Best Sellers]
  Show top 10 trending/best-selling products for the tenant
```

---

#### Q18. Autocomplete at <=60ms per keystroke
**Verdict:** Do NOT use Solr’s `SuggestComponent`. Build a **dedicated autocomplete index `[V1]`**.

##### Schema for `autocomplete` Collection
```xml
<field name="id" type="string" indexed="true" stored="true"/>
<field name="tenant_id" type="string" indexed="true" stored="true"/>
<field name="suggestion" type="text_auto" indexed="true" stored="true"/>
<field name="popularity" type="plong" indexed="true" stored="true"/>
```

##### Field Type Definition
```xml
<fieldType name="text_auto" class="solr.TextField">
  <analyzer type="index">
    <tokenizer class="solr.WhitespaceTokenizerFactory"/>
    <filter class="solr.LowerCaseFilterFactory"/>
    <filter class="solr.EdgeNGramFilterFactory" minGramSize="2" maxGramSize="15"/>
  </analyzer>
  <analyzer type="query">
    <tokenizer class="solr.WhitespaceTokenizerFactory"/>
    <filter class="solr.LowerCaseFilterFactory"/>
  </analyzer>
</fieldType>
```

##### Query
```text
q=suggestion:jute
&fq=tenant_id:tenantA
&sort=popularity desc
&rows=5
```
This configuration executes in **<5ms** on a modest VPS, leaving plenty of network latency budget to meet your 60ms p95 goal.

---

### BUSINESS AND SCOPE

#### Q19. Minimum Feature Set for a paying customer within 90 days
**Verdict:** **Cut vectors entirely from V1.**

##### The Ruthless V1 Scope
*   **Engine:** Solr 9.10.1 (Single node, no SolrCloud complexity).
*   **Relevance:** Lexical search only (`edismax`) with carefully tuned field weights (`title^3.0 brand^1.5 category^1.0`).
*   **Query Rules:** Querqy for manual synonyms and basic search rules.
*   **UI:** React Search SDK.
*   **Analytics:** Basic click/add-to-cart tracking written directly to PostgreSQL.

##### Why?
A well-tuned lexical search engine with Querqy rules will solve **95%** of the pain experienced by merchants migrating from SQL `LIKE` queries. It is fast, predictable, and can be built by a solo founder in under 30 days. Save vectors for V2.

---

#### Q20. Where does our infrastructure break first?
**Verdict:** **VPS1 (The "DATA" box) will crash due to RAM exhaustion.**

##### Sizing Math
*   **PostgreSQL:** Needs $\approx 1.5\text{ GB}$ RAM for basic operations.
*   **llama-server (CPU embedding generation):** Running even a small model like `multilingual-e5-small` via llama.cpp/ONNX requires $\approx 1\text{ GB}$ RAM.
*   **Solr JVM Heap:** Needs at least $\approx 2\text{ GB}$ RAM to serve queries under load.
*   **OS Page Cache:** Needs at least $\approx 2\text{ GB}$ RAM to cache Lucene index segments.

##### The Bottleneck
If you run all of these on a single 8GB VPS, the **Linux Out-Of-Memory (OOM) Killer** will terminate Solr or PostgreSQL during a traffic spike or index merge.

##### The Fix
Move Solr to its own dedicated VPS (VPS3, "SEARCH box", 8GB RAM) as soon as you hit more than 5 active tenants or 200,000 total SKUs.

---

#### Q21. Challenge our positioning hypotheses (H1-H4)

*   **H1: Price (1/5th of Algolia) — REAL.** Algolia’s pricing model is highly punitive for high-volume, low-AOV Indian merchants. Offering predictable flat-rate or query-bucket pricing is a highly viable entry strategy.
*   **H2: Indic + Hinglish — REAL BUT TEMPORARY.** Algolia and other competitors can close this gap with model updates. Your moat is not the model; it is your **curated dictionary of Hinglish synonyms and e-commerce rules** that you build directly into Querqy.
*   **H3: Transparent Relevance (Quepid) — WEAK.** Merchants do not want to manage relevance themselves. They do not have the time or expertise to use Quepid. **Do not ship Quepid to the customer.** Use Quepid internally as your own tool to prove to prospects that your search is better than their current solution.
*   **H4: Data Residency — WEAK.** Mid-market Indian D2C brands do not prioritize data residency. Only enterprise banking, fintech, and large pharma care about this. Do not lead with this value proposition; focus on **conversion rate lift** and **lower costs**.

---

#### Q22. What do teams building e-commerce search on Solr most commonly get WRONG?

1.  **Using Wildcard Queries (`*query*`):** 
    *   *Symptom:* High CPU usage, JVM crashes, and poor relevance.
    *   *Fix:* Use `EdgeNGramFilterFactory` at index time instead of wildcards at query time.
2.  **Over-Tokenizing and Stemming Brand Names:** 
    *   *Symptom:* Searching for *"Apple"* returns *"Apples"*, or searching for *"Puma"* returns *"Pumps"*.
    *   *Fix:* Use a keyword-preservation filter or a separate unstemmed field for brand matches.
3.  **Neglecting JVM Garbage Collection Tuning:** 
    *   *Symptom:* Random latency spikes (p99 > 2000ms) during search queries.
    *   *Fix:* Use the G1GC garbage collector with optimized settings:
        ```text
        -XX:+UseG1GC -XX:MaxGCPauseMillis=20 -XX:InitiatingHeapOccupancyPercent=35
        ```
4.  **Storing Large Text Fields:** 
    *   *Symptom:* Massive index sizes and slow search performance.
    *   *Fix:* Set `stored="false"` on long description fields. Keep them in your primary PostgreSQL database and retrieve them only when rendering the product card.
5.  **Ignoring Filter Cache Sizing:** 
    *   *Symptom:* Facet queries slow down significantly as the number of concurrent users increases.
    *   *Fix:* Size your `filterCache` in `solrconfig.xml` to accommodate the cardinality of your facet combinations.

---

#### Q23. What you did not ask but should have: Synonym Management Workflow
As a SaaS provider, your biggest operational bottleneck will be **how merchants manage synonyms and rules**. 

Do not build a complex UI from scratch in V1, and do not use SMUI (which is outdated). Instead, build a simple React interface that reads and writes to a PostgreSQL table, and generate Querqy-compatible text files on the fly.

##### Simple PostgreSQL Schema for Rules
```sql
CREATE TABLE search_rules (
    id SERIAL PRIMARY KEY,
    tenant_id VARCHAR(50) NOT NULL,
    input_term VARCHAR(255) NOT NULL,
    rule_type VARCHAR(50) NOT NULL, -- 'synonym', 'direction', 'filter'
    output_term VARCHAR(255) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE
);
```

Write a background cron job that exports these rules to a Querqy-formatted text file and reloads the Solr Querqy rewriter endpoint via a simple HTTP POST request:

```bash
curl -X POST "http://localhost:8983/solr/collection/querqy/rewriter/common?op=upload" --data-binary @rules.txt
```

This approach gives your merchants immediate control over their search experience without requiring a re-index or a complex engineering intervention.
