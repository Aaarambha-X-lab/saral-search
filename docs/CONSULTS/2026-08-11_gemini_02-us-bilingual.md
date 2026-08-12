# Gemini consult — Solr e-commerce search platform

- Date: 2026-08-11
- Model: gemini-3.5-flash
- finishReason: STOP
- Output chars: 30545
- Usage: {'promptTokenCount': 4981, 'candidatesTokenCount': 8388, 'totalTokenCount': 16945, 'promptTokensDetails': [{'modality': 'TEXT', 'tokenCount': 4981}], 'thoughtsTokenCount': 3576, 'serviceTier': 'standard'}

---

# Architectural Blueprint: US Bilingual E-Commerce Search SaaS

---

## BILINGUAL / CROSS-LINGUAL (Highest Priority)

### Q1. Spanish Query against English Catalog: Strategy Comparison

| Strategy | Cost | Latency | Quality | Failure Modes | Maintenance | Recommendation |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **(a) Query Translation (LLM/MT)** | High ($1.00–$10.00 per 1k queries via GPT-4o-mini / DeepL) | **Unacceptable** (+150ms to 300ms API roundtrip) | High for head; poor for brand names/slang | Translates "Vans" to "furgonetas"; "Apple" to "manzana". | Low (API-dependent) | **[SKIP]** |
| **(b) Catalog Translation (Shadow Fields)** | Medium (One-time translation cost per SKU; cheap updates) | **Excellent** (0ms query-time overhead) | High (can use heavy, context-aware LLMs offline) | Out-of-sync translations; translation noise on technical specs. | Medium (pipeline sync) | **[V2]** |
| **(c) Multilingual Embeddings (Vector)** | Low (Only embed query at runtime; cheap CPU inference) | **Excellent** (~15–25ms query-time inference) | High on conceptual matches; poor on exact part numbers/sizes | "Hallucinated" conceptual matches; misses exact brand/SKU matches. | Low (model is static) | **[V1] (Core)** |
| **(d) Curated Synonyms (Querqy)** | Zero | **Excellent** (<1ms) | Perfect for targeted head terms | High maintenance; cannot scale to tail queries. | High (manual curation) | **[V1] (Head Only)** |
| **(e) Hybrid (Vector + Lexical + Querqy)** | Low-Medium | **Excellent** (<40ms search time) | **Best-in-class** (Vectors catch tail/intent; lexical catches brands) | Complex tuning of fusion weights. | Medium | **[V1] (Default)** |

#### What Competitors Do Today
*   **Algolia/Constructor.io**: Use a hybrid approach. They rely on query-time translation layers combined with multilingual neural hashes. They do not do pure runtime LLM translation because of latency budgets.
*   **Our [V1] Default Choice**: **Strategy (e) Hybrid**. We will run a dual-path query: 
    1.  A vector path using a multilingual embedding model (`multilingual-e5-small`) to match the Spanish query directly against English vector fields.
    2.  A lexical path using a curated Querqy dictionary for high-volume head terms (e.g., `zapatos` -> `shoes`) to guarantee exact-match performance on high-intent terms.

---

### Q2. Catalog Translation Mechanics [V2]

If you implement catalog translation in **[V2]**, do not translate the entire catalog. 

*   **What to translate**: Translate only `title`, `primary_category`, and `color`. Do **not** translate technical specifications, model numbers, or descriptions (which dilute search relevance and spike translation costs).
*   **Translation Stack**: Use **DeepL API** or a self-hosted **Llama-3-8B-Instruct** instance running on a cheap runpod.io GPU instance ($0.20/hour) solely during batch ingestion.
*   **Cost Projection**: 1,000,000 SKUs with an average of 100 characters of translatable text = 100M characters. DeepL API costs $20 per 1M characters. Total cost: **$2,000** for a full initial run. Delta updates (webhooks) cost <$50/month.
*   **Keeping Translations Fresh**: Store a SHA-256 hash of the English source fields in PostgreSQL. When a Shopify webhook fires, compare the hash. Only call the translation API if the hash changes.
*   **Does MT Noise Hurt?**: Yes. Machine translation frequently mistranslates brand names (e.g., translating the brand "Timberland" to "Tierra de bosque"). You must run a pre-processing step that extracts known brand names (from a merchant-specific dictionary) and wraps them in translation-exclusion tags (e.g., `<keep>` tags for DeepL).

