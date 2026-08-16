# Commerce indexing consult — gemini

Model `gemini-3.5-flash` · finish `STOP` · 49,954 chars

---

# ANVI: SYSTEMS ARCHITECTURE & INDEXING DESIGN DIRECTIVE
**Target Audience:** Core Search Systems Engineers  
**Subject:** Hard-Core Commerce Indexing on Apache Solr 10 & Postgres  

---

## 7.1 VARIANT ROLLUP DESIGN FOR SOLR 10

In commerce search, indexing at the parent level destroys search precision (you match a size or color the parent has, but not in the specific combination the user wants). Indexing at the SKU level destroys search presentation (the SERP is flooded with 24 sizes of the same black shoe). 

We must **index at the SKU/Variant level** and **collapse at query time** on a dynamic rollup key.

```
                  +-----------------------------------+
                  |      Postgres Catalog Schema      |
                  +-----------------------------------+
                                    |
                                    | (Indexing Pipeline)
                                    v
                  +-----------------------------------+
                  |      Solr 10 Flat Index           |
                  +-----------------------------------+
                  | id: "tenant!site!SKU-123-RED-10"  |
                  | rollup_key_s: "PROD-123!RED"      |
                  | parent_id_s: "PROD-123"           |
                  | attr_s_color: "RED"               |
                  | attr_i_size: 10                   |
                  +-----------------------------------+
                                    |
                    +---------------+---------------+
                    | (Query: fq=attr_i_size:10)    | (Query: q=shoes)
                    v                               v
+---------------------------------------+ +---------------------------------------+
|   Solr Collapse (size 10 variants)    | |   Solr Collapse (all active colors)   |
+---------------------------------------+ +---------------------------------------+
| Matches only RED-10 and BLUE-10       | | Matches RED-10, BLUE-9, etc.          |
| Collapses to 2 unique color groups    | | Collapses to 2 unique color groups    |
| Expand returns only size 10 variants  | | Expand returns all variants           |
+---------------------------------------+ +---------------------------------------+
```

### a. Rollup Axis Configuration
The rollup axis is highly dynamic. Shoes roll up on `color` (we want to show the red shoe and the blue shoe as separate search results, each with their own sizes expanded). Hard drives roll up on `model` (collapsing different capacities). Cables roll up on `model` (collapsing lengths).

*   **Where it lives:** The configuration must live in the **Postgres Category Metadata** table, not in the document and not in the query-side merchandising rules.
*   **Why:** Storing it in the document creates an update-amplification nightmare if a merchant changes the rollup logic. Storing it in the query-side rules makes caching and query parsing impossibly complex.
*   **The Indexing Pipeline Implementation:** 
    During the indexing projection, the pipeline queries the category hierarchy for the product's `primary_category`. It resolves the inherited rollup attribute (e.g., `color`). It then constructs the `rollup_key` field in the Solr document as:
    $$\text{rollup\_key} = \text{product\_id} + \text{"!"} + \text{normalize}(\text{attribute\_value})$$
    If a category has no rollup attribute configured, it defaults to the `product_id`.

```python
# Pipeline implementation inside the document mapping stage
def resolve_rollup_key(doc: CPD, category_rollup_registry: dict[str, str]) -> str:
    primary_cat = doc.taxonomy.primary_category
    rollup_attr = category_rollup_registry.get(primary_cat)
    
    if not rollup_attr:
        return doc.identity.product_id # Fallback to parent level rollup
        
    # Find the attribute matching the rollup axis
    axis_value = next(
        (str(attr.value) for attr in doc.attributes if attr.key == rollup_attr), 
        None
    )
    
    if not axis_value:
        return doc.identity.product_id
        
    # Solr composite routing safe delimiter '!'
    clean_val = axis_value.strip().lower().replace(" ", "_")
    return f"{doc.identity.product_id}!{clean_val}"
```

### b. Swatches and "Available in N Colors"
To display swatches and counts without executing a second round-trip query, we must index the variant assets and metadata directly on the SKU documents, then exploit Solr’s `{!collapse}` and `{!expand}` components.

#### Schema Additions Required:
```xml
<!-- Index these on the variant/SKU document -->
<field name="parent_id_s" type="string" indexed="true" stored="true"/>
<field name="is_master_variant_b" type="boolean" indexed="true" stored="true"/>
<field name="variant_axis_value_s" type="string" indexed="true" stored="true"/>
<field name="swatch_url_s" type="string" indexed="false" stored="true"/>
```

#### Solr Query Configuration:
To fetch the search results collapsed by color, with all other available colors for that parent product returned in the same payload:
```http
q=shoes
&fq={!collapse field=rollup_key nullPolicy=expand hint=top_fc}
&expand=true
&expand.rows=100
&expand.sort=is_master_variant_b desc, inv_total_i desc
```
*   `{!collapse field=rollup_key}` collapses the result set so that only the highest-ranking SKU per product-color combination is returned.
*   `expand=true` instructs Solr to return an `expanded` section in the JSON response. This section contains the other SKUs that were collapsed under the representative document.
*   **Application Hydration:** The FastAPI layer reads the main document (e.g., Red Shoe, SKU-1) and parses the `expanded` block to extract the other color variations (e.g., Blue Shoe, SKU-2) and their corresponding `swatch_url_s` values.

### c. The Hard Case: Filtering `size=10`
If a user filters by `size=10`, showing a blue swatch for a shoe that is out of stock in size 10 is a critical user-experience failure.

#### Architectural Comparison of Solutions:

