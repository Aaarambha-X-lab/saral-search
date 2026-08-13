# Gemini consult — Solr e-commerce search platform

- Date: 2026-08-11
- Model: gemini-3.5-flash
- finishReason: STOP
- Output chars: 28687
- Usage: {'promptTokenCount': 2609, 'candidatesTokenCount': 7199, 'totalTokenCount': 14095, 'promptTokensDetails': [{'modality': 'TEXT', 'tokenCount': 2609}], 'thoughtsTokenCount': 4287, 'serviceTier': 'standard'}

---

# Product Architecture Plan: Endeca Migration Search Engine

---

## 1. Top 10 Capabilities to Win an Endeca Migration

To win a migration from Oracle Endeca Commerce, we must satisfy the merchandisers who run the business day-to-day. If they cannot replicate their existing business logic, the migration will be blocked.

```
[Migration Blocker] ─────────────────────────────────────────────────────────────► [Nice to Have]
1. Tie-Breaker   2. Precedence   3. Experience   4. Rich Rule   5. B2B Entitle-  6. Real-time   7. Query-side  8. Multi-site  9. Visual      10. Analytics
   Ranking          Faceting        Manager         Engine         ments            Inventory      Synonyms       Scoping        Simulator      & Events
```

### 1. Deterministic Tie-Breaker Ranking (Migration Blocker)
Endeca’s core ranking philosophy is a deterministic, ordered stack of tie-breakers (e.g., `NTerms -> MaxField -> Glom -> Exact -> Static`). Merchandisers hate black-box vector scores because they cannot explain to their category managers why Product A ranked above Product B. We must support an explicit, multi-stage sorting pipeline where each stage only resolves ties from the previous stage.

### 2. Precedence Rules & Guided Navigation (Migration Blocker)
Endeca does not just return flat facets; it returns dynamic, hierarchical navigation. We must support *precedence rules* (e.g., do not show the "Shoe Size" facet unless the category "Shoes" is selected) and dynamic refinement ranking (sorting facets by count, alphanumeric order, or explicit merchandising overrides).

### 3. Experience Manager / Cartridge Layout (Migration Blocker)
Endeca merchandisers do not manage search results; they manage *pages*. They expect the search engine to return a structured layout containing "cartridges" (banners, editorial content, product grids, carousels) mapped to "zones." The search API must return a fully composed layout, not just a list of products.

### 4. Rich Rule Engine: Boost, Bury, Pin, Redirect, and Supplemental Results (Migration Blocker)
Merchandisers require surgical control over search results. We must support:
*   **Pinning (Spotlighting):** Forcing specific SKUs to exact positions.
*   **Burying:** Pushing matching SKUs to the bottom (e.g., clearance or out-of-season items).
*   **Redirects:** Sending queries like "shipping policy" directly to a content page.
*   **Supplemental Results:** Returning a secondary set of records (e.g., articles or blog posts) alongside the product grid.