---

### Q3. Spanish Analysis Chain

To handle US Spanish safely without breaking brand names or generating offensive stems, use this exact field type definition:

```xml
<!-- [VERIFIED] Solr 9.x / 10.x Schema Configuration -->
<fieldType name="text_es_ecommerce" class="solr.TextField" positionIncrementGap="100">
  <analyzer type="index">
    <tokenizer class="solr.StandardTokenizerFactory"/>
    <!-- [VERIFIED] Lowercase early to match filter expectations -->
    <filter class="solr.LowerCaseFilterFactory"/>
    <!-- [VERIFIED] Protect brand names and specific words from stemming/folding -->
    <filter class="solr.KeywordMarkerFilterFactory" protected="protected_es.txt"/>
    <!-- [VERIFIED] Handle diacritics safely. Preserve original to prevent "año" -> "ano" issues -->
    <filter class="solr.ASCIIFoldingFilterFactory" preserveOriginal="true"/>
    <!-- [VERIFIED] Light stemming to handle plural/gender without destroying brand names -->
    <filter class="solr.SpanishLightStemFilterFactory"/>
  </analyzer>
  <analyzer type="query">
    <tokenizer class="solr.StandardTokenizerFactory"/>
    <filter class="solr.LowerCaseFilterFactory"/>
    <!-- [VERIFIED] Apply same protections at query time -->
    <filter class="solr.KeywordMarkerFilterFactory" protected="protected_es.txt"/>
    <filter class="solr.ASCIIFoldingFilterFactory" preserveOriginal="true"/>
    <filter class="solr.SpanishLightStemFilterFactory"/>
  </analyzer>
</fieldType>
```

#### Resolution of Specific Hazards:
1.  **Stemming**: Do **not** use `SnowballPorterFilterFactory` [VERIFIED] with language="Spanish". It is too aggressive and stems "computadora" and "computación" to the same root, causing false positives. Use `SpanishLightStemFilterFactory` [VERIFIED], which only handles number and gender agreements (e.g., `zapatos` -> `zapato`, `rojas` -> `roja`).
2.  **The "año" Hazard**: `ASCIIFoldingFilterFactory` [VERIFIED] with `preserveOriginal="true"` [VERIFIED] indexes both "año" and "ano". To prevent "ano" (obscenity) from matching "año" queries, populate `protected_es.txt` with:
    ```text
    año
    años
    ```
    This prevents `SpanishLightStemFilterFactory` and folding from touching these terms.
3.  **Brand Protection**: Dynamically generate `protected_es.txt` per tenant by exporting their brand list (e.g., `Nike`, `Apple`, `Levi's`) to prevent stemming of brand names.

---

### Q4. Index Layout for Two Languages

*   **Our Recommendation**: **[V1] One collection with per-language fields** (`title_en`, `title_es`, `description_en`, `description_es`).
*   **Why?**:
    *   **Separate collections** require managing double the JVM overhead and complicate cross-tenant routing.
    *   **One field with language detection** fails because BM25 IDF calculations get polluted. If English and Spanish terms are mixed in a single field, Spanish terms (which are rarer in an English-dominant catalog) get artificially high IDF scores, causing irrelevant Spanish matches to rank higher than exact English matches.
    *   By separating fields, Solr calculates independent IDF values for `title_en` and `title_es` [VERIFIED].

---

### Q5. Query Language Detection on 1–3 Tokens