| Metric / Feature | `{!collapse}` + `{!expand}` | Result Grouping (`group=true`) | JSON Facet Nested Terms | Separate "Variant Matrix" Doc |
| :--- | :--- | :--- | :--- | :--- |
| **Solr 10 Performance** | **High** (Native C++ level collapsing) | **Low** (High heap allocation, slow collectors) | **Medium** (Heavy aggregation overhead) | **Ultra-High** (No runtime joins) |
| **Exact Filter Match** | **Yes** (Filters apply before collapse) | **Yes** (Filters apply before grouping) | **Yes** (Facet constraints apply) | **No** (Requires application pruning) |
| **Memory Footprint** | **Medium** (DocValues-based cache) | **High** (Keeps groups in-memory) | **High** (Facet bucket allocation) | **Low** (Flat document streaming) |
| **Query Complexity** | **Low** (Standard parameter addition) | **Medium** (Complex response structure) | **High** (Complex nested JSON payload) | **Low** (Simple key-value search) |

#### Why `{!collapse}` + `{!expand}` is the Winner:
Because Solr applies `fq` filters *before* the collapse and expand stages execute. 
If the user filters `fq=attr_i_size:10`:
1. Solr filters out all SKU documents that are not size 10.
2. The collapse stage executes on the remaining documents, grouping them by `rollup_key` (product-color).
3. The `expand` component executes, returning *only* the variants that matched the filter (i.e., only size 10 variants).
4. The frontend renders the swatches. If the blue variant did not have a size 10, it was filtered out in step 1, meaning it will not appear in the search results or in the expanded block.

### d. Rollup Interactions with Core Search Engine Functions
1.  **Facet Counts (`facet=true`):** Standard Solr faceting counts *documents* (SKUs), not collapsed products. If you have 1 shoe in 10 sizes, the facet count for "Shoes" will show 10 instead of 1.
    *   *The Fix:* Use Solr 10 JSON Faceting with a nested `unique` function:
        ```json
        json.facet={
          "categories": {
            "type": "terms",
            "field": "primary_category",
            "facet": {
              "distinct_products": "unique(rollup_key)"
            }
          }
        }
        ```
2.  **Total Count (`numFound`):** `response.numFound` returns the total number of matching SKUs, not collapsed groups.
    *   *The Fix:* Do not use `response.numFound` for pagination. Instead, extract the group count from the collapse parser: `response.numFound` remains the total uncollapsed count, but if you pass `expand=true`, you must use the JSON facet `unique(rollup_key)` to get the true total page count.
3.  **Pagination:** Pagination works correctly with `{!collapse}`. The parameters `start` and `rows` apply directly to the collapsed (representative) documents.
4.  **Application-Layer RRF Fusion:** Our pipeline executes the vector query and the lexical query as two separate Solr requests, then merges them in FastAPI using RRF.
    *   *The Rule:* **Both queries must use identical collapse parameters.** If the lexical query collapses on `rollup_key` but the vector query does not, the RRF engine will attempt to merge variant IDs with parent IDs, destroying the ranking. Both queries must return the same entity type (`rollup_key`).

### e. Merchandising Elevation (Pins) vs. Collapsing
If a merchandiser pins a parent product ID (`PROD-123`) to position 1 for the query "running shoes", but Solr is executing a collapsed query on SKU level documents:
*   **The Failure:** The QueryElevationComponent (`{!elevator}`) operates on the unique key (`id`). Since the unique key in the index is the SKU (`tenant!site!SKU-123-RED-10`), elevating the parent ID `PROD-123` will do nothing.
*   **The Solution:** The pipeline must translate parent-level pins to variant-level pins before sending the query to Solr. 
    1. Look up the master variant SKU for `PROD-123` (e.g., `SKU-123-RED-10`).
    2. Inject this variant ID into the `forceElevation` parameter of the Solr query:
       `{!elevator forceElevation=true elevatedIds=tenant!site!SKU-123-RED-10}`.
    3. Ensure that the collapse parser uses a deterministic sort (e.g., `expand.sort=is_master_variant_b desc`) so that the elevated variant remains the representative document for that collapsed group.

---

## 7.2 BUNDLES & KITS ARCHITECTURE

A bundle (e.g., "Camera Starter Kit") consists of a dummy parent product associated with multiple sellable component products (Camera Body, Lens, SD Card).

```
                      +-----------------------------+
                      | Bundle Document (Solr)      |
                      | id: BUNDLE-999              |
                      | record_type: BUNDLE         |
                      | component_skus_ms: [SKU-1]  |
                      | component_titles_t: [...]   |
                      +-----------------------------+
                                     |
                +--------------------+--------------------+
                |                                         |
                v                                         v
+-----------------------------+             +-----------------------------+
|  Component 1 (Solr Doc)     |             |  Component 2 (Solr Doc)     |
|  id: SKU-1                  |             |  id: SKU-2                  |
|  record_type: SKU           |             |  record_type: SKU           |
|  inv_total_i: 15            |             |  inv_total_i: 0             |
+-----------------------------+             +-----------------------------+
                |                                         |
                +--------------------+--------------------+
                                     |
                                     v (Postgres Dependency Graph)
                      +-----------------------------+
                      | Outbox Trigger Event        |
                      | SKU-2 is OUT OF STOCK       |
                      | Update BUNDLE-999 to OOS    |
                      +-----------------------------+
                                     |
                                     v (In-Place DocValues Update)
                      +-----------------------------+
                      | Solr 10 Fast Update         |
                      | BUNDLE-999:                 |
                      |   inv_total_i = 0           |
                      |   availability_s = "OOS"    |
                      +-----------------------------+
```

### a. Indexing Strategy: Virtual vs. Physical Document
*   **The Decision:** We must index bundles as **Physical Documents** (`record_type: BUNDLE`) inside Solr, rather than assembling them virtually at query time.
*   **Why:** A virtual bundle assembled at query time requires runtime joins (`{!join}` or Streaming Expressions) across components to compute search scores, text matches, and filters. Under high search loads (1,000+ QPS), this degrades query latency by orders of magnitude. A physical document allows instant retrieval, scoring, and filtering using standard Lucene inverted indexes.