### 5. B2B Entitlements & Contract Pricing (Migration Blocker)
Endeca is heavily used in B2B. We must support complex entitlement filtering (which customer accounts can see which products) and contract pricing (dynamic price sorting and filtering based on the logged-in user's contract) at scale without degrading search performance.

### 6. Real-Time Inventory & Availability Filtering (Migration Blocker)
A search engine that displays out-of-stock items on page one is a failure. We must support real-time availability updates and the ability to bury or filter out-of-stock variants instantly without waiting for a full catalog reindex.

### 7. Query-Side Synonyms & Thesaurus (Migration Blocker)
Synonyms must be applied at query time, not index time. Merchandisers expect synonym edits to take effect instantly. We must support one-way (a $\rightarrow$ b), multi-way (a $\leftrightarrow$ b), and multi-word phrase synonyms (e.g., "leather jacket" $\rightarrow$ "moto coat").

### 8. Multi-Site, Multi-Locale, and Multi-Catalog Scoping (Migration Blocker)
Large retailers run dozens of localized sites from a single Endeca cluster. We must support strict scoping of queries and index updates by tenant, site, locale, catalog, and channel.

### 9. Visual Search Simulator & Rule Debugger (Nice to Have)
To gain merchandiser trust, we must provide a visual interface where they can type a query and see a step-by-step trace of why a product ranked where it did, which rules fired, and which tie-breakers were applied.

### 10. Event Capture & Analytics (Nice to Have)
While not required for day-one migration, we must lay the groundwork for capturing search events (queries, clicks, cart additions, purchases) to support future automated relevance tuning and business reporting.

---

## 2. Build Order (6–12 Months)

We will execute in four phases, focusing on the core search engine first, followed by merchandiser tooling, enterprise capabilities, and finally, optimization.

```
Phase 1: Core Engine & Query Fixes (M1-M2)
└── Phase 2: Merchandiser Tooling & Preview (M3-M5)
    └── Phase 3: Enterprise Scale & Security (M6-M8)
        └── Phase 4: Analytics & Feedback Loop (M9-M12)
```

### Phase 1: Core Engine & Query Fixes (Months 1–2)
*   **Goal:** Resolve critical search quality issues and implement Endeca-style ranking.
*   **Deliverables:**
    1.  Replace the single-pass `mm=100%` lexical search with a native two-pass fallback query parser in Solr.
    2.  Implement Endeca-style tie-breaker ranking using Solr's `Payload` and `Sort` chaining.
    3.  Move Reciprocal Rank Fusion (RRF) out of the application layer and into Solr (using custom query parsers or nested queries) to fix facet counting.
    4.  Add scheduling fields (`start_time`, `end_time`, `is_active`) to the merchandising rules schema.

### Phase 2: Merchandiser Tooling & Preview (Months 3–5)
*   **Goal:** Provide the interface that merchandisers need to manage the business.
*   **Deliverables:**
    1.  Build a lightweight React-based Admin UI for managing synonyms, merchandising rules, and Experience Manager cartridges.
    2.  Implement a "Draft vs. Published" state in the Postgres page and rule stores.
    3.  Build the "Search Simulator" API and UI, exposing the query pipeline's `diag` payload in a human-readable format.

### Phase 3: Enterprise Scale & Security (Months 6–8)
*   **Goal:** Secure the platform and scale it to handle B2B and multi-site requirements.
*   **Deliverables:**
    1.  Replace the placeholder `X-Tenant-Id` header with secure, token-based authentication (OIDC/OAuth2) and role-based access control (RBAC).
    2.  Implement high-performance B2B entitlement filtering using Solr bitsets (`fq={!terms}`).
    3.  Implement variant collapsing (`{!collapse field=rollup_key}`) to handle large SKU counts efficiently.

### Phase 4: Analytics & Feedback Loop (Months 9–12)
*   **Goal:** Capture business signals and prepare for automated optimization.
*   **Deliverables:**
    1.  Build a lightweight, high-throughput event collection API (air-gapped, writing to Postgres or local disk).
    2.  Implement basic search analytics dashboards (top queries, zero-result queries, conversion rate per query).
    3.  Implement click-based boosting (using captured signals to feed Solr's parameter boosting).

### What We Will NOT Build
*   **Personalization Engine:** Real-time personalization is a distraction for a small team and is rarely used effectively by merchandisers on day one.
*   **Vector Clustering/Vector Database:** Solr 10's native HNSW implementation is sufficient for our scale. We do not need a separate vector database (e.g., Milvus or Qdrant), which would violate our "small engineering team" constraint.
*   **Automated ML Synonym Generation:** This requires massive clickstream data that our target customers migrating from Endeca do not have in a clean format. Stick to curated, query-side synonyms.

---

## 3. Structural Flaws in the Current Code State

The current codebase has several architectural flaws that will cause performance degradation, security breaches, or functional failures under production loads.

```
[Client] ──(Spoofable Header!)──► [FastAPI]
                                     │
                 ┌───────────────────┴───────────────────┐
                 ▼                                       ▼
         [Lexical Query]                          [Vector Query]
                 │                                       │
                 └───────────────► [RRF in Python] ◄─────┘
                                         │
                        (Destroys Solr Facet Counts!)
```

### 1. Reciprocal Rank Fusion (RRF) in the Application Layer
*   **The Mechanism:** The application layer executes two separate queries to Solr (one lexical, one vector), fetches the top $N$ results for each, and fuses them using RRF in Python.
*   **Why it is broken:** 
    1.  **Broken Faceting:** Solr computes facet counts based on the documents matching the queries it executes. Because the final fusion and filtering happen in Python *after* Solr returns, the facet counts returned by Solr will not match the final deduplicated, fused product list presented to the user.
    2.  **Pagination Failure:** To support deep pagination (e.g., page 5, items 120–144), Python must fetch the top 144 items from *both* lexical and vector branches, merge them, and discard the first 120. This degrades performance as page depth increases.
*   **The Fix:** Push the fusion down into Solr. Use Solr's native parameter re-ranking or combine the vector search as a boosted query clause inside a single `edismax` request.

### 2. Vulnerable Multi-Tenancy (`X-Tenant-Id`)
*   **The Mechanism:** Tenancy is determined solely by reading the `X-Tenant-Id` HTTP header.
*   **Why it is broken:** Any client or internal service can spoof this header to read or write data across tenants. In an on-prem or VPC deployment, this violates basic security compliance audits.
*   **The Fix:** Implement JWT-based authentication at the FastAPI gateway level. The `X-Tenant-Id` must be extracted from a cryptographically signed token, not an unauthenticated header.

### 3. Out-of-Order Query Pipeline Stage Sequence
*   **The Mechanism:** The current pipeline order is:
    `parse → synonyms → page → rules → retrieve → navigate → attributes → spell → present`
*   **Why it is broken:** The `page` stage (which loads Experience Manager cartridges) runs *before* `rules` and `retrieve`. However, merchandising rules can inject filters, trigger redirects, or specify that a particular cartridge (e.g., a promotional banner) should be displayed based on the query or the retrieval results (e.g., showing a "No Results" cartridge).
*   **The Fix:** Reorder the pipeline:
    `parse → synonyms → rules → retrieve → page → navigate → attributes → spell → present`

### 4. No Draft, Preview, or Scheduling State for Merchandising Rules
*   **The Mechanism:** Merchandising rules are data rows in Postgres with no scheduling fields or workflow states.
*   **Why it is broken:** Retailers plan campaigns weeks in advance. Without scheduling (`start_time`/`end_time`), merchandisers must manually activate and deactivate rules at midnight on holidays. Without a draft/preview state, they cannot test rules before they go live to production traffic.
*   **The Fix:** Add `start_time`, `end_time`, and `status` (draft, active, archived) columns to the rules table. Update the query pipeline to filter rules using these fields:
    ```sql
    SELECT * FROM rules WHERE status = 'active' AND (start_time IS NULL OR start_time <= NOW()) AND (end_time IS NULL OR end_time >= NOW())
    ```

### 5. Lack of Match Mode Fallback
*   **The Mechanism:** Lexical search uses a strict `mm=100%` or a loose `mm=1`.
*   **Why it is broken:** The data shows that `mm=100%` returns zero results for **133 out of 191** real shopper queries. Conversely, `mm=1` returns low-precision, noisy results.
*   **The Fix:** Implement a two-pass query parser in the `retrieve` stage. If the strict query (`mm=100%`) returns zero results, the pipeline must catch this and fall back to a looser match mode (e.g., `mm=75%` or a minimum of 2 terms) within the same request cycle.

---

## 4. Ranking Quality Measurement and Improvement

We must establish a rigorous, offline-first evaluation framework that transitions into an online feedback loop once production traffic is available.

```
[Offline Evaluation] (No Traffic)
  ├── 1. Golden Query Set (ESCI + Merchandiser Input)
  ├── 2. Automated nDCG@10 & Recall@24 Calculations
  └── 3. Regression Testing on Commits
        │
        ▼ (Go-Live)
[Online Evaluation] (With Traffic)
  ├── 1. Event Collector (Clicks, Carts, Purchases)
  ├── 2. MRR, CTR, and Conversion Metrics
  └── 3. Solr LTR (Learning to Rank) Fine-Tuning
```

### Phase 1: Offline Evaluation (Before Go-Live)
Since we have no live traffic, we will use an offline evaluation pipeline.

1.  **Establish a Golden Query Set:**
    *   Extract 500 representative queries from the customer's legacy Endeca logs (categorized into high-volume head queries, mid-tail, and long-tail/informational).
    *   Have the customer's merchandising team manually grade the top 10 results for each query on a scale of 3 (Exact) to 0 (Irrelevant).
2.  **Automate Metric Calculation:**
    *   Integrate an offline evaluation script into the CI/CD pipeline.
    *   On every commit, the script must run the Golden Query Set against the local Solr instance and calculate **nDCG@10**, **Recall@24**, and **Zero-Result Rate**.
    *   Any change that drops nDCG@10 by more than 0.02 must fail the build.
3.  **Optimize Lexical vs. Vector Weights:**
    *   Based on our ESCI measurements, vector-only search performs worse than lexical (0.492 vs 0.527).
    *   We will use a linear combination of lexical and vector scores inside Solr rather than RRF:
        $$\text{Score} = \alpha \cdot \text{Score}_{\text{lexical}} + (1 - \alpha) \cdot \text{Score}_{\text{vector}}$$
    *   Run a grid search over $\alpha$ (from 0.0 to 1.0 at 0.1 intervals) using the offline evaluation script to find the optimal balance for the customer's catalog.

### Phase 2: Online Evaluation (Post Go-Live)
Once live traffic exists, we will transition to closed-loop optimization.

1.  **Deploy the Event Collector:**
    *   Expose a lightweight `/v1/events` endpoint to capture:
        *   `search_click` (query, product_id, position, timestamp)
        *   `cart_add` (query, product_id, timestamp)
        *   `purchase` (query, product_id, revenue, timestamp)
2.  **Monitor Online Relevance Metrics:**
    *   **Mean Reciprocal Rank (MRR):** Measures how close to the top the first clicked item was.
    *   **Click-Through Rate (CTR) by Position:** Ensures the top 3 positions receive the majority of clicks.
    *   **Search Conversion Rate:** The percentage of search sessions that result in a purchase.
3.  **Implement Learning to Rank (LTR):**
    *   Use Solr's native LTR plugin (`solr-ltr`).
    *   Train a Mart or LambdaMART model using the captured click/purchase events as training features (e.g., matching text scores, popularity signals, price margins, and availability).

---

## 5. The Merchandiser's Tooling and Workflow

The merchandising team is the gatekeeper of this migration. We must design our tooling around their daily workflows.

```
[Merchandiser Dashboard]
  ├── Synonyms Editor ──────► [Instant Query-Side Apply]
  ├── Experience Manager ───► [Visual Drag-and-Drop Layouts]
  └── Search Simulator ─────► [Side-by-Side Rule Debugger]
                                ├── "Query: red dress"
                                ├── "Rule #42 Fired (Boost Brand: Nike)"
                                └── "Tie-Breaker Applied: Static Margin"
```

### A Day in the Life of a Merchandiser
1.  **Morning Performance Review:** Checks the analytics dashboard for search queries that returned zero results or had low conversion rates over the last 24 hours.
2.  **Campaign Setup:** Prepares for an upcoming weekend sale by creating rules to boost promotional inventory, pin a specific hero product to position 1, and schedule a promotional banner cartridge to appear in the search layout.
3.  **Synonym Tuning:** Addresses search failures by adding synonyms (e.g., mapping "wireless charger" to "Qi charging pad").
4.  **Testing & Simulation:** Uses the Search Simulator to verify that the new rules and synonyms behave correctly before publishing them to production.

### Must-Have Tooling by Go-Live
*   **The Search Simulator (The "Why" Tool):**
    *   A side-by-side interface. On the left, the merchandiser enters a query, site, and customer segment. On the right, it displays the search results with visual overlays showing:
        *   Which merchandising rules fired.
        *   The exact score breakdown for each product.
        *   Which tie-breaker stage resolved the ranking.
*   **Visual Rule Builder:**
    *   An interface to construct rules using logical conditions:
        `IF query IS "shoes" AND site IS "US" THEN PIN product_123 TO position_1 AND BOOST category "running"`
*   **Experience Manager (Cartridge Editor):**
    *   A layout editor where merchandisers can select a page template (e.g., "Search Results Page"), define zones (e.g., "Hero Banner", "Product Grid", "Sidebar"), and drag-and-drop configured cartridges into those zones.

### Can Wait (Post Go-Live)
*   **Automated A/B Testing UI:** Merchandisers can run manual split-tests by routing a percentage of traffic to different page configurations via the gateway, but a full visual A/B test creator is not required for day one.
*   **Natural Language Rule Generator:** AI-assisted rule writing is a marketing gimmick; merchandisers prefer explicit, predictable control.

---

## 6. Specific Commerce Behaviors

An enterprise commerce search engine must handle complex business logic natively, not as an afterthought.

```
Variant Collapsing:
[SKU: Red-S] ──┐
[SKU: Red-M] ──┼──► [Rollup Key: Dress-123] ──► Displays Best Matching Variant
[SKU: Blu-L] ──┘

B2B Entitlements:
[Query] + [User Tokens: "Contract_A", "Region_West"] ──► [Solr Bitset Filter] ──► Filtered Results
```

### 1. Variants (Parent/Child Relationships)
*   **The Challenge:** A product (e.g., "Running Shoe") may have 50 variants (combinations of size, color, and width). Indexing them as flat, separate documents floods the search results with identical-looking items.
*   **The Solution:** Index variants as individual documents containing both variant-specific attributes (SKU, color, size, price, availability) and parent-level attributes (title, description, rollup_key).
*   At query time, use Solr's collapsing query parser:
    ```ldif
    fq={!collapse field=rollup_key min=price}
    ```
    This ensures only one representative variant is returned per product, while preserving the ability to search across variant-specific attributes (e.g., searching for "red running shoe size 10").

### 2. Availability & Out-of-Stock (OOS)
*   **The Challenge:** Hard-filtering OOS items hurts SEO and prevents shoppers from finding items they are willing to backorder. However, showing OOS items at the top of search results degrades conversion rates.
*   **The Solution:** Implement a "Bury" function rather than a hard filter. Use a Solr function query to multiply the relevance score by an availability factor:
    ```ldif
    bf=if(in_stock,1.0,0.1)^10.0
    ```
    This pushes out-of-stock items to the bottom of the search results while keeping them discoverable.

### 3. Price and Promotions
*   **The Challenge:** Prices vary by customer group, region, and active promotions. Sorting by price must be fast and accurate for the current user.
*   **The Solution:** Use Solr's dynamic fields to index prices per price group (e.g., `price_retail_f`, `price_b2b_group_12_f`). At query time, the application layer maps the user's session to the correct price field and applies the sort:
    ```ldif
    sort=price_b2b_group_12_f asc
    ```

### 4. B2B Entitlements
*   **The Challenge:** B2B customers may only view products assigned to their specific contract catalogs.
*   **The Solution:** Index an array of entitlement tokens on each product document (e.g., `entitlements: ["contract_A", "contract_B", "public"]`). At query time, resolve the logged-in user's entitlement tokens from their session and inject them as a cached filter query:
    ```ldif
    fq={!terms f=entitlements}contract_A,public
    ```
    Solr computes this as a bitset intersection, which is fast and does not impact relevance scoring.

### 5. Category Browse
*   **The Challenge:** Merchandisers want to manage category landing pages using the same rules and layouts they use for search.
*   **The Solution:** Treat category browse as a search query with an empty search term (`*:*`) and a hard category filter:
    ```ldif
    q=*:*&fq=category_path:"/apparel/shoes"
    ```
    This allows the entire query pipeline—including synonyms, merchandising rules, and Experience Manager cartridges—to run identically for both search and browse pages.

### 6. Bundles
*   **The Challenge:** A bundle (e.g., "Camera Kit") consists of multiple individual products that must be searchable both as a single entity and via its components.
*   **The Solution:** Index the bundle as a primary document. Include the titles, descriptions, and SKUs of all component products in a multi-valued text field (`component_search_text`). This ensures that a search for a specific lens SKU returns the bundle that contains it.

---

## 7. Scale Failure Modes and Mitigations

Scaling to 5 million SKUs, multi-locale, and high concurrent traffic under our constraints requires defensive engineering.

```
Failure Mode 1: Vector RAM Exhaustion
[5M Float32 Vectors] ──► [7.68 GB RAM per Replica] ──► Out of Memory (OOM)
  Mitigation: Quantize to Int8 in Python ─────────────► [1.92 GB RAM per Replica]

Failure Mode 2: High-Cardinality Facet Latency
[5M Docs] ──► [Traditional Faceting] ────────────────► High Latency (GC Pauses)
  Mitigation: Solr JSON Facet API + DocValues ────────► Sub-10ms Facet Counts
```

### Failure Mode 1: Vector RAM Exhaustion (Solr 10.0.0)
*   **The Cause:** Solr 10.0.0 does not support automatic scalar quantization. Storing 5 million 384-dimensional vectors as `float32` requires:
    $$5,000,000 \times 384 \times 4 \text{ bytes} = 7.68 \text{ GB of RAM}$$
    This must reside entirely in memory per Solr replica for fast HNSW search, which violates our "small engineering team / low operational footprint" constraint.
*   **The Mitigation:** Perform 1-byte scalar quantization (`int8`) in the Python `enrich` module before indexing. Lucene 10 supports `byte` vector fields. This reduces the memory footprint by 75% to **1.92 GB**, allowing the search engine to run on cheaper, smaller VM instances.

### Failure Mode 2: High-Cardinality Facet Computation Latency
*   **The Cause:** Computing facet counts across millions of documents for high-cardinality attributes (e.g., "Brand" or "Color") causes garbage collection pauses and high CPU utilization in Solr.
*   **The Mitigation:** 
    1.  Enable `DocValues` on all faceted fields to prevent un-inverting the index in JVM memory.
    2.  Use Solr's JSON Facet API with `method: dv` (DocValues) and set a low refinement limit (e.g., `limit: 100`) to prevent computing counts for long-tail facets that will not be displayed.

### Failure Mode 3: RRF Performance Bottleneck
*   **The Cause:** Fetching thousands of documents from Solr to Python to perform Reciprocal Rank Fusion (RRF) and then re-fetching details for the top 24 results degrades search latency.
*   **The Mitigation:** Eliminate application-layer RRF. Instead, use Solr's native query boosting. Pass the vector search as a nested query clause inside the main lexical query, applying a scaling factor:
    ```ldif
    q={!edismax}title:shoes OR {!knn f=text_vector topK=100}v_values^0.5
    ```

---

## 8. What to Kill

To deliver this product with a small team, we must eliminate over-engineered, premature, or distracting components.

```
[KILL] ──► Vector Search as Primary Driver (Data shows poor standalone performance)
[KILL] ──► Application-Layer RRF (Performance bottleneck, breaks faceting)
[KILL] ──► No-Mock Integration Testing for Everything (Slows down CI/CD)
[KILL] ──► Real-Time Streaming Indexing (Batch blue/green is sufficient)
```

### 1. Vector Search as the Primary Search Driver
*   **Why:** The measured data shows that vector-only search performs worse than lexical search (nDCG@10 of 0.492 vs 0.527). RRF provides only a marginal improvement (+0.01) over lexical alone.
*   **Action:** Demote vector search to a secondary signal. Use it for zero-result fallbacks or as a low-weight boost clause in the lexical query. Stop spending engineering time optimizing vector recall.

### 2. Application-Layer Reciprocal Rank Fusion (RRF)
*   **Why:** As detailed in Section 3, this approach breaks faceting and pagination, and degrades performance.
*   **Action:** Remove the RRF merging code from the Python application layer entirely.

### 3. The "No-Mock" Integration Testing Strategy for Every Test
*   **Why:** Running 376 tests against live Postgres and Solr instances slows down the local development loop and CI/CD pipelines. As the test suite grows to thousands of tests, this will become a bottleneck.
*   **Action:** Keep integration tests for the `index` and `fragments` modules, but introduce unit tests with mocks for the query pipeline stages (`parse`, `synonyms`, `rules`, `present`).

### 4. Real-Time Streaming Indexing
*   **Why:** Building a real-time streaming ingestion pipeline (e.g., using Kafka or Debezium) requires a dedicated platform team to operate.
*   **Action:** Stick to the existing blue/green batch indexing pipeline for catalog updates. For real-time price and inventory updates, implement a lightweight, direct-to-Solr partial document update API.

---

## 9. The Single Biggest Risk and 30-Day De-Risking Plan

### The Risk
The single biggest risk is **merchandiser rejection due to unpredictable ranking behavior**. If the customer's merchandising team cannot replicate their legacy Endeca ranking rules, they will veto the migration, regardless of how modern our Python stack is.

```
[30-Day De-Risking Plan]
  ├── Days 1-10:   Replicate Endeca's Tie-Breaker Stack in Solr
  ├── Days 11-20:  Build the "Search Simulator" CLI/API
  └── Days 21-30:  Run Customer's Top 100 Queries & Prove Parity
```

### 30-Day De-Risking Plan
We will spend the next 30 days proving we can replicate Endeca's deterministic ranking behavior on our Solr-based stack.

#### Days 1–10: Replicate Endeca's Tie-Breaker Stack in Solr
*   Configure a Solr search handler that implements a multi-stage sorting chain.
*   Use Solr's `Payload` and `Sort` parameters to chain ranking factors (e.g., sorting by number of matching terms first, then by field weight, then by static business margin).

#### Days 11–20: Build the "Search Simulator" CLI/API
*   Expose a debug API endpoint `/v1/search/debug` that returns the exact sequence of ranking decisions made for a query.
*   Create a command-line tool or a basic UI page that visualizes this trace.

#### Days 21–30: Run the Customer's Top 100 Queries
*   Ingest a sample of the customer's catalog (e.g., 100k SKUs) and their top 100 historical queries.
*   Run these queries through both their live Endeca instance and our prototype.
*   Tune our Solr configuration until we achieve functional ranking parity for these queries. Show this side-by-side comparison to the customer's lead merchandiser to secure their buy-in.

---

## 10. What Nobody Asked About (But Matters Most)

### 1. The "Zero-Results" Redirect Trap
In enterprise retail, search queries often do not target products. Shoppers type queries like "return policy," "order status," or "store locator." 

If the search engine treats these as product queries, it returns zero results, leading to a poor user experience. Endeca handles this via explicit keyword-to-URL redirects. 

We must ensure our `rules` engine can intercept queries *before* they hit the search index and return an immediate, clean redirect payload:

```json
{
  "redirect": "/customer-service/returns",
  "layout": null,
  "results": []
}
```

### 2. Cold-Start Ingestion Bottlenecks
While our batch indexing pipeline is safe and reliable, a blue/green swap of 5 million SKUs can take hours if the data enrichment step (generating vector embeddings) is slow. 

At our measured rate of 1,000 documents/second on CPU, generating embeddings for 5 million SKUs takes **1.4 hours** of pure CPU time. If a catalog update fails midway, the recovery time is too long.

We must implement **embedding caching**. Since product descriptions and titles rarely change daily for all 5 million items, we must store generated embeddings in Postgres alongside the product fragments. 

During a reindex, we should only generate embeddings for new or modified products, reducing the daily reindexing time from hours to minutes.