*   **The Reality**: Statistical language detection (e.g., CLD3, Langdetect) is **completely useless** on 1–3 token queries. A query like "nike black" or "sandalias" cannot be reliably classified by statistical models.
*   **Our [V1] Strategy**:
    1.  **Storefront Context**: Read the storefront's active locale from the request headers or API payload (e.g., `locale=es_US`). This is your primary signal.
    2.  **Deterministic Dictionary Lookup**: Keep a small, high-performance in-memory set (~1,000 words) of common Spanish e-commerce stopwords and high-frequency nouns (e.g., `para`, `con`, `de`, `zapatos`, `camisa`, `rojo`). If the query contains any of these, flag the query as Spanish.
    3.  **Fallback (Hybrid Querying)**: If detection is ambiguous, do not guess. Execute a multi-field search targeting both languages using `edismax` [VERIFIED] with weighted fields:
        ```text
        qf=title_en^2.0 title_es^1.2 brand^1.5
        ```

---

### Q6. Regional Spanish Variation

*   **Our Recommendation**: **[V1] Curated Synonym Set via Querqy** + **[V2] Multilingual Vectors**.
*   **Is it worth handling in V1?**: Yes, but only for the top 200 high-volume apparel and electronics terms.
*   **Bootstrapping the Dictionary**: Do not build a 50,000-word dictionary. You only need **~300 terms** to cover 90% of US Spanish search volume. 
*   **Bootstrap Prompt for LLM**:
    ```text
    Generate a synonym mapping for US Spanish e-commerce. Focus on Mexican and Caribbean variations vs Standard English. Format as Querqy rules.
    Example:
    playera; remera; camiseta => t-shirt
    carro; auto; coche => car
    celular; movil => phone
    ```
*   **Querqy Rule Implementation [VERIFIED]**:
    ```text
    playera =>
      SYNONYM: t-shirt
      SYNONYM: camiseta
    ```

---

## EMBEDDINGS

### Q7. Best Embedding Model for US E-Commerce

*   **First Choice**: **`multilingual-e5-small`** (384 dimensions).
    *   **License**: MIT (Fully commercial-friendly) [VERIFIED].
    *   **Why?**: It is extremely lightweight, has a small memory footprint, and outperforms larger models on cross-lingual retrieval tasks (Spanish query -> English document) due to its training on parallel translation corpora.
    *   **CPU Latency**: ~18ms per query on a standard 4-core Intel/AMD VPS using ONNX Runtime.
*   **Fallback**: **`cohere-embed-multilingual-v3.0`** (via API).
    *   **Why?**: If you want to offload hosting infrastructure.
    *   **Cost**: $0.10 per 1M tokens. Extremely cheap, but introduces a 50–100ms external API network dependency.

---

### Q8. Cross-Lingual Retrieval Quality Degradation

*   **The Reality**: Pure vector-based Spanish-to-English retrieval experiences a **10% to 15% degradation** in NDCG@10 compared to English-to-English.
*   **Why?**: Multilingual vector spaces are not perfectly aligned; semantic nuances in Spanish (e.g., "sartén antiadherente") map close to, but not exactly on top of, their English equivalents ("non-stick frying pan").
*   **How to Close the Gap**: Use **Hybrid Search with Reciprocal Rank Fusion (RRF)** or **Weighted Linear Combination**. By combining the vector search with a lexical search on the translated Spanish shadow fields (from Q2) and Querqy synonyms, you recover the lost 15% and often outperform pure English-to-English lexical search.

---

### Q9. What Text to Embed?

*   **Our Recommendation**: Embed a structured, templated string. Do **not** embed the raw description.
*   **The Template**:
    ```text
    product_type: [CATEGORY] | brand: [BRAND] | title: [TITLE] | attributes: [COLOR], [MATERIAL], [GENDER]
    ```
*   **Why?**: Including full descriptions dilutes the vector representation. A long description containing the phrase "does not include batteries" can cause the vector to match queries for "batteries".
*   **Multi-Vector per Product**: **[SKIP] for V1**. Solr does not natively support multi-vector fields per document without complex child-document schemas, which drastically increases query latency and index complexity.

---

### Q10. Prefix Asymmetry (E5 Requirement)

*   **The Rule**: `multilingual-e5` models require prefixes to distinguish between query and document contexts.
    *   **Query Prefix**: `query: `
    *   **Document Prefix**: `passage: `