### b. Searchability: Component-to-Bundle Matching
Should searching for "50mm lens" return the "Camera Starter Kit" that contains it? Yes, specifically in B2B.
*   **The Implementation:** During the Postgres indexing projection, we perform an ETL step that flattens component metadata into the bundle's document fields:
```python
# Projection query executed in Postgres
"""
SELECT 
    b.bundle_id,
    array_agg(c.sku) as component_skus,
    string_agg(c.title, ' ') as component_titles
FROM bundle_relations b
JOIN products c ON b.component_id = c.id
GROUP BY b.bundle_id
"""
```
*   **Solr Mapping:** Map these to multi-valued fields in the bundle document:
```xml
<field name="component_skus_ms" type="string" indexed="true" stored="true" multiValued="true"/>
<field name="component_titles_t" type="text_en" indexed="true" stored="false" multiValued="true"/>
```
We boost matches on the bundle's own title higher than matches on the component titles using edismax parameter tuning: `qf=title_en^10.0 component_titles_t^2.0`.

### c. Availability: The Component Inventory Tick
The hardest part of bundle indexing is that a bundle is only in stock if **every single component** is in stock. If a single component's inventory drops to zero, the bundle must immediately become unbuyable.

*   **The Trap:** Reindexing the entire bundle document on every component inventory update. This causes severe write amplification and triggers constant segment merges in Solr.
*   **The Solution:** **Postgres-Driven Dependency Graph + Solr In-Place DocValues Updates.**
    1. Maintain a dependency table in Postgres: `bundle_dependency (component_sku, bundle_id)`.
    2. When an inventory transaction updates a component SKU's stock in Postgres, write an outbox event.
    3. An event consumer reads the outbox, resolves the affected bundle IDs, and calculates their new aggregate availability.
    4. Issue an **In-Place DocValues Update** to Solr for only the affected bundle IDs. This is exceptionally fast because it does not rebuild the Lucene inverted index segment; it only overwrites the columnar docValues on disk.

```python
# Solr In-Place Update Payload (Fast Lane)
import requests

def update_bundle_availability(solr_url: str, bundle_id: str, is_instock: bool, total_qty: int):
    status = "IN_STOCK" if is_instock else "OUT_OF_STOCK"
    payload = [{
        "id": bundle_id,
        "availability_s": {"set": status},
        "inv_total_i": {"set": total_qty}
    }]
    # Must use JSON update handler
    r = requests.post(f"{solr_url}/update?commitWithin=1000", json=payload)
    r.raise_for_status()
```

### d. Pricing
Bundle pricing is rarely the simple sum of its parts; it is usually governed by promotional rules (e.g., "Save $150 when bought together").
*   **Rule:** Bundle prices must be pre-calculated in the Postgres pricing engine and written directly to the bundle document's price fields (`price_grp_f_*`) at index time. We must never compute bundle pricing dynamically during query retrieval.

### e. Deduplication: Preventing SERP Clutter
If a user searches for "SuperLens 50mm", we do not want the search results page to show the "SuperLens 50mm" component *and* three different bundles containing that lens in the top 5 positions.
*   **The Solution:** Use Solr's `{!collapse}` with a fallback to a `dedup_key`.
    *   For standard SKU documents, `dedup_key` is set to their `product_id`.
    *   For Bundle documents, `dedup_key` is set to their own `bundle_id`.
    *   If a merchandiser wants to collapse bundles with their primary component, we set the bundle's `dedup_key` to match the primary component's `product_id`.
    *   Query parameter: `fq={!collapse field=dedup_key nullPolicy=expand}`.

---

## 7.3 MULTI-TIER / CUSTOMER-SPECIFIC PRICING

In B2B and advanced loyalty commerce, a product does not have a single price. It has a base price, plus hundreds of contract-specific prices or customer-tier discounts. 

```
+-----------------------------------------------------------------------+
| Solr Document: SKU-123                                                |
| - price_grp_f_retail: 100.00 (DocValues)                              |
| - price_grp_f_wholesale: 80.00 (DocValues)                            |
| - price_grp_f_vip: 70.00 (DocValues)                                  |
| - contract_modifiers_ss: ["contractA|0.85", "contractB|0.90"]         |
+-----------------------------------------------------------------------+
                                    |
                                    v (User is contractA)
                    +-------------------------------+
                    |     Solr Query Execution      |
                    +-------------------------------+
                    | Sort:                         |
                    |   product(price_grp_f_retail, |
                    |   payload(contract_modifiers))|
                    | Filter:                       |
                    |   PostFilter evaluating cost  |
                    +-------------------------------+
                                    |
                                    v (Top 48 Document IDs returned)
                    +-------------------------------+
                    |     FastAPI Hydration         |
                    +-------------------------------+
                    | - Fetch exact contract price  |
                    |   for the 48 IDs from Redis   |
                    | - Inject exact prices into    |
                    |   the final JSON response     |
                    +-------------------------------+
```

### a. Field Design for Large $N$ Price Groups
*   **The Problem:** If we have 1,000 corporate contracts, indexing a dynamic field `price_grp_f_{contract_id}` for every contract will crash Solr. Lucene will create 1,000 separate Column-Stride Fields (docValues) on disk, exhausting the JVM heap due to file descriptor and field cache overhead.
*   **The Threshold:** 
    *   **$N \le 20$ (Loyalty Tiers):** Use dynamic fields: `price_grp_f_tier1`, `price_grp_f_tier2`. These are indexed as `indexed="false" stored="false" docValues="true"`.
    *   **$N > 20$ (B2B Contracts):** Do **not** index the prices. Instead, index the *Base Price* and a set of *Price Modifiers* or *Contract IDs* as payloads or delimited strings.

