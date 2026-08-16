# Commerce indexing consult — deepseek

Model `deepseek-v4-flash` · finish `stop` · 47,813 chars

---

# HARD PARTS OF COMMERCE INDEXING — ANVI ENGINEERING BRIEF

---

## 7.1 VARIANT ROLLUP — DESIGN FOR SOLR 10

### a. Rollup Axis Configuration

**Architectural answer:** The rollup axis is a **category-level merchandising config**, not a document field. It belongs in Postgres, in the `category_config` table, keyed by `(tenant_id, site_id, category_id)`. The document carries the raw variant data (`variant_axis_values` map); the *interpretation* of which axis to roll up on is a query-time decision.

**Concrete schema:**

```sql
CREATE TABLE category_rollup_config (
    tenant_id TEXT NOT NULL,
    site_id   TEXT NOT NULL,
    category_id TEXT NOT NULL,
    rollup_axis TEXT NOT NULL,  -- e.g. 'color', 'size', 'style'
    rollup_display_field TEXT NOT NULL,  -- e.g. 'color_name_s'
    include_variant_count INTEGER DEFAULT 1,
    PRIMARY KEY (tenant_id, site_id, category_id)
);
```

**Why not in the document?** The same physical product can appear in multiple categories. Shoes in "Men's Running" roll up by color; the same shoe in "Men's Narrow" rolls up by width. A document field can't express both. The merchandiser sets it once per category; the query pipeline reads it.

**Why not in merchandising rules?** Rules are for conditional overrides. Rollup axis is a stable structural property. It gets its own table and its own UI tab in the merchandiser workbench.

**What must be indexed (new fields):**

```xml
<field name="variant_axis_s" type="string" indexed="true" stored="true"/>
<field name="variant_axis_value_s" type="string" indexed="true" stored="true"/>
<field name="variant_axis_count_i" type="pint" indexed="true" stored="true"/>
<field name="swatch_image_s" type="string" indexed="false" stored="true"/>
<field name="swatch_alt_s" type="string" indexed="false" stored="true"/>
```

### b. Swatches and "Available in 7 Colours"

**Indexed per-variant documents** (which you already have) get three new fields:
- `variant_axis_s` = "color"  
- `variant_axis_value_s` = "Red"  
- `swatch_image_s` = URL  
- `swatch_alt_s` = "Red sneaker"

**The rollup query** uses Result Grouping (not collapse/expand — see below):

```
q=*:*
fq=category:"Men's Running"
group=true
group.field=rollup_key
group.limit=1
group.ngroups=true
group.facet=true
group.facet.field=variant_axis_value_s
```

The `group.facet.field` gives you facet counts per group. The `swatch_image_s` comes from the representative document in each group.

**"Available in 7 colours"** = the ngroups count for that rollup key when you filter by that color. That's a second query with `fq=variant_axis_value_s:Red` — but you don't run it per result. You pre-compute it for the top N rollup keys in a single facet query (see Section c).

### c. THE HARD CASE: filter by size=10, show only colours in size 10

**The correct Solr 10 answer: nested `json.facet` with the variant matrix as a separate type of document.**

**Index the variant matrix document.** You already have `record_type: VARIANT_MATRIX`. Each matrix document covers one rollup group:

```
{
  "id": "tenant!site!matrix!product123",
  "record_type": "VARIANT_MATRIX",
  "product_id": "product123",
  "rollup_key": "rollup!product123",
  "variant_combinations": [
    {"color": "Red", "size": 10, "availability": "IN_STOCK", "price": 79.99},
    {"color": "Red", "size": 11, "availability": "OUT_OF_STOCK", "price": 79.99},
    {"color": "Blue", "size": 10, "availability": "IN_STOCK", "price": 79.99}
  ]
}
```

**The query** is a nested filter on the matrix:

```
q=*:*
fq=category:"Men's Running"
fq=variant_combinations.size:10
&json.facet={
  "color_facets": {
    "type": "terms",
    "field": "variant_combinations.color",
    "domain": {"filter": "variant_combinations.size:10"},
    "facet": {
      "in_stock_count": "sum(variant_combinations.availability == 'IN_STOCK')"
    }
  }
}
```

**Why this beats the alternatives:**

| Approach | Problem |
|---|---|
| `{!collapse}` + `{!expand}` | Collapse returns ONE doc per group. Expand returns all children — but then you're back to having multiple rows per product. You lose faceting on the collapsed groups. The `nullPolicy=expand` interacts badly with filtered variants. Not usable for the swatch-count problem. |
| Result Grouping (`group=true`) | Good for rollup display. But `group.facet` computes facets *within* the current filter only. It does NOT solve "size=10 → only show colours in size 10" because the colour facet is on the child docs and filtering by size happens *before* grouping. You'd get colours that exist in any size, or empty facets. |
| JSON Facet nested terms | This is the right tool. A nested facet on `variant_combinations.color` with a `domain` filter is a single round trip. |
| Separate variant-matrix document | Required. The nested field type in Solr 10 (`NestedObjectField`) is the only way to represent "a product has an array of variant combos" without exploding into separate docs or multi-valued flattened fields. |

**The critical Solr 10 caveat:** Nested documents in Solr require `indexed="true"` on the parent field. You cannot use `docValues` on nested object fields. This means variant matrix documents are heavier on RAM. Budget for that — it's the price of correctness.

**For the actual result rows (not the facets):**