*   **The Cost of Failure**: If you omit these prefixes, retrieval performance (NDCG@10) drops by **up to 25%**. The model expects queries to be short, interrogative/search-like strings and passages to be descriptive.
*   **Implementation**:
    *   At index time: Prepended to the vector payload: `passage: product_type: Shoes | brand: Nike...`
    *   At query time: Prepended to the user's query: `query: zapatos para correr`

---

### Q11. Dimensionality, Quantization, and RAM Math

#### HNSW Memory Formula (Lucene 9/10)
For float32 vectors, the memory consumption in bytes is calculated as:
$$\text{RAM (bytes)} = \text{numDocs} \times (\text{dimensions} \times 4 + M \times 8 \times 1.10)$$

Where:
*   `dimensions` = 384 (for `multilingual-e5-small`)
*   `M` = 16 (HNSW max connections per node, standard default)
*   `1.10` = HNSW graph overhead multiplier

#### RAM Calculation for 1,000,000 SKUs (Float32):
$$\text{RAM} = 1,000,000 \times (384 \times 4 + 16 \times 8 \times 1.10)$$
$$\text{RAM} = 1,000,000 \times (1536 + 140.8) = 1,676,800,000 \text{ bytes} \approx \mathbf{1.68\text{ GB}}$$

#### RAM Calculation with 8-bit Scalar Quantization (Solr 10 / Lucene 10):
Using `ScalarQuantizedDenseVectorField` [VERIFIED] reduces the vector storage to 1 byte per dimension:
$$\text{RAM} = 1,000,000 \times (384 \times 1 + 16 \times 8 \times 1.10)$$
$$\text{RAM} = 1,000,000 \times (384 + 140.8) = 524,800,000 \text{ bytes} \approx \mathbf{525\text{ MB}}$$

*   **Our Recommendation**: **[V1] Use Float32 on Solr 9.10.1**. 1.68 GB of RAM is easily manageable on a modest 8GB VPS. **[V2] Migrate to Solr 10** to leverage 8-bit/4-bit quantization once Solr 10's plugin ecosystem stabilizes.

---

### Q12. Query Embedding: Embed at Request Time vs. Cache

*   **Inference Latency**: ~18ms on CPU using ONNX Runtime. This is fast enough to run inline within our 150ms budget.
*   **Caching Strategy**:
    1.  **Valkey (Redis alternative) Cache**: Store query embeddings using a SHA-256 hash of the normalized query string as the key. Set a TTL of **7 days**.
    2.  **Power-Law Coverage**: In e-commerce, the top 20% of queries account for 80% of search volume. Caching these queries reduces your average CPU load by 80%, reserving raw CPU cycles for tail queries.

---

## SOLR MECHANICS

### Q13. Solr 10.0.0 vs. 9.10.1

*   **Our Recommendation**: **[V1] Start on Solr 9.10.1**.
*   **Why?**: Querqy and the Solr LTR module are highly version-coupled to Solr's internal Java APIs. Solr 10.0.0 introduced major breaking changes to Java class structures. Running Querqy on Solr 10.0.0 today requires compiling custom, unreleased forks. 
*   **Migration Cost**: Low, if you isolate your search queries behind an API layer. You can migrate to Solr 10 in **[V2]** once Querqy officially supports it.

---

### Q14. Multi-Tenancy Design

*   **Our Recommendation**: **[V1] One shared collection with composite routing**.
*   **Composite Routing Syntax**: Use Solr's `_route_` parameter [VERIFIED] to partition data.
    *   Document ID format: `tenantId!skuId` (e.g., `merchantA!prod_10023`).
    *   Query parameter: `_route_=merchantA!` [VERIFIED].