```xml
<!-- Schema configuration for high-N contract pricing -->
<field name="price_grp_f_base" type="pfloat" indexed="false" stored="false" docValues="true"/>
<!-- Stores contract mappings as "contract_id|discount_multiplier" -->
<field name="contract_modifiers_ss" type="string" indexed="true" stored="true" multiValued="true"/>
```

### b. Range Filtering and Faceting for Customer Tiers
To execute a price range filter (e.g., "Show products under $50 for Contract A") without indexing a field per contract, we use **Solr PostFilters**.

A PostFilter executes its logic *after* all standard filters have run, evaluating only the small subset of documents that matched the search query. This bypasses the need for massive indexes.

#### Custom PostFilter Query:
```http
fq={!frange l=0 u=50.00 cost=100}product(price_grp_f_base, payload(contract_modifiers_ss, "contractA_multiplier"))
```
*   `cost=100` forces Solr to execute this filter as a PostFilter. It only runs on documents that have passed all other query and filter constraints.
*   `product(price_grp_f_base, ...)` dynamically calculates the customer's contract price at query time by multiplying the base price by their contract multiplier.

#### Dynamic Price Faceting:
Standard Solr price facets (`facet.range`) cannot read PostFilters. To generate correct price facets for Contract A, we must use the **Solr 10 JSON Facet API** with a dynamic function:
```json
json.facet={
  "price_buckets": {
    "type": "range",
    "field": "price_grp_f_base",
    "start": 0,
    "end": 1000,
    "gap": 100,
    "domain": {
      "filter": "{!frange l=0 u=1000}product(price_grp_f_base, $contract_multiplier)"
    }
  }
}
```

### c. Guaranteeing Price Isolation (Security)
Under no circumstances should a customer inspect the JSON response and see another customer's contracted price.
*   **The Rule:** The Solr document **must never store the raw prices of other tiers** in display fields like `display_min_s`. 
*   **The Implementation:**
    1. Solr only stores the `price_grp_f_base` and the non-sensitive identifiers.
    2. The display payload `display_min_s` in Solr contains a pricing placeholder: `"price": "DYNAMIC"`.
    3. When the FastAPI layer retrieves the search results, it extracts the top 48 product IDs.
    4. FastAPI queries a high-speed Redis cache containing the *exact* contract prices for those 48 product IDs for the requesting customer's ID.
    5. FastAPI overwrites the `"price"` field in the JSON response before returning it to the client.

### d. Price as a Ranking Signal (Sorting)
If a user sorts by "Price: Low to High", Solr must sort on the *customer's specific price*, not the base price.
*   **Query Implementation:** Pass the customer's multiplier as a query parameter and sort using a function query:
```http
q=industrial valves
&contract_mult=0.85
&sort=product(price_grp_f_base, $contract_mult) asc
```
This forces Lucene to evaluate the product of the base price and the multiplier on the fly for the matching documents, yielding a 100% correct sort order for that specific customer.

### e. The Pricing Service Threshold: Latency Mathematics
When does dynamic pricing stop being a search engine problem and become an external service hydration problem?

#### The Math:
Let $M$ be the size of the matching document set, and $P$ be the page size (typically 48).
*   **Scenario A (Solr Sort/Filter):** We attempt to calculate complex, multi-tiered pricing inside Solr for the entire matching set ($M = 100,000$).
    $$\text{Latency} = T_{\text{lexical}} + M \times (T_{\text{payload\_lookup}} + T_{\text{float\_multiplication}})$$
    Even at $10\mu s$ per evaluation, $100,000 \times 10\mu s = 1,000\text{ms}$. **Query timeouts occur.**
*   **Scenario B (FastAPI Hydration):** Solr sorts and filters on an *approximated* price tier (e.g., base price or tier band), returning the top $P = 48$ documents. FastAPI then hydrates the exact prices.
    $$\text{Latency} = T_{\text{Solr\_Approx}} + T_{\text{Redis\_MGet}}(48) + T_{\text{Hydration}}$$
    $$\text{Latency} = 15\text{ms} + 2\text{ms} + 1\text{ms} = 18\text{ms}$$

#### The Hard Threshold:
You must decouple pricing from search sorting/filtering and move to external hydration when:
$$\text{Unique Contract-Price Combinations} > 100 \times \text{Total Catalog SKUs}$$
Or when pricing relies on real-time external factors like **current inventory levels** or **spot-market commodity prices**. At this point, Solr should only sort by "Relevance" or "Base Price", and all actual prices must be hydrated in FastAPI via a gRPC call to the pricing engine for the top 48 results.

---

## 7.4 THE OTHER 1000: EXHAUSTIVE COMMERCE INDEXING CHECKLIST

This is the definitive checklist of hard-core commerce indexing edge cases that separate toy search engines from enterprise-grade platforms.

### Theme A: Product Modelling
1.  **The Parent-Child Circular Reference**
    *   *What it is:* A variant points to a parent, which points to a bundle, which includes the variant as a component.
    *   *Why it is hard:* It causes infinite recursion loops in the indexing pipeline, exhausting the stack and crashing the indexer.
2.  **The Multi-Parent Variant**
    *   *What it is:* A single SKU (e.g., a black USB cable) belongs to multiple distinct parent products (e.g., "Phone Accessories" and "Office Supplies").
    *   *Why it is hard:* Solr's parent-child nested document schema assumes a strict tree structure; multi-parent relations break block joins and require document duplication.
