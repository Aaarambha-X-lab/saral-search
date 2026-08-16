# The attribute schema — every field, categorised, with its index policy

Every attribute we need, grouped and sub-grouped, with the four decisions each
one requires. This is the review artefact; the Solr schema and the mapping get
generated from it, not hand-written.

**Policy columns.** `I` indexed (filterable/searchable) · `S` stored
(retrievable) · `D` docValues (sort/facet/**in-place update**).

🔴 **The constraint that shapes everything:** a field cannot be both
`indexed=true` and in-place updatable. In-place requires `I=n S=n D=y`. Any
attribute that must be BOTH filterable and updated at high frequency has to be
split into two fields — one for each job.

🔴 **A second constraint, and the one that has already cost us.** A field that
is `indexed=true` with neither `stored` nor `docValues` **cannot survive an
atomic update**. Solr rebuilds the document from the index, cannot read that
field back, and drops it — silently. In the deployed schema that is exactly
four: `title_es`, `brand_text`, `attr_t_*` and `exclude_from_search_b`. The last
is the dangerous one: losing it un-hides a product a merchandiser deliberately
excluded. `SolrAdapter.patch()` now refuses to be the cause, but the constraint
is a property of the schema, not of our client.

⚠️ **`I·S·D` here means the EFFECTIVE flags** — the field's own setting where it
has one, otherwise its fieldType's. Solr inherits field properties from the
fieldType, and `<fieldType name="string">` in this schema sets
`docValues="true"`, so reading `/schema/fields` alone reports `docValues=no` for
every string and point field. That is where an earlier version of this table got
`tenant_id … y·y·n` — which then went into a consult brief and came back as
"the partition key is a memory bomb", against a field that was never broken.
Three more rows were wrong the same way: `pos_i_{cat}` was recorded `n·n·y` and
a consult called the `n` "an accident"; `text_vector` and `image_vector` were
recorded `y·n·n`, contradicting the schema's own comment that vectors **must**
be stored or atomic updates destroy them.

**Never hand-edit this column.** Regenerate it — the snippet is in
`docs/superpowers/plans/2026-08-15-indexing-truth-and-write-path-safety.md`,
Task 6 — and `docs/CAPABILITIES.md` is the generated record of what the index
actually holds today.

**Lane.** `A` catalogue (full projection) · `B` fast (atomic update) ·
`C` relations (dependency-driven) · `—` not indexed.

**Role.** `srch` searchable · `fac` facet · `flt` filter · `srt` sort ·
`disp` display only · `var` variant axis · `HARD` non-overridable filter.

---

## 1 · IDENTITY

### 1.1 Primary keys
| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| sku | Sellable unit code | string | `sku` | y·y·y | A | flt disp |
| product_id | Groups variants | string | `product_id` | y·y·y | A | flt |
| variant_id | One variant | string | `variant_id` | y·y·y | A | flt |
| parent_id | 🆕 Parent for variants/bundles | string | `parent_id` | y·y·n | A | flt |
| rollup_key | **Which axis collapses** | string | `rollup_key` | y·y·y | A | rollup |
| dedup_key | 🆕 SERP dedupe key | string | `dedup_key` | y·n·y | A | flt |

### 1.2 Trade identifiers
| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| gtin / ean / upc | Global trade number | string | `gtin` | y·y·y | A | srch flt |
| mpn | Manufacturer part number | string | `mpn` | y·y·y | A | **srch** flt |
| isbn | Books | string | `isbn` | y·y·n | A | srch flt |
| asin | Marketplace | string | `asin` | y·y·n | A | flt |
| supplier_sku | Per-supplier code | string | `supplier_sku` | y·y·n | A | flt |
| style_code | 🆕 Apparel style | string | `style_code` | y·y·n | A | flt |
| legacy_id | Migration trace | string | `legacy_id` | y·y·n | A | disp |

> **`mpn` must be searchable, not just filterable.** In industrial B2B the query
> *is* the part number. This is the single biggest exact-match requirement.

### 1.3 Brand
| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| brand | Brand name | string | `brand_exact` | y·y·y | A | srch fac flt |
| brand_normalised | 🆕 Canonical form | string | `brand_norm` | y·n·y | A | fac |
| manufacturer | May differ from brand | string | `manufacturer` | y·y·n | A | fac flt |

---

## 2 · SCOPE

| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| tenant_id | 🔴 Isolation boundary | string | `tenant_id` | y·y·y | A | **HARD** |
| site_id | Storefront | string | `site_id` | y·y·y | A | HARD |
| catalog_id | Catalogue | string | `catalog_id` | y·y·y | A | flt |
| locale | en-US / es-US | string | `locale` | y·y·n | A | flt |
| channel | web / app / store | string | `channel` | y·y·y | A | flt |
| market | Country | string | `market` | y·y·y | A | flt |
| currency | 🆕 ISO code | string | `currency` | y·y·n | A | flt |
| effective_from / to | Visibility window | date | `effective_*` | y·y·y | A | flt |

---

## 3 · CONTENT (locale-suffixed: `_en`, `_es`)

### 3.1 Searchable text
| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| title | Primary name | text | `title_{loc}` | y·y·n | A | **srch ^10** |
| subtitle | 🆕 Secondary | text | `subtitle_{loc}` | y·n·n | A | srch ^3 |
| short_description | Summary | text | `short_desc_{loc}` | y·y·n | A | srch ^2 |
| long_description | Full copy | text | `long_desc_{loc}` | y·n·n | A | srch ^1 |
| features | Bullets | text[] | `features_{loc}` | y·n·n | A | srch ^2 |
| keywords | Merchandiser terms | text[] | `keywords_{loc}` | y·n·n | A | **srch ^5** |
| review_text | 🆕 Customer words | text | `review_text_{loc}` | y·n·n | A | srch ^1 |

> `keywords` boosted above description on purpose: it is the merchandiser's
> deliberate synonym channel, and it is how "we call it a hob, they search for
> cooktop" gets fixed without a reindex of anyone's copy.

### 3.2 Display-only text
| Attribute | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|
| marketing_copy · care_instructions · warranty_text · spec_sheet · size_guide · faq | text | *(not indexed — served from Postgres)* | —·—·— | — | disp |

---

## 4 · TAXONOMY

| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| primary_category | Main placement | string | `primary_category` | y·y·y | A | fac flt |
| category_paths | All placements | string[] | `category_paths` | y·y·y | A | **fac hier** |
| product_type | 🆕 **Drives attribute policy** | string | `product_type` | y·y·y | A | fac flt |
| business_type | 🆕 Vertical classification | string | `business_type` | y·n·y | A | flt |
| department · collection · season | Grouping | string | `dept`,`collection`,`season` | y·y·y | A | fac |
| tags | Free tags | string[] | `tags` | y·y·y | A | fac |
| position_in_category | Curated order | int | `pos_i_{cat}` | y·y·y | A | **srt** |
| external_taxonomy | 🆕 Google / UNSPSC | string | `ext_taxonomy` | y·n·n | A | flt |

---

## 5 · PRICING 🔴 our weakest area

### 5.1 Base price — Lane B, updated constantly
| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| list_price | 🔴 **Never dropped** — today it vanishes when a sale price exists | float | `list_price_f` | **y·y·y** | B | flt srt disp |
| sale_price | Current selling price | float | `sale_price_f` | **y·y·y** | B | flt srt disp |
| was_price | 🆕 Legal display (EU/UK) | float | `was_price_f` | n·y·y | B | disp |
| discount_pct | 🆕 Derived | float | `discount_pct_f` | y·n·y | B | **fac flt srt** |
| currency | ISO | string | `currency` | y·y·n | A | flt |

> Both `list_price_f` and `sale_price_f` are `I=y`, so they are **not** in-place
> updatable and a price change costs a document rewrite. That is the correct
> trade: price must be range-filterable, and prices change daily, not per second.
> Stock is the opposite case — see §6.

### 5.2 Tiered price — small N (5-20 tiers)
| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| price_group price | Per tier | float | `price_grp_f_{tier}` | **y**·n·y | B | flt srt |

🔴 **Change from today:** currently `indexed=false`, so price cannot be filtered
for anyone. Must become `indexed=true`.

### 5.3 Contract price — large N (hundreds) 🔴 NOT in the index
| Attribute | Description | Where |
|---|---|---|
| contract_price · contract_id · valid_from/to | Per customer | **Postgres + post-retrieval hydration.** A field per contract does not scale; the index carries tier prices only, and the exact contract price is fetched for the results actually shown |

### 5.4 Quantity and unit pricing 🆕 — blocks B2B industrial
| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| unit_of_measure | each / m / kg / pallet | string | `uom` | y·y·n | A | fac flt disp |
| uom_conversion | To base unit | float | `uom_conv_f` | n·y·y | A | disp |
| price_basis | **per each / per m² / per 100g** | string | `price_basis` | y·y·n | A | disp |
| unit_price | 🆕 Legally required (EU grocery) | float | `unit_price_f` | y·y·y | B | flt srt disp |
| quantity_breaks | Bulk tiers | json | `qty_breaks_s` | n·y·n | B | disp |
| min_order_quantity | MOQ | int | `moq_i` | y·y·y | A | flt |

### 5.5 Financial — internal only
| Attribute | Solr field | I·S·D | Role |
|---|---|---|---|
| cost · margin | `cost_f`, `margin_f` | n·n·y | **srt only, never displayed** |
| msrp · tax_class · tax_rate | `msrp_f`, `tax_class`, `tax_rate_f` | n·y·n | disp |

---

## 6 · AVAILABILITY — the split that makes Lane B possible

| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| quantity_total | 🔴 **The fast-lane truth** | int | `inv_total_i` | **n·n·y** | **B** | srt |
| availability_status | **Derived from quantity in Lane A** | string | `availability_s` | **y·y·y** | **A** | fac flt |
| quantity_by_location | 🆕 Store/warehouse | json | `inv_loc_{id}_i` | n·n·y | B | flt |
| backorderable | Can order when out | bool | `backorderable_b` | y·n·y | A | flt |
| preorder_date · restock_date | Dates | date | `preorder_dt`,`restock_dt` | y·y·y | A | flt disp |
| lead_time_days | Days to ship | int | `lead_time_i` | y·y·y | A | flt srt |
| drop_ship | Supplier ships | bool | `drop_ship_b` | y·n·y | A | flt |

> 🔴 **This split is the whole design.** `inv_total_i` is `n·n·y`, so it is
> in-place updatable and Lane B can write it thousands of times a minute without
> touching the index. `availability_s` is `y·y·y` so it is filterable, and it is
> derived in Lane A. **They are never written in the same update.** Trying to
> have one field do both jobs is what blocks us today.

---

## 7 · LOGISTICS 🆕 entirely absent today

| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| weight | Shipping weight | float | `weight_f` | y·y·y | A | flt srt |
| length / width / height | Assembled | float | `dim_{l,w,h}_f` | y·y·y | A | **flt range** |
| packed_dimensions | For shipping | float | `packed_{l,w,h}_f` | n·y·y | A | disp |
| shipping_class | Rate band | string | `shipping_class` | y·y·n | A | flt |
| oversized · ships_alone | Flags | bool | `oversized_b`, `ships_alone_b` | y·n·y | A | flt |
| country_of_origin | Origin | string | `origin_country` | y·y·n | A | fac flt |
| hs_code | Tariff | string | `hs_code` | y·y·n | A | flt |
| units_per_case · pallet_quantity | Packing | int | `units_case_i`, `pallet_qty_i` | y·y·y | A | flt |

---

## 8 · COMPLIANCE 🔴 absent — and these are HARD filters

| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| age_restriction | Minimum age | int | `age_restrict_i` | y·y·y | A | **HARD** |
| prescription_required | Pharmacy | bool | `rx_required_b` | y·y·y | A | **HARD** |
| hazmat_class | Dangerous goods | string | `hazmat_class` | y·y·n | A | **HARD** |
| region_restrictions | Where it cannot ship | string[] | `region_restrict` | y·y·n | A | **HARD** |
| contains_battery | Shipping rule | bool | `has_battery_b` | y·n·y | A | flt |
| certifications | CE / UL / FCC / ISO | string[] | `certifications` | y·y·y | A | fac flt |
| warnings | Prop 65 etc | string[] | `warnings` | n·y·n | A | disp |
| rohs · reach · weee | Directives | bool | `rohs_b`,`reach_b`,`weee_b` | y·n·y | A | flt |
| sds_link | Safety data sheet | string | `sds_url` | n·y·n | A | disp |

> **Hard filters ride the entitlement-token mechanism**, which already exists and
> is enforced during retrieval. A merchandiser rule must never be able to switch
> one off. This is the one class where "the merchandiser can override it" is the
> wrong answer.

---

## 9 · MEDIA

| Attribute | Description | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|---|
| hero_image | Primary | string | *(in `display_min_s`)* | n·y·n | A | disp |
| image_variant_value | 🔴 **Which colour it shows — the swatch** | string | `img_swatch_{val}` | n·y·n | A | **var disp** |
| image_count | 🆕 Completeness signal | int | `image_count_i` | n·n·y | A | srt |
| has_video · has_360 | Flags | bool | `has_video_b`, `has_360_b` | y·n·y | A | fac |

---

## 10 · RATINGS

| Attribute | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|
| rating_average | float | `rating_avg_f` | y·y·y | B | **fac flt srt** |
| rating_count | int | `rating_count_i` | y·y·y | B | flt srt |
| rating_bayesian | float | `rating_bayes_f` | n·n·y | B | **srt** |

---

## 11 · MERCHANDISING

| Attribute | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|
| badges | string[] | `badges` | y·y·y | A | fac disp |
| manual_boost | float | `manual_boost_f` | n·n·y | A | srt |
| exclude_from_search | bool | `exclude_b` | y·n·n | A | **HARD** |
| new_arrival · clearance · featured | bool | `new_b`,`clearance_b`,`featured_b` | y·n·y | A | fac flt |

---

## 12 · LIFECYCLE

| Attribute | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|
| status | string | `lifecycle_status` | y·y·n | A | flt |
| launch_date | date | `launch_dt` | y·y·y | A | **srt** flt |
| discontinue_date | date | `discontinue_dt` | y·y·y | A | flt |
| replaced_by | string | `replaced_by` | y·y·n | C | disp |

---

## 13 · RELATIONSHIPS — Lane C

| Attribute | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|
| variant_ids | string[] | `variant_ids` | y·y·n | C | flt |
| variant_axis_values | 🔴 **Swatch set for the group** | string[] | `axis_vals_{axis}` | y·y·y | C | **var fac** |
| bundle_components | string[] | `component_skus` | y·y·n | C | flt |
| component_titles | 🔴 **Flattened so a component query finds the bundle** | text | `component_titles_t` | y·n·n | C | **srch ^2** |
| accessories · substitutes · cross_sell | string[] | `accessories`,`substitutes`,`cross_sell` | n·y·n | C | disp |

---

## 14 · SUPPLIER 🆕

| Attribute | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|
| supplier_id | string | `supplier_id` | y·y·n | A | **flt** (marketplace) |
| supplier_name | string | `supplier_name` | y·y·y | A | fac |
| supplier_lead_time | int | `supp_lead_i` | y·n·y | A | srt |

---

## 15 · DERIVED

| Attribute | Type | Solr field | I·S·D | Lane | Role |
|---|---|---|---|---|---|
| text_vector | float[384] | `text_vector` | y·y·n | A | srch |
| image_vector | float[512] | `image_vector` | y·y·n | A | *(parked)* |
| popularity | float | `popularity_f` | n·n·y | B | srt |
| completeness_score | float | `completeness_f` | n·n·y | A | srt |
| content_hash | string | `content_hash` | y·y·y | A | ops |

---

## 16 · DYNAMIC ATTRIBUTES — everything vertical-specific

The per-vertical attributes (apparel size/fit, electronics specs, grocery
nutrition, industrial tolerances) do **not** get named fields. They ride the
existing dynamic-field patterns, and the **registry** decides each one's policy
per product type.

| Pattern | Type | Use |
|---|---|---|
| `attr_s_*` | string | categorical — facet, filter |
| `attr_ms_*` | string[] | multi-value categorical |
| `attr_i_*` / `attr_f_*` | numeric | **range facets**, sort |
| `attr_b_*` | bool | toggle filters |
| `attr_t_*` | text | searchable attribute text |
| `attr_ord_*` | 🆕 int | **ordinal** — size S/M/L sorted by rank, not alphabetically |
| `attr_range_*_{min,max}` | 🆕 float | measured ranges (pressure, temperature) |

> 🆕 `attr_ord_*` exists because size must facet as S, M, L, XL — never
> alphabetically as L, M, S, XL. The display label and its sort rank are
> different things, and the rank has to be in the index.

---

## What changes from today

| | Today | Target |
|---|---|---|
| Named Solr fields emitted | 37 | **~95** + unlimited dynamic |
| Fields that cannot be filtered | 8 | 0 by accident — every `n` is a decision |
| Ingestion lanes | 1 | 3 |
| Price filterable | ❌ | ✅ |
| `list_price` survives a sale | ❌ | ✅ |
| Stock updatable without reindex | ❌ | ✅ via the §6 split |
| UoM | ❌ | ✅ |
| Compliance hard filters | ❌ | ✅ on entitlement tokens |
| Ordinal facets (size order) | ❌ | ✅ `attr_ord_*` |
| Swatches | ❌ | ✅ §9 + §13 |

## Still open

- **Contract pricing (§5.3)** — the index carries tiers; exact contract prices
  are hydrated after retrieval. This needs a latency measurement before it is
  settled.
- **Nested documents** — `_root_` / `_nest_path_` are absent. If variant blocks
  are ever wanted, that is a schema change and a full reindex, so it must be
  decided before the first large customer, not after.
- **`quantity_by_location`** — a field per location does not scale to thousands
  of stores. Needs its own decision.