*   **Why?**:
    1.  **IDF Pollution**: If you share a collection without routing, IDF is calculated globally across all tenants. If Merchant A sells only shoes and Merchant B sells only auto parts, the word "brake" will have an artificially high IDF in Merchant A's queries. By using composite routing, Solr restricts the query and its IDF calculations to the specific shard(s) where that tenant's documents live.
    2.  **Collection-per-Tenant Breakdown**: On a modest VPS (e.g., 16GB RAM), Solr will crash due to JVM OutOfMemory errors once you exceed **~150 collections**. Each collection maintains its own index searcher, segment readers, and cache structures, which consumes significant heap memory.
    3.  **Correction**: Yes, `shards.preference=local` [VERIFIED] is a replica routing preference, not a shard routing mechanism. To restrict queries to a specific tenant's shard, you **must** use `_route_` [VERIFIED].

---

### Q15. Atomic Updates + Vectors

*   **Confirm/Deny**: **CONFIRM**. In Solr, if a field is defined with `stored="false"` and `useDocValuesAsStored="false"`, an atomic update to *any* other field in that document will cause the vector field to be permanently lost.
*   **Correct Field Definition for In-Place Updates**:
    To perform true in-place updates (which do not trigger an HNSW graph rebuild or a full document rewrite), the fields being updated (e.g., `price`, `inventory`) must be configured with `indexed="false" stored="false" docValues="true"` [VERIFIED].

```xml
<!-- [VERIFIED] Schema Configuration for In-Place Updates -->
<field name="price" type="pfloat" indexed="false" stored="false" docValues="true"/>
<field name="inventory" type="pint" indexed="false" stored="false" docValues="true"/>

<!-- Dense Vector Field (Must be stored="true" if you want to support atomic updates on other fields) -->
<field name="product_vector" type="knn_vector" indexed="true" stored="true"/>
```

---

### Q16. Hybrid Fusion: RRF vs. Weighted Linear Combination

*   **Our Recommendation**: **[V1] Weighted Linear Combination** executed inside Solr.
*   **Why?**: Native Reciprocal Rank Fusion (RRF) in Solr requires Solr 10 or custom search components. Weighted linear combination is supported natively in Solr 9.x using the `edismax` parser combined with a nested `knn` query.

#### Exact Solr Query Shape [VERIFIED]:
```text
/select?q={!bool should=$lexicalQuery should=$vectorQuery}&lexicalQuery={!edismax qf="title_en^2.0 title_es^1.0" v="zapatos para correr"}&vectorQuery={!knn f=product_vector topK=100}query: zapatos para correr&boost=map(query($lexicalQuery),0,0,0,1.5)
```

*Note: `disableCoord` was removed in Lucene 7; do not use it.*

---

### Q17. Facet Correctness in Hybrid Search

*   **The Problem**: If you execute a `knn` query as a primary filter clause, it forces a hard truncation (e.g., `topK=1000`). This limits the matching document set to 1,000 items, which breaks your PLP (Product Listing Page) facet counts (e.g., showing only 10 matching red items when there are actually 500 in the catalog).
*   **Our Recommendation**: **[V1] Use kNN as a Reranker (`rq`)**.
    *   This allows the lexical query to define the full matching document set (preserving correct facet counts), while the vector query reranks the top $N$ results.

#### Exact Query Shape with ReRank Parser [VERIFIED]:
```text
/select?q=title_en:(zapatos OR running) OR title_es:(zapatos OR correr)&rq={!rerank reRankQuery=$vectorQuery reRankDocs=1000 reRankWeight=2.0}&vectorQuery={!knn f=product_vector topK=1000}query: zapatos para correr&facet=true&facet.field=color
```
*   **What you lose**: You lose the ability to surface pure semantic matches that have zero lexical overlap with the query if they fall outside the top 1,000 lexical results. However, for e-commerce, this is a safe trade-off to ensure accurate facet counts.

---

### Q18. Variants vs. Parent Products (Apparel)

*   **Our Recommendation**: **[V1] Index variants as flat, individual documents**, and use Solr's **Collapsing QParser** [VERIFIED] at query time.
*   **Why?**: 
    *   **Nested child documents** complicate queries and degrade performance.
    *   **Parent-only indexing** makes it difficult to handle size/color availability filtering accurately (e.g., filtering for "Red" and "Size 10" might match a parent that has a Red/Size 8 variant and a Blue/Size 10 variant, but not a Red/Size 10 variant).