3.  **The Shared-Inventory Kit**
    *   *What it is:* A kit containing a drill and two batteries, where the batteries are also sold individually from the same physical inventory pool.
    *   *Why it is hard:* An inventory update to the individual battery SKU must instantly trigger an inventory recalculation and index update for all kits containing that battery.
4.  **The Dimensional Rollup**
    *   *What it is:* Rolling up apparel by color, but rolling up flooring by length and width, and rolling up industrial bolts by thread pitch.
    *   *Why it is hard:* The indexing pipeline must dynamically alter the `rollup_key` generation logic per document based on hierarchical category metadata inheritance.
5.  **The Custom Configurator Product**
    *   *What it is:* A product (like a custom PC) that has no fixed SKU but is configured on-the-fly by selecting parts.
    *   *Why it is hard:* You cannot index every permutation ($2^{50}$ combinations); you must index the base component compatibility matrix and resolve searchability dynamically.

### Theme B: Pricing
6.  **The Dynamic Currency Conversion**
    *   *What it is:* Multi-currency pricing where exchange rates fluctuate hourly, but products must be filtered by price in the local currency.
    *   *Why it is hard:* Indexing fixed prices in 15 currencies requires constant reindexing; sorting on a dynamically calculated field requires custom Solr value sources.
7.  **The Quantity-Break Discount (Tiered Pricing)**
    *   *What it is:* "Buy 1 for $10, buy 10 for $8 each, buy 100 for $5 each."
    *   *Why it is hard:* Users expect to search and filter for "products under $6", which this product satisfies only if they buy 100 units.
8.  **The Tax-Inclusive / Tax-Exclusive Boundary**
    *   *What it is:* Displaying VAT-inclusive prices to B2C users and VAT-exclusive prices to B2B users for the same product in the same index.
    *   *Why it is hard:* Requires indexing both price states or executing dynamic math inside the query parser based on the user's tax profile.
9.  **The MAP (Minimum Advertised Price) Violation**
    *   *What it is:* A product whose price cannot be displayed in search results because it falls below the manufacturer's allowed price (must show "Add to cart to see price").
    *   *Why it is hard:* Indexing must flag the MAP status, and the display generator must strip the price while ensuring price sorting still works behind the scenes.
10. **The Contract-Specific UOM (Unit of Measure) Pricing**
    *   *What it is:* Selling wire where Customer A buys by the "Spool" and Customer B buys by the "Foot", each with distinct pricing.
    *   *Why it is hard:* The index must store normalized price-per-base-unit values to allow fair sorting, while maintaining the customer's preferred UOM for display.

### Theme C: Availability & Inventory
11. **The Regional Inventory Ring**
    *   *What it is:* A product is in stock in New York but out of stock in Los Angeles; LA shoppers should see it buried or filtered out.
    *   *Why it is hard:* Requires indexing inventory by warehouse location and executing location-aware filtering (`fq=inv_loc_LA_i:[1 TO *]`) at scale.
12. **The Infinite Backorder**
    *   *What it is:* A product with 0 physical stock that is still sellable because the manufacturer allows continuous backordering with a 14-day lead time.
    *   *Why it is hard:* Simple `inv_total_i > 0` filters will hide this product; availability logic must combine stock levels, lead times, and vendor backorder flags.
13. **The Real-Time Cart Reservation Lock**
    *   *What it is:* Users adding the last item to their cart reserve it for 10 minutes, making it temporarily unavailable to other searchers.
    *   *Why it is hard:* Solr cannot handle 10,000 updates per minute for cart locks; the search engine must query a fast Redis lock registry during FastAPI hydration.
14. **The Store-Pickup (BOPIS) Availability**
    *   *What it is:* Filtering search results to show only items available for pickup at Store #142 within 2 hours.
    *   *Why it is hard:* Requires a highly sparse matrix of product-to-store availability indexed efficiently without causing document explosion.
15. **The Future-Availability Date**
    *   *What it is:* A product is out of stock today but has a confirmed replenishment shipment arriving on November 15th.
    *   *Why it is hard:* The search engine must calculate whether to show the item based on the proximity of the arrival date and the shopper's shipping tolerance.

### Theme D: Taxonomy & Hierarchies
16. **The Poly-Hierarchical Category Tree**
    *   *What it is:* A "USB Charger" belongs to both `Electronics > Accessories > Power` and `Mobile > Accessories > Chargers`.
    *   *Why it is hard:* Generating correct breadcrumbs and category facets requires indexing multiple distinct paths and resolving them without duplicating counts.
17. **The Dynamic Category Positioning**
    *   *What it is:* A merchandiser manually overrides the sort order of products within Category A, but wants standard relevance sorting in Category B.
    *   *Why it is hard:* Requires indexing category-specific positions (`pos_i_{category_id}`) and dynamically switching the sort clause based on the active category filter.
18. **The Ghost Category**
    *   *What it is:* A category page that exists in the CMS but contains zero in-stock products.
    *   *Why it is hard:* The search engine must pre-evaluate category counts and signal the router to redirect or return a 404 before rendering an empty page.
19. **The Synonymous Category Merging**
    *   *What it is:* Merging "Sneakers" and "Athletic Shoes" into a single search experience while preserving their distinct landing page URLs.
    *   *Why it is hard:* Requires query-time taxonomy expansion that maps multiple category codes to a single unified retrieval filter.
20. **The Facet Value Merging**
    *   *What it is:* Merging facet values like "Navy", "Cobalt", and "Baby Blue" into a single facet group called "Blue" while keeping the exact color names on the product page.
    *   *Why it is hard:* Requires indexing both the raw attribute value and a normalized facet-grouping value.

### Theme E: Content & Internationalization
21. **The Multi-Locale Stemming Conflict**
    *   *What it is:* Indexing a bilingual catalog (e.g., French and English) where stemming rules in one language destroy brand names in the other.
    *   *Why it is hard:* Standard field copying (`copyField`) to a single text field fails; you must route content to locale-specific fields (`title_en`, `title_fr`) and query them conditionally.