1. First query: rollup result groups with `group=true, group.field=rollup_key, group.limit=1`. This returns the representative docs.
2. Second query: `json.facet` on the top N rollup keys to get swatch arrays and counts:

```
q=*:*
fq=rollup_key:(key1 OR key2 OR key3 ... keyN)
&json.facet={
  "swatches": {
    "type": "terms",
    "field": "variant_axis_value_s",
    "domain": {"blockChildren": "variant_axis_s:color"},
    "facet": {"count": "unique(variant_axis_value_s)"}
  }
}
```

N is 10–20, not 50. One extra round trip, not one per row.

### d. Interaction with facets, total, pagination, RRF

**Facet counts:** Count **products** (unique rollup groups), not variants. In Result Grouping, use `group.facet=true` and set `facet.limit=-1` on the group-level facet. This is what your current code does with `group.facet=true`. Correct. Keep it.

**`total`:** The rollup count is `ngroups`. Override the existing total with `group.ngroups`.

**Pagination:** Page over **groups**, not docs. `group.offset` and `group.limit` are your pagination controls. Never use `start`/`rows` with grouping — it pages the underlying documents, not the groups, and you'll get duplicate products across pages.

**RRF fusion — the vector branch problem:** Your fusion stage merges ranks from two Solr queries. If the lexical branch groups (rollup) but the vector branch does not, their document IDs differ and RRF miscalculates.

**The fix:** Apply **grouping in BOTH branches**, or group AFTER fusion. Since the vector branch is a separate Solr query, and you can't `group=true` on a kNN query in Solr 10 (kNN doesn't support grouping), you must:

1. Run the vector query **without grouping** (top 1000).
2. Map each vector result to its `rollup_key` in the application layer.
3. Take the maximum score per rollup_key.
4. Create the fused rank using the lexical branch's grouped results.

This is the only correct approach given Solr 10's limitations.

### e. Pinned/elevated variant and collapse

**What breaks:** If the pinned document is a child variant and the parent group is collapsed, Solr's QueryElevationComponent pushes the variant to position 0. The parent group doesn't appear, so you get a single variant with no swatches and no rollup count. The user sees "Blue, Size 10" with no indication other colors exist.

**Fix:** You must **elevate the parent**, not the variant. The merchandiser's pins are defined in the workbench as `pinned_for_queries`. When building the Solr query, translate the pin target to its `rollup_key` (look up the product in Postgres once per request) and emit `id:"rollup_key"` with `forceElevation=true`. The application serves the pinned variant's thumbnail, but the result group is the parent.

If the pin is per-variant (the merchandiser literally pins the red, size-10 variant to position 1), you need a separate field `pinned_variant_id_s` indexed per variant, and the QueryElevationComponent must act on that field, not the group.

**Solr 10 caveat:** QueryElevationComponent does not work with Result Grouping. Elevation and grouping are mutually exclusive in Solr 10. You'll need to apply elevation AFTER grouping, as a post-processing step in the rerank stage (stage 7 of your pipeline). This is a known gap.

---

## 7.2 BUNDLES / KITS

### a. Indexed document vs. virtual assembly

**Both.** But the contract is specific:

- **Index the bundle as its own document** with type `BUNDLE`, with its own title, description, category, and the bundle price (aggregate if no explicit price).
- **Index a `bundle_components_s` field** containing the product IDs of components.
- **Do NOT index component text into the bundle doc.** No copying component titles into bundle. Search for a component must find the *component*, not the bundle, unless the merchandiser explicitly adds the bundle to a synonyms rule.

**Why index the bundle:** The bundle has its own merchandising (boost, bury, pin), its own category placement, its own price. Virtual assembly at query time would cost you a round trip per bundle in the result set — 20+ bundles on a page = 20 extra queries. Unacceptable.

**Why index components separately:** You need component availability and price to be fresh. Virtual assembly is a **availability check**, not a **search problem**.

### b. Should searching a component find the bundle?

**Default: No.** A bundle is a distinct product with distinct intent. If the user searches "t-shirt and jeans set", they expect the bundle. If they search "levi 501", they expect the jeans, not a bundle that happens to contain them.

**The controlled exception:** Per-merchandising-rule boost. The merchandiser can add `bundle_components_s:levi-501` as a boost query (not a filter) on the bundle document. The bundle appears AFTER the direct component match. Do this through the existing rules engine, not through default indexing.

### c. Availability without reindexing on every inventory tick

**Never reindex the bundle on component stock change.**

**The mechanism:** Index the bundle with `bundle_availability_s` = `CHILDREN_MUST_BE_AVAILABLE`. Store `bundle_component_ids` as a field.

At query time:

1. Retrieve bundle documents.
2. For each bundle, look up component availability from your **availability cache** (Redis or in-memory, updated asynchronously from Postgres on stock events — you already have the `Signals` table's 30-day views, so you have the infra pattern).
3. Apply availability as a **post-retrieval filter**: if the component availability makes the bundle unavailable, drop it.

**The critical detail:** Do NOT filter out-of-stock bundles in Solr. Solr's index is a snapshot. Filters on availability must be **application-layer**, operating on the top 100 results, not index-time.

**The reindex-only-on-price-change rule:** Reindex the bundle doc when the bundle *price* changes, when a component is ADDED or REMOVED from the bundle, or when the bundle's own effective dates change. Reindex the bundle group on component stock change only if the merchandiser config says "hide bundle if any component out of stock" AND you cannot tolerate a lag of 2 minutes. For most cases, 2-minute lag is fine.

**The cost math:** Component stock changes happen hourly per SKU in B2C, per minute in B2B OMS. If you reindex a bundle for every component inventory tick, a bundle with 4 components gets 4x the reindex traffic. That's the failure mode to avoid.

### d. Bundle pricing

**Where it lives:** In the bundle document itself, NOT computed from components at query time.

**New fields on bundle docs:**
- `bundle_price_f` — the actual selling price (after bundle-specific discount).
- `bundle_list_price_f` — sum of components' list prices (for display of "savings").
- `bundle_price_grp_f_{price_group}` — per price group, same as regular products.

**Never decompose at query time.** If the bundle is $49.99 and components sum to $79.99, show $49.99. Store the actual, not the sum. The only computation at query time is the **display "You save $30.00"**, which is read from the doc, not computed.

### e. Preventing bundle + components in same page

**The mechanism:** In the **navigate stage** (stage 8), after retrieval but before presentation, deduplicate:

- If a bundle appears in a result set, suppress any component that is in `bundle_component_ids` of that bundle, *unless* the component matches the query significantly better (rank < 5) AND the merchandiser rule says "show both".

**Indexing support:** Index `bundle_component_ids` as `string` multivalued. At retrieve time, add `fq=-bundle_component_ids:[* TO *]` for the initial query, and separately query for bundles. Merge in the navigate stage.

**The merchandiser override:** Add the "suppress_components_when_bundle_present" toggle to the rules workbench. Default ON. Merchandisers can turn it off per query when they want to surface both.

---

## 7.3 MULTI-TIER / CUSTOMER-SPECIFIC PRICING

### a. Correct field design for N price groups, N can be hundreds (B2B contracts)

**The answer: do NOT index a field per contract.** You'd hit Solr's field limits at ~1000 fields core-wide. Index per price group class, not per contract.

**The model change:** Price groups (tiers) are not customer IDs. They're classes: `"retail"`, `"wholesale"`, `"distributor"`, `"contract_A"`, `"contract_B"`. In B2B, hundreds of contracts exist, but they map to a small number of *price classes* — say 10-20.

**Indexed fields:**

```xml
<dynamicField name="price_grp_f_*" type="pfloat" indexed="true" stored="false" docValues="true"/>
<field name="price_tier_s" type="string" indexed="true" stored="true"/>
```

- `price_grp_f_distributor` = 42.50 (indexed=true, docValues=true)
- `price_tier_s` = "distributor" (the tier the requesting customer belongs to)

**The entitlement filter is the price tier.** Document-level: `fq=price_tier_s:distributor` AND `fq=entitlement_tokens:distributor`. The entitlement token gates *visibility* of the doc; the price tier field gates the *price shown*.

**What if price groups differ per contract within a tier?** Then you index a **price override doc** for that contract, not the product doc. `product_id + contract_id` with a single price field. The app merges these overrides after retrieval.

### b. Price RANGE FILTER and PRICE FACETS correct per customer tier

**The filter:** Add `fq=price_grp_f_distributor:[10 TO 50]` at query time. This works because you indexed `indexed=true` (which you didn't do — you set `indexed=false` for `price_grp_f_*`; that's the bug to fix).

**The facets:** The price facet is a **range facet** on the same field:

```
&facet=true
&facet.range=price_grp_f_distributor
&facet.range.start=0
&facet.range.end=500
&facet.range.gap=25
```

The customer's tier determines which field you facet on. Tier="wholesale" → facet on `price_grp_f_wholesale`. This is one field per tier, not per contract. Total field count is bounded by number of tiers (10-20), not contracts (hundreds).

**The guarantee:** If a customer from tier "retail" sends a filter on `price_grp_f_wholesale`, the application layer MUST NOT pass it through. Apply a whitelist on which price fields the requesting tier can filter on. The entitlement token is the gate.

### c. Guarantee customer never sees another tier's price

**Mechanism:** The `docValues=true` fields `price_grp_f_wholesale` etc. are **not stored**. They are used ONLY for filtering and sorting. The price shown in the result comes from `display_min_s` (which you already emit), and you **rebuild** that display payload per customer tier at query time:

1. Parse the JWT / API key → get `entitlement_tokens` + `price_tier`.
2. In the retrieve stage, apply `fq=entitlement_tokens:<token>`.
3. In the present stage, fetch prices from Postgres for the top N results (N = page size), using the tier's price lookup.

The reason you fetch from Postgres is that price is **business data**, not search data. Searching and sorting on price in Solr is fine; displaying the authoritative price must come from the source of truth. You already have Postgres as source of truth — exploit it.

**The extra round trip cost:** One batch query to Postgres for 50 product IDs. 5ms. You can't avoid it, and you shouldn't — it's the only correct way to show the customer the exact price they'll pay.

**The leak you must prevent:** If you have a `price_grp_f_wholesale` field indexed with docValues, a crafted `sort=price_grp_f_wholesale asc` from a retail customer reveals the wholesale price ordering. **Check the sort parameters** and reject sorts on price fields not in the requesting tier's whitelist. This is a security control, not a performance feature.

### d. Price as a RANKING signal, tier-dependent

**The problem:** Boost on "cheapest first" or "margin-maximizing" needs a score that depends on who's asking.

**The solution:** Do NOT put price in the Solr `boost` function. Solr's boost is query-static. You can't condition it on the requesting tier without injecting a second query parameter per tier — which leaks pricing.

**The architecture:** Move price-aware ranking to the **rerank stage** (stage 7 in your pipeline). This is after retrieval, where you have the full result set with prices fetched from Postgres. Apply a business rule engine:

- Rank by `(query_relevance * 0.7) + (price_competitiveness * 0.3)` where price_competitiveness is computed relative to the tier's price list.
- Apply margin floor: exclude results below a threshold if the merchandiser says so.

**Why not in Solr:** You'd need a custom value source that reads a per-request price map — possible but fragile, and you'd burn CPU on every query. The application layer already has the prices from Postgres. Reuse them.

### e. When does it stop being a search problem?

**The threshold:** When the number of DISTINCT price lists (tiers × contracts) exceeds the number of Solr cores you're willing to shard, AND the per-query computation requires looking up price at request time.

**The concrete mathematics:**
- Solr can handle ~1000 fields per core.
- A "distributor" tier with 50 price groups uses 50 price fields.
- 20 tiers × 50 price groups = 1000 fields. You've hit Solr's field limit.
- Each price query stage lookup (retrieve + filter + sort) on 1000 fields = same order as 1000-field docValues scan: ~0.1ms per row × 500 rows = 50ms. That's your budget.

**The tipping point:** At >50 tiers OR >200 price fields, stop indexing per-tier prices. Switch to a **post-retrieval pricing service**:

1. Run retrieval WITHOUT price filter (only the query and entitlement filter).
2. Fetch the top N=200 results' prices from the pricing service (Postgres or in-memory cache keyed by contract_id).
3. Apply the price range filter and price sort in the application layer.
4. Rerank if needed.

**Latency math:**
- Solr query: 15ms.
- Postgres batch price lookup for 200 IDs: 10ms.
- Application filter + sort on 200 rows: 1ms.
- Total: 26ms. Well within a 50ms budget.

**The threshold:** When the price field count exceeds **50 fields**, switch to the post-retrieval model. That's the point where Solr's docValues scan cost (O(N) per field × number of fields) exceeds a single Postgres batch lookup.

---

## 7.4 THE OTHER 1000 — EXHAUSTIVE ENUMERATION

### Product Modelling

1. **Multi-SKU products** (same product, different pack sizes): One product ID, multiple SKUs, different prices and stock each. Hard because display and stock must be per-SKU but search must be per-product.
2. **Bundles as sellable + bundles as view-only** ("we sell the bundle" vs "here's a set you can build yourself"): The former is a product; the latter is a merchandising display. Incompatible intent.
3. **BOGO / buy-one-get-one** as a product or a promotion: If indexed as product, its price is weird and its stock is usually 0. If indexed as promotion, it disappears from search.
4. **Pre-orders** (buy now, ship later): Availability is neither IN_STOCK nor OUT_OF_STOCK. Lead time must be searchable.
5. **Back-orders**: Same as pre-orders but for stock-rotating items. Availability and lead time change dynamically.
6. **Discontinued products with archival access**: Should not appear in search, but must be found via deep link.
7. **Product families with master + variants** but variants have wildly different prices (e.g., laptop config): One doc or many? Facets on price break if the family span is too wide.
8. **Merchandised "looks"** (complete outfit as a searchable unit): A product, a bundle, or a content page? Existing metadata doesn't fit any.
9. **Customizable products** (engraving, monogramming): Price varies by customization; availability is "build-to-order". Needs distinct availability handling.
10. **Composable products** (pick a base + modules): Not a bundle (components aren't sellable alone). The configurator is a separate system. Search must bridge both.
11. **Recurring-subscription products** (consumables with subscription pricing): Price is not a list price at all. Need a price mode beyond "list vs sale".
12. **Digital products** (licenses, downloads): No physical stock, but activation limits and license regen dates.
13. **Equipment with installation / service required**: Price is not the product; service contract is. Must surface service terms.
14. **Bundle kits sold as parts (exploded view)**: The same physical product is sold alone AND as part of a kit. Must deduplicate in search.
15. **Configurator-generated products** (e.g., "custom PC"): The product exists only when the user configures it. Cannot be a static doc.

### Pricing

16. **Multi-currency pricing** with exchange rate snapshots: Euro price changes when the exchange rate changes. Historical prices are exact, current display is approximate.
17. **Price per unit** (e.g., per 100g): The price for the display is different from the search-sortable price.
18. **Price with and without VAT**: B2C shows VAT-inclusive; B2B shows VAT-exclusive. Same product, same field, two displays.
19. **Contract prices** (B2B negotiated rates): Cannot be displayed to any other customer. Must be invisible in sort/filter results.
20. **Price floors / ceilings** (retailer profit margin enforcement): A price field that can be adjusted by a rule after query time.
21. **Dynamic pricing** (competitor-based or demand-based): Price changes every few minutes. Search latency cannot exceed price refresh rate.
22. **Subscription vs one-time pricing**: Same product, two price paths. Which price shows? Which sort applies?
23. **Price rounding rules** (e.g., ".99" endings): Display rounding must not break sort or facet ranges.
24. **Price thresholds that trigger free shipping / discounts**: The "effective price" after threshold is what shoppers compare, not the list price.
25. **Historical price comparisons** ("was $100, now $75"): Needs a historical price field that must not become the anchored price in perpetual sales.

### Availability

26. **Availability by store / warehouse location**: "In stock at the store near you" vs "available online". Needs a geo-dimension on availability.
27. **Availability by channel** (web vs store vs catalog vs phone): A product may be web-buyable but not store-buyable. Filtering on channel is not the same as on stock.
28. **Inventory projection** (in stock today, but 3-day lead time): Availability is a *date*, not a boolean.
29. **Multi-location inventory with order routing**: The "available" count depends on the customer's ship-to zip. Needs a routing service at query time.
30. **Inventory allocated vs available**: Reserved stock for open orders must subtract from the available count, but not from the physical count.
31. **Kit components stock**: A kit is buyable only when ALL components have stock. Availability is a conjunction, not a single field.
32. **Pre-order availability windows** (open pre-order, closes on date): Availability is time-bounded. A product is "available" only during the pre-order window.
33. **Limited / time-boxed stock** ("only 5 left"): Needs a countdown that changes the displayed urgency and possibly ranks urgency higher.
34. **Supplier drop-ship items** (seller ships, not retailer): Availability is "supplier has stock", tracked in a different system.
35. **Returned / refurbished / open-box inventory**: Same product, different condition, different price, different warranty. Must search as separate but grouped items.

### Taxonomy

36. **Multiple category hierarchies** (browse tree vs basket analysis vs SEO): One product, many trees. Which tree drives search?
37. **Category attributes** inherited from parent (e.g., "shoes" has "size" attribute): Every child product inherits, but some categories don't have the attribute. Schema must support inheritance without per-product reindexing.
38. **Category-mandatory attributes** (all products in "Electronics" must have "wattage"): Enforcement at index time, not just schema.
39. **Virtual categories** (computed from attributes, e.g., "items on sale"): Not a real tree node. Facets drive it.
40. **Cross-category links** (a "gifts for her" category pointing to products in multiple categories): The product has multiple category paths but only one primary.
41. **Category renames / moves**: Renaming a node propagates to all children. You can't keep the old name in the index.
42. **Closure table maintenance** (category ancestor-descendant chains): Index-time category paths need to reflect moves, not just current state.
43. **Category-specific facet config** (color facet in "Apparel" but not in "Electronics"): The same attribute means different things in different categories. Facet configuration must be category-scoped.
44. **Taxonomy-localized names** (French category names): Category display names are separate from category IDs. Search text must match the localized name.
45. **Walk-in categories vs browse categories** (online storefront vs in-store signage): Same products, different placements.

### Content

46. **Long-form product descriptions** (rich HTML, videos, manuals): Indexed for search but must not affect ranking score with irrelevant junk.
47. **Multimedia search** (image, video, audio descriptions): Text extraction of captions, alt text, and file names. Not all products have descriptions.
48. **User-generated content** (reviews, FAQs, Q&A): Should a product rank on its review text? Yes, in some queries. Noise in others.
49. **Editorial descriptions** (blog posts linking to products): "This skirt works with that blouse" — search must connect editorial to products.
50. **Weighting of marketing copy vs technical specs**: A query for "waterproof" should match "IPX6 rated" in specs, not "waterproof fabric" in the marketing blurb.
51. **Price and promotion copy** on the product page: "Free shipping on orders over $50" — that text must not affect product ranking.
52. **Bullet-point features** (short specs): These are searchable AND facetable. Which field(s) do both?
53. **Non-product content** (stores, service centers, lookbooks): Must appear in site search but NOT in product search. A separate namespace.
54. **Language-specific content versions** with different lengths: The French description is shorter than the English one. Indexing both inflates the French doc's term count.
55. **Image alt text**: Searchable for accessibility and sometimes for SEO. But wrong alt text (generic "product image") pollutes the index.

### Internationalisation

56. **Multi-language with language-specific synonyms**: Synonym maps are per-language. Loading one is expensive; loading twenty is maddening to maintain.
57. **Language detection at query time**: If the user queries in English but the catalog is French, what do you do? Resort to machine translation, or maybe just synonyms?
58. **Mixed-language catalogs** (a US site showing 10% Spanish content): The default language field must be per-doc, not per-core.
59. **Country-specific price and availability** in a single catalog: "Available in the US, not in Canada" needs a country filter, not a separate core.
60. **Currency conversions that are correct at query time**: Prices are stored in EUR, but the user is browsing in USD. Converting at query time is fine if rates are cached with a TTL.
61. **RTL languages** (Arabic, Hebrew): Facet and sort ordering reverse. Indexing is fine; presentation is not.
62. **Locale-specific number formatting** (1.000,00 vs 1,000.00): Parsing filters like "under $1,000" must respect locale-specific number format.
63. **Transliteration for non-Latin scripts** (Cyrillic product names): The doc has the Cyrillic title; the user types in Latin. A transliterated searchable field is required.
64. **Phonetic matching** for names (Ex: "Johan" vs "Johann"): The catalog has the official spelling; the query has a variant.
65. **Fallback language content** (if French description is missing, use English): Index a "fallback title" field that only triggers when the primary is absent.

### B2B

66. **Customer-specific pricing as described above**: Already enumerated.
67. **Quote / request-for-quote flow (RFQ)**: A product may be buyable only via 'Request Quote'. The product is searchable, but the add-to-cart converts to a quote.
68. **B2B bulk pricing with quantity breaks**: Price depends on quantity in the quote, not just who's asking. Index price breaks as a matrix.
69. **Unit-of-measure variance** (per each vs per case vs per pallet): Price and availability are per-UOM. Search must merge them.
70. **B2B entitlements** (contract, account, user role): More than a token — a whole authorization matrix. The document filters AND the query-time price selection depend on it.
71. **Quick reorder / shop-again lists**: Often a merchandising feature, but the products referenced need special ranking when entered.
72. **Customers' own product IDs (vendor SKU)**: The B2B buyer searches by THEIR catalog number. Need a synonym mapping from customer-provided IDs to your internal IDs.
73. **Multi-entity catalogs** (each business unit has its own catalog): Same product, different catalogs, different prices. Entity dimension is a document-level filter.
74. **Order history-driven personalization**: "You bought X before — buy it again" re-ranking requires order history as a query-time signal.
75. **B2B terms of payment / credit checks at browse time**: Not possible to index. Must come from a credit-approval service after the query.

### Marketplace / Multi-Vendor

76. **Multi-vendor pricing and availability**: Same product, multiple sellers, different price and stock. Search must either deduplicate (show cheapest seller) or list all (show all sellers).
77. **Seller ratings and seller trust score**: Should the buyer's trust in the seller affect product ranking? It should, but it's often noisy.
78. **Seller-specific fulfillment (fast shipping vs standard)**: Speed of delivery is a ranking signal but only if the seller inventory is local to the buyer.
79. **Seller promotions** (buy from seller A and get 10% off): The price you see is the promoted price. Sort on the actual price, not the racked list.
80. **Global marketplace with cross-border taxation**: Price shown depends on ship-to country. Same field, different values per customer.
81. **Marketplace with commission-based ranking (sponsored products)**: "Boost" is paid. Merchandising and paid placement must interoperate without confusing the merchandiser.
82. **Multiple sellers of the same SKU with different return policies**: Goods are identical, risk is different. Which is the "same product"? This breaks the dedup assumption.
83. **Seller-specific SKU references**: The buyer's catalog might say "vendor 23 item 456" but the platform has its own SKU. Mapping must be at query time.
84. **Marketplace moderation** (a bad seller's products must disappear instantly): An urgent purge that must not reindex the entire catalog.

### Regulatory

85. **Product recalls / safety warnings**: A product that is recalled must be removed from search immediately. Legal mandate, not merchandising preference.
86. **Age-restricted products** (alcohol, tobacco, weapons): The browse page must be gated by legal age. Search result suppression must be mandatory, not optional.
87. **Medical and pharmaceutical products** (prescription-only over-the-counter split): Prescription drugs cannot be in search at all. The override to search must be institutionally controlled.
88. **Controlled substances (OTC to prescription)**: The OTC version is searchable; the prescription version is not. A single product doc with a prescription flag inverts visibility.
89. **Product-specific regulations by country** (CE, FCC, RoHS compliance): The product is only sellable in countries where it's compliant. A compliance matrix gate must be per-country at query time.
90. **Data protection (GDPR / CCPA) on personal data**: The search index must not contain personal data, but the display requires it. The separation of index and display is a compliance boundary.
91. **Accessibility requirements for the merchandiser workbench**: Not an index problem, but a UX problem that blockers often stall migration on.
92. **CFIUS / export control** (EAR restrictions): The product doc must be suppressed for certain customer segments, a more severe form of entitlement.
93. **Product recalls and effective-dated labels**: A label that says "recalled on 2023-05-01" changes the product's allowed channels. Temporal logic is needed.
94. **Consumer protection on "was / now" pricing** (false discount laws): History of price anchors must be stored and queryable but not manipulated.

### Temporal

95. **Seasonal availability** (Christmas products, summer items): The product is only valid for a date window for the season, but the product ID is permanent.
96. **Effective-dated prices** (price valid from 1-March to 15-March): The current price is a point-in-time value. A price history is needed for audit.
97. **Contract renewal or effective-dated content** (a new description goes live tomorrow): The doc must be read-only for the old version and the new version at the same time.
98. **Scheduled product launches** (the page goes live at midnight): The Solr doc must be "not present" until the scheduled time. Solr doesn't natively handle time-based visibility; you must add a `publish_date` filter.
99. **Time-limited promotions** ("sale ends Sunday") that must change rank as the deadline approaches: A rank decay function that depends on `now` — how do you express that in Solr without rebuilding the index?
100. **Time-variant facet counts**: A facet that shows "12 items on sale" at 10:00 AM but "0 items on sale" at 11:00 AM. Facet counts are computed from the index snapshot, not from live promotions.
101. **Historical data for analytics** (PDFs of old catalogs): Not a search problem, but the migration tool must preserve old query output for compliance.

### Operational

102. **Near-real-time inventory updates** (OMS updates at 10Hz): Index updates lag by seconds. Buyability must not be taken from the index; it must be checked at order time.
103. **Full catalog rebuild vs incremental sync**: The blue/green model is right, but you must solve the **delta** use case without a full reindex every time a price changes.
104. **Index consistency with Postgres** (eventual vs strong): If Postgres is the source of truth and Solr is disposable, you can afford a dirty index for a few seconds. Define the SLA.
105. **Schema migration on the fly** (adding a new attribute field without reindexing the whole core): Solr 10 allows dynamic fields, but adding a new named field to the schema requires a core reload. Plan for that.
106. **Backup / restore of a Solr core**: A 50GB core backup may take minutes. What does the customer do if the primary fails before the backup completes?
107. **Multi-tenant isolation in Solr** (a noisy tenant's query must not slow others): Shared cores are fine if you carefully design `cache` and `warming` strategies; a misconfigured cache can kill a tenant.
108. **Security on the Solr API**: Direct Solr access must be firewalled or protected by client-side ACLs. A single misconfigured endpoint is a data leak.
109. **Monitoring**: You cannot know what "good" looks like without measuring nDCG@10 on a rolling basis against the human judgement set. Build that now.
110. **Audit trails** (who changed which merchandising rule?): Merchandisers need to see history to troubleshoot. That's not an index problem, but it's a critical product feature.

---

## 7.5 THE REAL GAPS — WHERE THE ESTABLISHED PLAYERS FAIL

| Product | What they do well | Where they fail |
|---|---|---|
| **Endeca** | Best-in-class faceted navigation, robust rules engine, deep merchandise workbench. | Zero multi-tenant support, no vectors, no relevance tuning beyond handcrafted rules, no blue/green rebuild, no machine learning. The product is garbage on three of the four key axes a replacement wants: ranking quality, schema flexibility, and cloud-native ops. |
| **Algolia** (SaaS) | Insanely fast, easy to try, great typo tolerance. | **No true multi-tenant** (you pay per index), **no real price-tier support** (each price group is an index), **no Postgres source-of-truth sync tooling**. The moment you have >5 price groups or >100B2B contracts, you're indexing N× the documents. Their "replicas" are not a substitute for per-tenant pricing. |
| **Coveo** (SaaS) | ML rank improvements, decent rules. | **No blue/green index swap** (you pay for a full core rebuild), **no atomic docValues update** (their index is not as flexible), **no true Postgres-first sync** (their crawlers and push API are awkward). The Coveo "custom fields" model is verbose and hard to map from a CPD. They are weak at per-customer price visibility. |
| **Constructor** (SaaS) | Strong merchandising, good facet technology, ML-assisted ranking. | **No multi-tenant**, **no per-tenant Solr-like core control**, **no true variant matrix support**. Their focus is B2C fashion, where the variant matrix is a GUI convenience, not a data model. They don't do B2B contract pricing well. Their migration from Endeca is a manual export/import, not a schema-driven contract. |
| **Bloomreach** (SaaS) | Good content + commerce hybrid, decent ML. | **Expensive**, **opaque relevance model**, **no on-prem option**. The customer's ability to prove "ranks as well as Endeca" is weak because the app doesn't expose query-dependent run-time scores. No blue/green verify. |
| **Lucidworks Fusion** (self-hosted) | Has Solr underneath, so schema flexibility is real. | **Complexity**: the UI layer is over-engineered, and the "AI" features (document enrichment, spell) often require custom ML to be practical. Multi-tenant support in Lucidworks is effectively a namespace, not a true isolation model. No per-tenant pricing. |
| **Elastic/OpenSearch** | Great developer ecosystem, vectors, performance. | **No native variant matrix**, **no query-time collapse** (Elastic's collapse doesn't give you ngroups or expand well), **no merchandise workbench at all** — you build the GUI yourself. The "commerce" add-ons (e.g., Elastic Commerce) are maps of the gap, not solutions. |
| **Klevu** (SaaS) | Decent for B2C fashion, good facet UI. | **No on-prem**, **no true multi-tenant**, **no B2B contract pricing**, **no variant matrix**. Their "smart facets" are heuristic, not schema-driven. The migration story from Endeca is a services engagement, not a product. |
| **Unbxd** (SaaS) | Good merchandising workbench, decent performance. | **No Docker/on-prem**, **no vector search** (only BM25), **no variant matrix**, **no per-tenant core**. Their "rules" are static — no scheduled rules, no A/B tests. They are a good "do the same as before" product, but they don't move customer ranking quality forward. |

### The gap that makes Anvi the differentiated player

**No incumbent can do the following four simultaneously:**

1. **Postgres as source of truth with a disposable Solr projection** — the ability to do blue/green with verify-before-alias-swap is an architectural guarantee, not a feature. Only Lucidworks/Fusion even attempts it, and its complexity kills it.

2. **True variant matrix with per-customer availability and pricing in a single query** — none of them index a variant matrix document type. They all use either `group_by` or a workaround that collapses after retrieval, losing the swatch/availability precision.

3. **Multi-tenant with true core-level control** — the SaaS players all namespace within one core; the self-hosted players all use a single core on one schema. Anvi is designed from day one with `tenant_id` in every field and the ability to shard per tenant.

4. **Per-request post-retrieval pricing service integration** — because Solr is disposable, Anvi can fetch exact prices from the pricing service at query time and merge them into the response. The incumbents all try to solve price in the index, which is wrong.

**The unsolved pain that Anvi can own: B2B multi-tier pricing + variant rollup in a single unified schema.**

- B2B (wholesale, distributor, contractual) is a a $500B+ commerce space.
- Every SaaS player is built B2C-first. When BTB asks for "per-contract prices that must not leak," they all stumble.
- The migration pain is acute: Endeca on-prem is exactly how big B2B retailers run. Anvi's model matches that operational reality.

---

## 7.6 TOP 8 — PRIORITIZED FOR ANVI

Ranking by **(customer pain × incumbent weakness) / build cost** on a 1..5 scale, multiplied to a "build now" score.

| Rank | Feature | Pain | Incumbent weakness | Build cost | Score | Why now |
|---|---|---|---|---|---|---|
| 1 | **Variant rollup with grouped results and swatch count** | 5 | 5 | 3 | 8.3 | Every B2C retailer migrating from Endeca has this. Incumbents handle it badly. Solr 10 makes it buildable. |
| 2 | **Per-customer price visibility with post-retrieval pricing service** | 5 | 5 | 3 | 8.3 | B2B differentiator. No incumbent does this. The architecture (Postgres + app-layer) makes it natural. |
| 3 | **Blue/green index with verify-before-alias-swap** (if not already in roadmap) | 4 | 4 | 4 | 4.0 | Critical for migration trust. Build once, own the migration narrative. |
| 4 | **Resolve the collapsed/elevated conflict** (pinned variant → parent group) | 3 | 4 | 2 | 6.0 | Solr 10 gap. Must solve for variant rollup to be trustworthy. |
| 5 | **Category-scoped attribute facets** (same faceted attribute, different behavior per category) | 4 | 3 | 4 | 3.0 | Incumbents do this poorly; it's a high-cost feature, but essential for long-term faceting credibility. |
| 6 | **Bundle rollup + suppression** | 3 | 3 | 3 | 3.0 | Bundles are common but not as revenue-critical as variants. Build after variant. |
| 7 | **Typeahead / autocomplete endpoint** | 4 | 4 | 5 | 1.6 | Incumbents are excellent at this. The gap is not the product; it's the OPEX. Skip. |
| 8 | **Image vector search** | 2 | 3 | 5 | 1.2 | No incumbent has it, but UX for image search is still niche. Skip until landing page search is solved. |

### The traps — look valuable, are not

- **Typeahead**: Algolia, Coveo, Klevu nail this. Don't rebuild. If you must, use Solr's built-in Suggester or `terms` component. Cheap to build, but it won't win you the migration.
- **Image vector search**: High build cost, low conversion value. Not proven in commerce search. Spin it as a "later" feature.
- **Personalization / learning-to-rank**: Cox and others failed because they assumed ranking data is available. Your customers have a human-judgement set — but until you have 50k+ queries per day, LTR is noise. Skip until scale.
- **SEO URL resolution**: Cheap to build but carton-copy of what Endeca did. Not a differentiator.

### Where your architecture gives you the advantage you should exploit

1. **Postgres as source of truth** → You can store the **merchandiser’s rule history** and **A/B test results** in Postgres, which no incumbent does because they don’t have a transactional source of truth. Create a "rule diff" view in the workbench. That’s a migration-proof differentiator.

2. **Solr as disposable projection** → Blue/green with **verify-before-aliased-swap** is a *hard guarantee* you can make to a migration customer. No SaaS player can do this. Make it part of the migration package.

3. **Application-layer fusion** → You can switch retrieval algorithms per tenant (pure lexical, pure vector, hybrid, cross-encoder) without touching the Solr schema. Incumbents cannot do that without rebuilding the core.

4. **Entitlement tokens** → Use the same token model for **price tiers** and **availability groups**. One mechanism, two problems solved. Don’t reinvent the wheel.

5. **Merchandiser workbench with resolution inspector** → If you add a **"why did I get this result?"** debug view that shows the contribution of each stage (parse → synonyms → … → present), you are solving the #1 migration complaint: "We can’t prove the replacement ranks as well." That’s a **trust feature**, not a bells-and-whistles feature.

---

## IMPLEMENTATION PRIORITIES FOR THE NEXT 8 WEEKS

### Week 1–2: Variant matrix document + rollup query

- Add `VARIANT_MATRIX` record type to the CPD.
- Build the variant matrix indexing pipeline (from PostgreSQL, one row per variant, flatten to `variant_combinations` array).
- Add `variant_axis_s` and `variant_axis_value_s` to the Solr schema.
- Implement the **grouped rollup query** with `group=true, group.field=rollup_key, group.facet=true`.
- Implement the **nested facet** for swatch counts with `{!collapse}` + nested object.

### Week 3–4: Price-tier awareness + post-retrieval price lookup

- Add `price_tier_s` to the schema (current field is `price_grp_f_*` — change to `indexed=true`).
- Write the price-tier lookup in the application layer: given `entitlement_tokens`, select the correct price field.
- Implement the **non-stored price display** post-retrieval (fetch from Postgres, merge into `display_min_s`).
- Add the **sort/filter whitelist check** to prevent price leaks.

### Week 5–6: Resolve collapse/elevation conflict

- Verify in Solr 10 test harness: `{!collapse}` + `forceElevation=true` on the same query. Document the limitation.
- Implement the **parent-elevation** workaround: translate pinned variant → pinned rollup_key.

### Week 7–8: Blue/green migration flow + verify-before-swap

- Implement the **alias swap** logic in the migration service.
- Add the **verify** step: compare top-100 results for a sample query set between old and new core, using the human judgement set.

---

## FINAL WORD

The three product owner problems — variants, bundles, multi-tier pricing — are **not three problems. They are one problem**: the commerce search platform must treat **products as dynamic bundles of variant, availability, price, and merchandising attributes** that are only knowable at query time.

Your architecture is already the right one. Postgres is the source of truth; Solr is a disposable projection optimized for ranking. The hard parts are:

1. **The variant matrix** must be a first-class indexed type, not a workaround.
2. **Availability and price** must be handled post-retrieval via the pricing service, not precomputed in the index.
3. **Merchandising trust** comes from the verify-before-alias-swap guarantee and the resolution inspector, not from a better ranking formula.

Build the variant matrix first. It is the highest-pain, most-undifferentiated problem in the B2C and B2B migration space. Then layer price-tier. Then win the migration narrative with the trust features.

Go build.