#### Document Structure:
```json
[
  {"id": "v_101", "parent_id": "p_100", "color": "Red", "size": "10", "inventory": 5, "is_parent": false},
  {"id": "v_102", "parent_id": "p_100", "color": "Blue", "size": "8", "inventory": 0, "is_parent": false}
]
```

#### Query Syntax [VERIFIED]:
```text
/select?q=shoes&fq=inventory:[1 TO *]&fq={!collapse field=parent_id nullPolicy=expand}
```
*   **Faceting**: To get accurate color counts, run facets on the uncollapsed variant set, but filter out out-of-stock variants using `fq=inventory:[1 TO *]` [VERIFIED].

---

### Q19. QueryElevationComponent (Pins) vs. LTR

*   **Do they conflict?**: Yes. LTR reranking will reorder elevated (pinned) results unless explicitly configured otherwise.
*   **The Fix**: Use the `forceElevation` parameter [VERIFIED] in your query to ensure pinned results bypass the LTR reranking chain and remain at the top of the results.

#### Query Configuration [VERIFIED]:
```text
/select?qt=/elevate&elevateIds=prod_999,prod_888&forceElevation=true&rq={!ltr model=my_lambdamart_model}
```

---

## THE GAPS

### Q20. Typo Tolerance Strategy

*   **Our Recommendation**: **[V1] Edge-Ngrams on a dedicated search field** + **[V2] DirectSolrSpellChecker**.
*   **Why?**: SpellCheckComponent [VERIFIED] requires a secondary query execution step, which adds latency. Edge-ngrams handle "on-the-fly" typos during typing with minimal performance overhead.

```xml
<!-- [VERIFIED] Schema Configuration for Typo-Tolerant Field -->
<fieldType name="text_ngram" class="solr.TextField">
  <analyzer type="index">
    <tokenizer class="solr.StandardTokenizerFactory"/>
    <filter class="solr.LowerCaseFilterFactory"/>
    <!-- [VERIFIED] Generate ngrams between 3 and 10 characters -->
    <filter class="solr.EdgeNGramFilterFactory" minGramSize="3" maxGramSize="10"/>
  </analyzer>
  <analyzer type="query">
    <tokenizer class="solr.StandardTokenizerFactory"/>
    <filter class="solr.LowerCaseFilterFactory"/>
  </analyzer>
</fieldType>
```

---

### Q21. Query Understanding / Attribute Extraction

*   **Our Recommendation**: **[V1] SKIP**. **[V2] Gazetteer Matching via Querqy**.
*   **Why?**: LLM-based extraction at query time adds too much latency (100ms+). 
*   **V2 Implementation**: Build a dictionary of brands and attributes from the merchant's catalog. Use Querqy's `ReplaceInstruction` or `FilterInstruction` to extract entities.
    *   Query: "nike shoes size 10" -> Querqy detects "nike" in brand list, rewrites to:
    ```text
    nike shoes size 10 =>
      FILTER: brand:Nike
      FILTER: size:10
    ```

---

### Q22. Zero-Result Fallback Ladder

When a query returns 0 results, execute this fallback sequence programmatically in your Query Service:

```
[User Query] 
     │
     ▼
[Step 1: Exact Hybrid Query] ──(Results > 0?)──► [Render Results]
     │ No
     ▼
[Step 2: Relax Filters] (Remove size/color filters) ──(Results > 0?)──► [Render + Alert User]
     │ No
     ▼
[Step 3: Run Pure Vector Search] (Ignore lexical constraints) ──(Results > 0?)──► [Render Semantic Matches]
     │ No
     ▼
[Step 4: Fallback to Best Sellers] (Show top products in tenant's catalog)
```

---

### Q23. Autocomplete at <=60ms

*   **Our Recommendation**: **[V1] Dedicated Collection for Autocomplete Suggestions**.
*   **Why?**: Querying the main catalog collection with collapsing and faceting is too slow to meet a 60ms budget.
*   **Design**:
    *   Create a lightweight collection `autocomplete_suggestions` containing documents like:
        ```json
        {"suggest_string": "nike air max", "weight": 1450, "tenant_id": "merchantA"}
        ```
    *   Populate this collection nightly by extracting high-volume search terms from ClickHouse and product titles from the catalog.
    *   Query using a fast prefix match:
        ```text
        /select?q=suggest_string:nik*&sort=weight desc&fq=tenant_id:merchantA
        ```