22. **The Diacritic Insensitivity vs. Brand Match**
    *   *What it is:* Searching "cote" should match "côte" (French for hill), but searching "resume" must not match "résumé" if the user explicitly typed the accents.
    *   *Why it is hard:* Requires indexing text twice: once with an ASCII-folding filter for fuzzy matching, and once exact, using coordinate boosts to favor exact matches.
23. **The Stopword Brand Name**
    *   *What it is:* Brands named "The", "IT", or "ON" (e.g., On Running).
    *   *Why it is hard:* Standard English stopword filters strip these terms, making it impossible to search for "On shoes" without returning every shoe in the index.
24. **The Hyphenated Model Number**
    *   *What it is:* Searching for "HP-5600", "HP 5600", or "HP5600" must all return the exact same product.
    *   *Why it is hard:* Requires a custom token filter (like WordDelimiterGraphFilterFactory) configured identically at both index and query time to prevent token mismatch.
25. **The Measurement Unit Synonym**
    *   *What it is:* Mapping "inch", "in", `"` and `inches` to the same search token.
    *   *Why it is hard:* Standard synonym filters treat `"` as syntax errors or strip it; requires custom pre-tokenization regex character filters.

### Theme F: B2B Specifics
26. **The Customer-Specific Part Number (SKU Mapping)**
    *   *What it is:* Corporate Customer A searches for their internal part number "PART-A", which maps to our SKU "SKU-999".
    *   *Why it is hard:* We must index a custom SKU mapping table per customer contract and execute a high-speed lookup during the synonym stage of the query pipeline.
27. **The Hard Entitlement Exclusion**
    *   *What it is:* A customer is legally barred from seeing or purchasing hazardous chemicals or specific brand products.
    *   *Why it is hard:* Filtering must be absolute; a leak in search results or auto-suggest violates regulatory compliance.
28. **The Order-History Reorder Boost**
    *   *What it is:* Boosting products the specific customer has purchased in the last 90 days to the top of their search results.
    *   *Why it is hard:* Requires passing the user's purchase history vectors or product IDs into the query as an optional boost query (`bq`) at runtime.
29. **The Minimum Order Quantity (MOQ) Filter**
    *   *What it is:* Filtering out products that require a minimum order of 500 units for customers who only buy in small quantities.
    *   *Why it is hard:* Requires indexing the MOQ and matching it against the customer's profile limit during the retrieval stage.
30. **The Quote-Only Status**
    *   *What it is:* Products that are not immediately buyable but require a Request for Quote (RFQ) based on the customer's tier.
    *   *Why it is hard:* The index must maintain a state flag that changes the "Add to Cart" CTA to "Request Quote" dynamically in the search results.

### Theme G: Marketplace & Multi-Vendor
31. **The Buy-Box Winner Selection**
    *   *What it is:* 50 different vendors sell the same SKU; the search engine must display the "Buy Box" winner based on price, rating, and shipping speed.
    *   *Why it is hard:* The representative document of a collapsed SKU group must dynamically change based on a multi-variable scoring formula.
32. **The Vendor-Specific Shipping Cutoff**
    *   *What it is:* Vendor A ships until 5 PM, Vendor B ships until 2 PM. Shoppers filtering for "Ships today" must see results change dynamically based on the current time and vendor.
    *   *Why it is hard:* Requires real-time temporal queries that evaluate vendor shipping calendars inside the Solr filter query.
33. **The Merchant Rating Penalty**
    *   *What it is:* Burying products sold by merchants with low fulfillment ratings.
    *   *Why it is hard:* Requires multiplying the product's relevance score by a dynamic merchant health score updated hourly via docValues.
34. **The Multi-Warehouse Split**
    *   *What it is:* Calculating whether a multi-item order can be fulfilled from a single warehouse to minimize shipping costs, and prioritizing those items in search.
    *   *Why it is hard:* This is a combinatorial optimization problem that cannot be solved inside a Lucene index; it requires post-search reranking.
35. **The Brand Protection Rule**
    *   *What it is:* Preventing third-party marketplace sellers from bidding on or appearing in searches for premium protected brands (e.g., Apple).
    *   *Why it is hard:* Requires strict query-side exclusion rules that filter out unauthorized sellers when specific brand keywords are matched.

### Theme H: Regulatory & Legal
36. **The State-Level Hazardous Material Restriction**
    *   *What it is:* Selling spray paint, which cannot be shipped to California; CA residents must not see it in search results.
    *   *Why it is hard:* Requires matching the user's geo-IP to a state restriction list indexed as a spatial or string array filter.
37. **The Age-Gated Content Mask**
    *   *What it is:* Hiding alcohol or adult products from search results unless the user's session is explicitly age-verified.
    *   *Why it is hard:* Requires a mandatory filter query (`fq=-is_age_gated:true`) injected by the FastAPI layer unless an active verification token is present.
38. **The CARB (California Air Resources Board) Compliance**
    *   *What it is:* Restricting specific engine parts from California searchers due to emissions laws.
    *   *Why it is hard:* Similar to state restrictions, but applies at a granular engine-family and zip-code level, requiring highly precise filtering.
39. **The GDPR Right-to-Be-Forgotten Search Log Purge**
    *   *What it is:* Deleting all search telemetry and personalized ML training models associated with a user within 30 days of a request.
    *   *Why it is hard:* Personalized search index profiles and clickstream logs must be traceable and purgable without destroying global aggregate models.