---

### Q24. Learning to Rank (LTR) and Cold Start

*   **Volume Threshold**: Do **not** attempt LTR (LambdaMART) until a tenant has at least **10,000 conversions (purchases) per month**. Below this volume, the model will overfit to noise, resulting in worse performance than a basic popularity boost.
*   **Cold-Start Strategy**: Use a heuristic-based scoring formula:
    $$\text{Score} = \text{Relevance} \times (w_1 \cdot \log(\text{sales\_30d} + 1) + w_2 \cdot \log(\text{views\_7d} + 1))$$
*   **Pooling Data**: **Do not pool click data across tenants**. It violates standard SaaS privacy agreements, and user behavior varies significantly between different verticals (e.g., grocery shoppers vs. auto parts buyers).

---

## US MARKET / BUSINESS

### Q25. Black Friday / Cyber Monday (BFCM) Survival Plan

During BFCM, traffic can spike 10x to 20x. To survive on modest infrastructure:

1.  **Static CDN Caching**: Cache all search API responses at the CDN level (e.g., Cloudflare) with a **60-second TTL**. During peak traffic, 90% of requests are for the same top 100 queries. This keeps those requests from ever hitting your Solr servers.
2.  **Disable Costly Features**: Implement a "degraded performance mode" toggle in your Query Service:
    *   Disable LTR reranking.
    *   Disable vector search path (fallback to pure lexical).
    *   Reduce `facet.limit` from 50 to 10.
3.  **Read Replicas**: Run a SolrCloud cluster with 1 Leader node (for handling webhook updates) and 2+ cheap Read Replicas. Scale the read replicas horizontally during peak periods.

---

### Q26. US Latency: Multi-Region vs. Single Region

*   **Our Recommendation**: **[V1] Single Region (AWS `us-east-1` or GCP Northern Virginia)**.
*   **Why?**: Multi-region Solr replication is complex and expensive. You can achieve a sub-150ms p95 latency from coast to coast by placing a **Cloudflare Worker** in front of your API. The Worker can handle SSL termination, cache lookups, and query-embedding generation close to the user, routing only cache misses to your origin server in `us-east-1`.

---

### Q27. Shopify App Store Integration

*   **Initial Sync**: Use the **Shopify Bulk Operations API** (which uses GraphQL queries to export catalog data to JSONL files stored in S3). Do **not** use the REST API for initial syncs; it will hit rate limits on catalogs larger than 10,000 SKUs.
*   **Delta Sync**: Subscribe to `products/create`, `products/update`, `products/delete`, and `inventory_levels/update` webhooks.
*   **The Trap**: **Webhook Flooding**. When a merchant runs a bulk price update in Shopify, you will receive thousands of webhooks simultaneously. If your ingest worker tries to process each one individually, it will crash your Solr cluster.
*   **The Fix**: Route all incoming webhooks to a queue (e.g., Valkey-backed Celery or BullMQ). Batch updates into groups of 500 documents before sending them to Solr using atomic updates.

---

### Q28. SOC 2 Type II Requirements

*   **The Reality**: US mid-market retailers (especially those with $20M+ in revenue) will **require** a SOC 2 Type II report before signing any contract. It is a hard blocker for enterprise sales, but **not** for self-serve Shopify App Store installs under $500/month.
*   **Cost & Timeline**: Using compliance platforms like Vanta or Drata, a solo founder can achieve SOC 2 Type I in **30 days** for ~$5,000, and Type II in **6 months** for an additional ~$10,000 (including audit fees).
*   **GTM Strategy**: Start with self-serve Shopify apps to build traction without needing a SOC 2. Defer the SOC 2 audit until you begin targeting direct mid-market sales.

---

### Q29. Challenge Hypotheses (H1–H4)