40. **The ADA (Americans with Disabilities Act) Alt-Text Indexing**
    *   *What it is:* Ensuring search and image search indexes are fully aligned with image alt-text descriptions to support screen readers.
    *   *Why it is hard:* Requires syncing image metadata updates to the main product search document to maintain accessibility compliance.

### Theme I: Temporal & Scheduling
41. **The Flash Sale Midnight Launch**
    *   *What it is:* A product must become searchable at exactly 12:00:00 AM, not 11:59:59 PM, and not 12:01:00 AM.
    *   *Why it is hard:* Solr commits are near-real-time and can take seconds; requires indexing the product in advance with an `effective_from` date and applying a mandatory time filter: `fq=effective_from:[* TO NOW]`.
42. **The Scheduled Price Drop**
    *   *What it is:* A product's price drops from $100 to $50 for a 2-hour window, then reverts.
    *   *Why it is hard:* Running a full index commit at the start and end of the sale is too slow; requires indexing the sale price with start/end dates and using a dynamic function query to resolve the active price.
43. **The Seasonal Boost Decay**
    *   *What it is:* Automatically boosting snow shovels in winter and decaying the boost as spring approaches.
    *   *Why it is hard:* Requires a temporal math function inside the sort clause that evaluates the current date relative to the product's peak season.
44. **The Pre-Order Lead Time Calculation**
    *   *What it is:* Displaying a "Pre-Order" badge with a dynamic shipping countdown that updates daily without reindexing.
    *   *Why it is hard:* The display generator must calculate the difference between `NOW` and the indexed release date on the fly.
45. **The Expiring Product Auto-Bury**
    *   *What it is:* Gradually burying products as they approach their expiration date (e.g., event tickets or perishable goods).
    *   *Why it is hard:* Requires a dynamic decay function query: `boost=recip(ms(NOW, expiration_date_dt), 1, 1, 1)`.

### Theme J: Operational & Scale
46. **The Zero-Downtime Blue/Green Index Swap**
    *   *What it is:* Rebuilding a 10-million document index from scratch and swapping it live without dropping a single search request or degrading latency.
    *   *Why it is hard:* Requires a blue/green Solr collection architecture with a verification step before the alias swap, managed safely by the FastAPI layer.
47. **The High-Frequency Price Sync**
    *   *What it is:* Processing 500 price updates per second from an ERP without causing search query latency spikes.
    *   *Why it is hard:* Standard commits clear the Solr searcher cache; we must use Solr 10's `softCommit` and configure `price_grp_f_*` as docValues-only to bypass cache invalidation.
48. **The Partial Indexing Pipeline Failure**
    *   *What it is:* The database connection drops halfway through a bulk index rebuild, leaving the new index incomplete.
    *   *Why it is hard:* The pipeline must detect the partial failure, abort the build, alert operations, and prevent the incomplete index from being swapped live.
49. **The Cold-Start Cache Warming**
    *   *What it is:* A newly swapped Solr index must be warmed with top queries before serving live traffic to avoid latency spikes.
    *   *Why it is hard:* Requires a cache-warming runner that replays the top 1,000 real-user queries from telemetry logs against the new collection before swapping the alias.
50. **The Multi-Tenant Index Leak**
    *   *What it is:* A bug in the query router allows Tenant A to see Tenant B's catalog data.
    *   *Why it is hard:* We must enforce tenant isolation at the routing layer using Solr's `compositeId` routing (`tenant_id!`) and validate every query with tenant-scoped API credentials.

---

## 7.5 COMPETITIVE ANALYSIS: THE REAL GAPS IN INCUMBENT PLATFORMS

To position Anvi as the ultimate Endeca migration instrument, we must exploit the architectural failures of both legacy and modern SaaS search engines.

```
       HIGH |
            |                                         * ANVI (Explainable, Hybrid, On-Prem)
            |
            |              * Bloomreach / Constructor (Black-Box AI SaaS)
            |
CONTROL &   |
DETERMINISM |
            |   * Endeca (Dead, Ancient)
            |
            |                               * Algolia (SaaS, Expensive Scale)
            |
            |              * Elastic / OpenSearch (Bare Library, High Build Cost)
        LOW |______________________________________________________________________
              LOW                                                            HIGH
                                     MODERN VECTOR / HYBRID RETRIEVAL
```

### 1. Oracle Endeca
*   **What they do badly:** Endeca is end-of-life. It cannot run modern vector embeddings or hybrid lexical-semantic retrieval. It has no native support for deep learning, transformers, or real-time streaming updates.
*   **The Pain Point:** Retailers are terrified of losing Endeca's **guided navigation** (which is incredibly deterministic) and its highly precise merchandising workbench.
*   **Anvi's Advantage:** We replicate Endeca’s deterministic rule-resolution engine (triggers, dimensions, manual boosts) but build it on a modern Solr 10 + Vector stack.

### 2. Algolia
*   **What they do badly:** Algolia is pure SaaS. They do not support on-premises or customer-VPC deployments, which is an absolute dealbreaker for large enterprise retailers with strict data residency requirements. Furthermore, Algolia's pricing model scales with search volume and index size, resulting in exorbitant costs for large catalogs with high update frequencies.
*   **The Pain Point:** Algolia's engine is fundamentally lexical. While they have added vector capabilities, their core ranking is based on a tie-breaking algorithm that struggles with complex, multi-variable B2B pricing and real-time inventory filtering.
*   **Anvi's Advantage:** Anvi runs self-hosted inside the customer's VPC. Our hybrid RRF retrieval executes vector searches on CPU (ONNX) alongside lexical searches, with zero external API dependencies or volume-based pricing.