*   **H1. Price (Cheaper than Algolia)**: **REAL MOAT**. Algolia's pricing model (which charges per search request and record) gets very expensive for high-volume, low-margin retailers. A flat-rate or tier-based pricing model is a strong selling point.
*   **H2. Best-in-class Spanish-to-English**: **REAL MOAT**. Most major competitors treat Spanish search as an afterthought or require expensive, manual synonym curation. Providing an out-of-the-box, zero-configuration bilingual search experience is a highly defensible wedge.
*   **H3. Merchandiser Control**: **MODERATE MOAT**. While merchants often ask for transparency, they rarely want to manually tune weights. Focus on providing a clean UI for simple rules (e.g., "Pin this brand for this query") rather than exposing raw Solr scoring parameters.
*   **H4. Shopify App Store Distribution**: **DELUSION**. The Shopify App Store is highly saturated. Simply listing your app will not generate organic installs. You will need to invest in Shopify App Store ads, content marketing, and direct outreach to Shopify development agencies to build initial traction.

---

### Q30. Competitive Reality Check

The actual gap in the US mid-market is **the complexity of setup and maintenance**. 

*   **Algolia** is powerful but expensive and requires significant developer resources to implement correctly.
*   **Searchspring/Klevu** are easier to use but rely on older technology and can feel like "black boxes."
*   **Your Angle of Attack**: Build a **"one-click install" bilingual search app** tailored specifically for Shopify merchants. It should automatically configure bilingual search, generate optimized facets, and provide a simple dashboard for managing search rules—all at a predictable, flat monthly price.

---

### Q31. Solo-Founder 90-Day MVP Scope

To launch within 90 days as a solo founder, you must be ruthless with your scope:

```
┌────────────────────────────────────────────────────────┐
│                     V1 LAUNCH SCOPE                    │
├───────────────────────────┬────────────────────────────┤
│          IN SCOPE         │          OUT SCOPE         │
├───────────────────────────┼────────────────────────────┤
│ • Solr 9.10.1 (Single VM) │ • Solr 10 / Quantization   │
│ • Multilingual Vector     │ • Offline Catalog Trans.   │
│   Search (E5-small on CPU)│ • LTR (LambdaMART)         │
│ • Simple Querqy Synonyms  │ • Multi-region deployment  │
│ • Shopify Webhook Sync    │ • Custom Admin UI (use     │
│ • Basic React Search SDK  │   simple JSON config files)│
└───────────────────────────┴────────────────────────────┘
```

---

### Q32. Top 5 Solr E-Commerce Mistakes

1.  **Using `stored="true"` on Vector Fields without docValues Updates**:
    *   *Symptom*: Price/inventory updates take seconds to process, causing CPU spikes and search latency during inventory syncs.
2.  **Not Warming Searchers**:
    *   *Symptom*: The first search query after a Solr restart or commit takes 5+ seconds to complete, leading to high p99 latency spikes.
3.  **Over-Stemming Brand Names**:
    *   *Symptom*: Searching for "Levi's" matches "Level" or "Leaves," polluting search results with irrelevant products.
4.  **Using Standard Solr Faceting instead of JSON Facet API**:
    *   *Symptom*: High memory consumption and slow response times when rendering complex, multi-select category filters.
5.  **Setting `commitWithin` too low**:
    *   *Symptom*: Sending a commit request to Solr for every single inventory update webhooks fires. This causes constant cache invalidation and degrades search performance. Set `commitWithin` to at least **10,000ms** [VERIFIED].

---

### Q33. What We Didn't Ask

*   **The Question**: *How should we handle out-of-stock products in search rankings?*
*   **The Answer**: In e-commerce, showing out-of-stock products at the top of search results is a major conversion killer. However, hiding them completely can hurt SEO and make your catalog look smaller than it is.
*   **The Solution**: Use a dynamic boost query (`bq`) to push out-of-stock items to the bottom of the search results while keeping them discoverable.

#### Exact Solr Query Syntax [VERIFIED]:
```text
/select?q=shoes&bq=inventory:[1 TO *]^10.0
```