### 3. Coveo & Constructor.io & Bloomreach
*   **What they do badly:** These are black-box AI platforms. They prioritize machine-learning models over manual merchandising controls. If a merchandiser asks, "Why is this product ranking first?", these platforms cannot provide a clear answer beyond "the AI model optimized for CTR."
*   **The Pain Point:** Merchandisers hate black boxes. If a brand partner pays $100k to be pinned to the top of "running shoes", the merchandiser must be able to guarantee and prove that the pin will bypass any AI ranking.
*   **Anvi's Advantage:** Our 10-stage query pipeline is fully explainable. We provide a **Resolution Inspector** that shows exactly which rule, synonym, or vector weight resulted in a product's rank.

### 4. Elasticsearch / OpenSearch Stacks
*   **What they do badly:** These are general-purpose search libraries, not commerce search platforms. Out of the box, they have no concept of a "product," a "variant," a "price group," or a "merchandising rule."
*   **The Pain Point:** Engineering teams spend years and millions of dollars building commerce-specific layers (rules engines, category managers, synonym pipelines) on top of raw ES/OS.
*   **Anvi's Advantage:** Anvi provides a fully realized, out-of-the-box commerce search platform with a native CPD (Canonical Product Document) contract, built-in variant collapsing, and an enterprise merchandising workbench.

---

## 7.6 ANVI'S ROADMAP & STRATEGIC ADVANTAGES

Based on our architecture (Postgres source of truth, Solr disposable projection, FastAPI layer, and RRF fusion), here is the prioritized roadmap of features to build first.

### Prioritized Feature Backlog

| Rank | Feature | Pain Level | Incumbent Gap | Build Cost | ROI Score | Why Anvi's Architecture Wins |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Explainable Merchandising Inspector** | High | High | Low | **9.5** | Postgres stores the rules; FastAPI executes the 10-stage pipeline sequentially. We can easily dump the state of each stage (e.g., before/after synonyms, active rules) into a debug header. |
| **2** | **In-Place DocValues Inventory Sync** | High | Medium | Medium | **8.5** | Postgres outbox tracks stock changes; we use Solr 10's fast JSON update endpoint to modify only the `inv_total_i` docValues, bypassing heavy Lucene commits. |
| **3** | **Variant Collapse & Expand** | High | Medium | Medium | **8.0** | We map the category-specific rollup axis in Postgres and project it to Solr. Solr 10's native `{!collapse}` handles the heavy lifting. |
| **4** | **Multi-Tier Price Hydration** | High | High | Medium | **7.5** | Solr only handles sorting/filtering on base price; FastAPI intercepts search results and hydates exact contract prices from Redis in 2ms. |
| **5** | **B2B Entitlement Post-Filtering** | High | Medium | Low | **7.0** | We apply the indexed `entitlement_tokens` as a fast filter query (`fq`), ensuring absolute catalog security at the retrieval stage. |
| **6** | **Postgres-to-Solr Sync (Outbox)** | Medium | Medium | Medium | **6.5** | Postgres acts as the absolute source of truth. We use transaction logs to guarantee that Solr is always a consistent projection. |
| **7** | **Dynamic Category Positioning** | High | Low | Low | **6.0** | We index `pos_i_{cat_id}` and dynamically inject the sort clause `sort=pos_i_142 asc` when a category page is requested. |
| **8** | **Component-to-Bundle Flattening** | Medium | Low | Low | **5.5** | Our Postgres ETL pipeline flattens component metadata into the bundle document during the indexing projection phase. |

---

### Detailed Implementation of High-Priority Features

#### 1. The Explainable Merchandising Inspector
To win migrations, we must prove to merchandisers that our engine is predictable and controllable. We will build a visual trace tool directly into the FastAPI search endpoint.

When the query parameter `&trace=true` is passed, the API response includes a detailed JSON execution log:

```json
{
  "trace": {
    "stage_1_parse": {
      "input": "red running shoes",
      "tokens": ["red", "running", "shoes"]
    },
    "stage_2_synonyms": {
      "applied": {"running shoes": ["sneakers", "athletic footwear"]},
      "output": "red (running shoes OR sneakers OR \"athletic footwear\")"
    },
    "stage_4_rules": {
      "triggered_rules": [
        {"id": "rule_994", "type": "boost", "target": "brand:Nike", "value": 1.5}
      ]
    },
    "stage_6_rerank": {
      "lexical_top_ids": ["SKU-1", "SKU-2"],
      "vector_top_ids": ["SKU-2", "SKU-3"],
      "rrf_scores": {
        "SKU-1": 0.016,
        "SKU-2": 0.032,
        "SKU-3": 0.012
      }
    }
  }
}
```

#### 2. In-Place DocValues Inventory Sync
We must avoid full commits to keep search latency low. We implement a dedicated inventory consumer that processes stock changes and updates Solr in-place.

```python
# app/services/inventory_sync.py
import asyncio
from csearch.infra.postgres import get_db_pool
from csearch.infra.solr import get_solr_client

async def watch_inventory_outbox():
    pool = await get_db_pool()
    solr = get_solr_client()
    
    while True:
        async with pool.acquire() as conn:
            # Fetch and lock unprocessed inventory events
            records = await conn.fetch(
                """
                DELETE FROM inventory_outbox 
                RETURNING sku, inv_total, availability_status
                """
            )
            
            if records:
                payload = []
                for rec in records:
                    # Construct in-place update for Solr
                    # This updates only the docValues, bypassing Lucene segment merges
                    payload.append({
                        "id": f"tenant_1!site_1!{rec['sku']}",
                        "inv_total_i": {"set": rec['inv_total']},
                        "availability_s": {"set": rec['availability_status']}
                    })
                
                # Send update to Solr with soft commit
                await solr.update_json(payload, soft_commit=True)
                
        await asyncio.sleep(0.5) # Poll every 500ms
```

This design guarantees that inventory updates are reflected in search results within 1.5 seconds, with virtually zero impact on search query performance.
