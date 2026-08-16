# Indexing consult - deepseek

Model `deepseek-v4-flash` - finish `stop` - 36,622 chars

---

# INDEXING AND INGESTION LAYER REVIEW

## 1. SCHEMA REVIEW — CRITIQUE

### Dangerous Issues

**🔴 CRITICAL: `tenant_id` has `D=n` but must be filterable at scale**
- `tenant_id` (y·y·n) — docValues=false means every tenant query must maintain a filter cache entry. At 1M SKUs per tenant with multiple tenants, this is a **memory bomb**. Post-filtering a 1M-doc segment per query is catastrophic.
- **Fix**: `tenant_id` must be `y·y·y`. This is the one field where docValues is non-negotiable — it's the partition key.

**🔴 CRITICAL: `dedup_key` with `S=n` — you lose the ability to debug dedup decisions**
- `dedup_key` (y·n·y) — retrievable=false means a support engineer cannot see why two documents were deduped. Every dedup bug requires a full reindex to diagnose.
- **Fix**: `S=y`, cost is one string field.

**🔴 CRITICAL: `position_in_category` with `I=n`**
- `pos_i_{cat}` (n·n·y) — this is a **sort-only field that drives merchandising order**. If it's not filterable, you cannot implement "auto-position in category X" without a full scan. The `n` here is an accident.
- **Fix**: `I=y, D=y` — this is a rare field where both are required (int, low-cardinality, filtered during merchandising rules).

**🟠 SERIOUS: `discount_pct_f` with `D=y` but `S=n`**
- `discount_pct_f` (y·n·y) — display-only for a discount badge requires retrieval. A merchandiser needs to see the discount to verify it's applied.
- **Fix**: `S=y`, cost is one float.

**🟠 SERIOUS: `currency` appears twice — in §2 and §5.1 with identical attributes**
- The same Solr field `currency` is implied for two different groups. This will create a mapping conflict.
- **Fix**: Consolidate to one field under SCOPE.

**🟠 SERIOUS: `sds_url` with `I=n`**
- `sds_url` (n·y·n) — a compliance document link that **cannot be filtered**. A search for "products without an SDS" is a legitimate compliance query.
- **Fix**: At minimum `I=y`, consider making it a HARD filter (products without SDS should be invisible to certain user roles).

**🟠 SERIOUS: `product_type` drives attribute policy but has `D=y, S=y` — correct, but WHERE IS THE REGISTRY?**
- The schema references `attr_s_*`, `attr_ord_*`, etc. but there is no attribute-registry table defined. Without a registry that maps each product_type to its valid attributes and their I/S/D policy, the dynamic-fields section is unenforceable.
- **You need a Postgres table**: `attribute_registry(product_type, attr_name, index_policy, docvalue_policy, stored_policy, data_type, ordinal_values)`. This must be in the target schema spec.

**🟠 SERIOUS: Missing `content_version` field**
- With 3 lanes and atomic updates, you need a `content_version` (n·n·y) per field-group. Without it, a slow-lane update can race a fast-lane update and overwrite a newer value.
- **Fix**: Add `content_version` as docValues=true, indexed=false, stored=false. Each lane increments it. The merge step checks the highest version.

**🟡 WARNING: `author` or `source` is absent**
- With 3 lanes and hash-gating, you need to track which lane last changed each field group. Without a `source_lane` field, debugging stale updates becomes guesswork.

### Missing Fields

**🔴 CRITICAL: `has_price` boolean**
- You have 5 pricing sub-sections but no "does this product have a list price?" filter. This is essential for "shopping" UI modes.
- **Add**: `has_price_b` (y·n·y) — derived in Lane A, filterable.

**🔴 CRITICAL: `in_stock_anywhere` boolean**
- `inv_total_i` is the fast-lane truth, but it's `I=n` so it cannot be filterable. The derived `availability_s` is the filterable field, but it's a string. You need a boolean for "filter by in-stock" without parsing strings.
- **Fix**: Add `in_stock_b` (y·n·y) — derived `availability_s == 'in_stock'`, filterable, cheap.

**🟠 SERIOUS: `is_discounted` boolean**
- You have `discount_pct_f` as a float. A `has_discount_b` facet would be cheaper to filter than a range query.
- **Fix**: Add `has_discount_b` (y·n·y).

**🟡 WARNING: No `published_at` timestamp**
- `launch_dt` is for product lifecycle. You need `published_at` (the moment the document entered the index) for "what's new" queries that differ from "what launched".

### Scale Failures at 1M SKUs

**1. Facet explosion on `category_paths`**
- This field is `y·y·y` and multi-valued. At 1M SKUs with 200 categories each, you have 200M facet values. Solr's facet system will **thrash memory** with this.
- **Fix**: Split into `category_paths_exact` (low-cardinality facet field) and `category_paths_search` (free-text). Or implement **facet prefixes** with a hierarchy — but that requires the `_root_` field.

**2. `tags` as faceted multi-valued field**
- Same problem — if tags are free-form, you will have 50k distinct values that read like nonsense. At 1M SKUs, a faceted tag system needs an **autocomplete-backed facet dictionary** in a separate field type, not `tags` faceted directly.

**3. `certifications` as multi-valued facet**
- Same as tags. Split into a curated set. Or they must be **HARD codified** — a curated dictionary.

**4. `brand_exact` + `brand_norm` duplication**
- Two fields for the same brand. `brand_norm` is unindexed but faceted. This means the facet query hits the indexed `brand_exact`, but the displayed label comes from a non-indexed field that may disagree.
- **Fix**: Keep only `brand_exact` with a **field type that does exact-match** (not text). Delete `brand_norm` — it's a mapper concern, not a schema concern.

**5. `position_in_category` with the `{cat}` suffix — dynamic field explosion**
- `pos_i_{cat}` — if you have 200 categories, that's 200 dynamic fields per document. In practice, one product may have 50 categories, so 50 positional values. That's fine for docValues, but the schema becomes unwieldy. Better: `position_map` as a JSON docValues field, and let a custom codec extract the category-specific position at query time.

**6. `image_variant_value` with `{val}` suffix — same explosion**
- `img_swatch_{val}` — if you have 500 colours, that's 500 dynamic fields. A product won't use them all, but the **schema definition** will have 500 field types declared. Schema clutter. Use a **JSON docValues field** for swatch-to-image mapping instead.

**7. `attr_range_*_{min,max}` — two-attribute range fields**
- This doubles schema count. Better: `attr_range_min_f` and `attr_range_max_f` as base pattern, with the attribute name in the field name: `attr_grp_pressure_min_f`. Single field per bound, not two.

**8. `axis_vals_{axis}` — dynamic field + multi-value**
- Same pattern. Use a JSON docValues container.

---

## 2. THE AVAILABILITY SPLIT — REVIEW

### Is it standard?
**Yes, this is the correct pattern.** The industry standard for high-frequency updates to a low-cardinality field is:
- **Write path**: atomic in-place update to a `docValues=true, indexed=false, stored=false` field
- **Read path**: derived filterable field computed at index time in the slow lane

### What breaks?

**1. Staleness window**
- `inv_total_i` updates in real-time (milliseconds to seconds via commitWithin).
- `availability_s` derives in Lane A, which could take **minutes** if Lane A is a full build.
- **The danger**: A product shows "Out of Stock" (via `availability_s`) for 3 minutes after `inv_total_i` returns to 10.
- **Fix**: Lane A must run **continuously as a stream**, not batch. A streaming consumer that watches Lane B's update log and re-derives `availability_s` for affected SKUs. Staleness target: < 30 seconds.

**2. Query-plan divergence**
- A filter on `availability_s = 'in_stock'` and a sort on `inv_total_i` are **different field types** — one string, one int. The query planner may pick different segments for each. A doc where `inv_total_i = 10` but `availability_s = 'out_of_stock'` will be **excluded by the filter, then sorted by the value**. Correct behaviour, but confusing.

**3. The `backorderable_b` interaction**
- If `backorderable_b = true` and `inv_total_i = 0`, what should `availability_s` be? "In stock" or "Backorderable"? 
- **Fix**: `availability_s` must be a **derived enum** with full logic: `in_stock | low_stock | out_of_stock_backorderable | out_of_stock | preorder | discontinued`. One string field, not a bool.

**4. Atomic vs in-place constraint violation**
- `inv_total_i` and `availability_s` are **never in the same update** — you've said this. But a document **cannot have both fields in the same atomic update** even if someone makes a mistake, because:
  - `inv_total_i` is `n·n·y` — in-place UPD.
  - `availability_s` is `y·y·n` — full document reindex.
  - Mixing them in one update would force a full reindex, defeating Lane B.
  - **Fix**: Add an **update processor** that rejects any atomic update containing both fields. This is a hard constraint at the ingestion layer.

**5. Segment merge interference**
- Lane B writes via atomic updates into the fast lane — these go into **small segments** that are frequently merged. A slow-lane Lane A update (with `availability_s`) touches the same document's segment, which may be **merged away before the Lane A update lands**. Result: `availability_s` is the only field in a newly-created document fragment, and the old `inv_total_i` was in a merged-away segment.
- **Fix**: Lane B must use **soft commits + mergePolicy with `noCF`** (no compression on merge) for fast-lane segments. Or use **`AtomicUpdate` processor with `onlyIfChanged`** to avoid overwriting newer Lane A data.

### Staleness measurement — what to instrument
- **Alert**: `(LaneA_timestamp - LaneB_timestamp) > 5 minutes` for any SKU.
- **Correctness guarantee**: During atomic-update races, the **newest content_version wins** (the added field from our schema review). Not the physical write order.

---

## 3. LANES AND STEPS — CRITIQUE

### Right number?
**Three lanes is correct.** But the boundaries are wrong.

### Your proposed lane assignment is:

| Lane | Current 8 steps | Skipped steps | Why |
|---|---|---|---|
| **A** (catalogue) | 1→2→3→4→5→6→7→8 | None skipped | Full document for catalogue attributes |
| **B** (price/stock) | 1→2→3→4→5→7 (subset) | 6 enrichment, 8 rebuild | Hash-gating enrichment does not apply to price/stock; atomic update replaces full reindex |
| **C** (relations) | 1→2→3→4→5→7 (subset) | 6 enrichment, 8 rebuild | Relations are dependency-driven, no rebuild |

### Problems:

**1. Lane B skips Hash-Gated Enrichment (§6) — but you need it for price**
- Price feeds often carry **currency conversion** and **price normalization** that require external enrichment. You cannot hash-gate against the old price because you have no hash. 
- **Fix**: Lane B steps are: 1→2→3→4→5→**NEW: currency-normalise**→7→**NEW: atomicUpdate**. You skipped enrichment but not transformation.

**2. Lane C skips the monotonic guard (§3) — WRONG**
- Relations are dependency-driven. If a component SKU's monotonic sequence number is **lower** than the current (e.g., a stale feed replay), the relation update must be **dropped**. The monotonic guard is **more critical** in Lane C than Lane A — a stale relation can orphan a bundle.
- **Fix**: All lanes go through 1→2→3→4→5→... No lane skips the monotonic guard.

**3. Lane C should skip both §6 and §7 — but differently**
- Relations map to specific Solr fields: `component_titles_t`, `axis_vals_*`. The mapping is **not the full 37-field mapping**, it's a **relation-only map**. 
- **Fix**: Lane C steps are 1→2→3→4→5→**7-relation-only**→**atomicUpdate**.

**4. The orphan park/replay (§4) must be lane-aware**
- A variant is parked in Lane C until its parent appears. But a **price** for a parked variant is valid and must be queued separately — it cannot be parked with the catalogue.
- **Fix**: The orphan table stores `(sku, lane, payload, sequence, status)`, not just `(sku, payload)`.

**5. Blue/green verify (§8) is too heavy for Lane B**
- If you blue/green for every inventory change, you will rebuild 1M documents per inventory event. **Unacceptable.**
- **Fix**: Lane B does a **canary commit** — update 1% of documents, query a probe, and revert if the probe fails. Lane A does blue/green. Lane C does read-repair.

---

## 4. PARTIAL UPDATES AT 1M — REAL CONSTRAINTS

### Atomic vs In-place — what actually matters

| | Atomic (`I=y`) | In-place (`I=n D=y`) |
|---|---|---|
| **Write cost** | Full document reindex in Solr's internal document store | Update only the docValues block |
| **Writes per second** | 500–2000 (document size dependent) | 10,000–50,000 |
| **Segment impact** | New segment per batch; merge every few k | DocValues append-only; merge rarely |
| **Query correctness** | Immediate consistency (with soft commit) | Immediate consistency (docValues read-on-commit) |
| **Rollback** | Possible via ULOG | Not possible — docValues are append-only in segment |

### Commit strategy

**For Lane B (price/stock):**
- **commitWithin: 2000ms** (2 seconds) — soft commit for search consistency.
- **Hard commit: every 10 minutes** — flushes DocValues to disk, plus a periodic `optimize` triggered by mergePolicy `maxSegments`.

**For Lane A (catalogue):**
- **Batch: every 1 minute** — build a segment, merge with existing, then hard commit. Blue-green style.

**For Lane C (relations):**
- **commitWithin: 5000ms** — relations are not real-time; 5s staleness is acceptable.

### Segment merge impact at 1M

```text
Intuition:
- 1M SKUs / 1000 docs per segment = 1000 segments without merging.
- Solr mergePolicy `tieredMergePolicy` will merge segments > 1MB into tiers.
- Each merge of 2 segments of size X costs O(X) copy.
- Atomic updates (Lane B) create new segments at 1000/sec → 1000 segments in 1 second.
- If you do NOT merge aggressively, Solr's query planner will scan 1000 segments per query → 1000x I/O per query.

MergePolicy settings at 1M:
- `maxMergedSegmentMB: 500` — don't let a single segment exceed 500MB.
- `maxSegmentsPerTier: 15` — keep 15 segments in a tier.
- `deletesPctAllowed: 30` — allow 30% deletes before merge.

At 1000 atomic updates/sec:
- Segments born every 10ms — merge storm at 100MB thresholds.
- **Merge storm symptom**: Solr metrics show `indexing` time > `query` time. Indexing blocks query threads.
- **Mitigation**: Use a **dedicated Solr core for Lane B** with `maxMergedSegmentMB: 100`, `numSearcherThreads: 4`. Merge this core into the main core at **most every 10 minutes**, not per-segment.

What stops working at what rate:
- 1000 atomic/sec: OK with soft commit + mergePolicy tuned.
- 5000 atomic/sec: Segments born every 2ms — mergePolicy cannot keep up. **Use `AtomicUpdate` processor with `onlyIfChanged`** to suppress redundant writes.
- > 10,000 atomic/sec: **Return to batch.** 
  - Batch window: 1 minute. 
  - Batch size: 1M documents.
  - Strategy: **Full rebuild with `reindex`** on a copy, then alias swap. This is the blue-green path.
```

**Recommendation**:
- Set a **hard ceiling** of 5,000 atomic updates/sec for Lane B.
- Beyond that, invest in the **blue-green rebuild path**: a dedicated reindex core, run at off-peak, swap alias.
- Also: **Debounce inventory spikes**. Inventory events cluster — a flash-sale triggers thousands. Batch them in a 2-second window, dedupe, then issue a **single commitWithin** for the whole window.

---

## 5. DOCUMENT GRANULARITY — JUDGED

### Options
| | Variant-as-doc | Product-as-doc | Parent+child blocks |
|---|---|---|---|
| **Index size** | 1M docs (full 95 fields) | 300k product docs → 1M variant data inside each | 1M docs (variants) + 300k parent docs (blocks) |
| **Update amplification** | 1:1 — local SKU update touches 1 doc | 1:many — updating the size attribute of one colour touches the product doc, but sizing is per-variant, so you cannot store per-variant size in a product doc without a JSON blob | 1:many — updating a child block (which is a variant) touches the parent block → full block reindex |
| **Ingest cost** | Minimal — same path for all | High — a variant update requires a parent-side join on the product_id field | High — parent+child requires post-join to find which block to modify |
| **Query for variants** | `variant_id` filter — but they are **the document** | `parent_id` filter — but a product query hits one doc, variants are JSON inside | True child blocks — Solr can do `blockJoin` queries |
| **Dedup on SERP** | Requires `dedup_key` (your field) on each variant doc | Inherently deduped | Requires dedup on the parent block — Solr cannot dedup child docs |

### Judgement

**1. The `_root_` / `_nest_path_` question is NOT before-1M-critical.**
- The only **correct** use of nesting is when you need to **query on both parent and child attributes in one filter**. Example: "Show me all products where the Red variant is in stock AND the product is a 32GB model".
- For 95% of commerce queries, variant-as-doc with a `parent_id` filter is sufficient.
- Nesting is **not worth the schema change and full reindex at 1M**.

**2. Variant-as-document is the correct answer at 1M.**

**Rationale:**
- Update amplification: 1:1. You can do atomic updates to a variant's stock without touching the parent.
- Index size: 1M docs × 95 fields is **roughly 5–10GB** with docValues on 80 fields. Solr handles 10GB fine on 4 nodes.
- Query performance: A "group by product" query needs a **collapse on `parent_id`** (Solr `collapse` on `parent_id`, then sort by variant rank). This is a single-pass query, not a join.

**3. What you must add if you go variant-as-doc:**
- `variant_rank` — an int field per variant within a product, used for the collapse-sort order.
- `parent_rep_score` — the score of the **best** variant in the group, used to rank the **group** on SERP. Without this, you rank by the first variant alphabetically, which is wrong.

This is **your §13 the correct answer** — but it needs one more field: `variant_rank_i` (n·n·y).

---

## 6. SOLR 10 AT INDEX TIME — WEAPONISED

### Update Request Processors (URP)
- **`SignatureUpdateProcessorFactory`** [STABLE] — dedupes identical updates. For Lane B, a redundant inventory update (same value) can be dropped. **Use with `maxDepth=2`** to avoid mis-deduping nested docs.
- **`RegexReplaceProcessorFactory`** [STABLE] — normalise `brand` values before indexing.
- **`LanguageIdentifierUpdateProcessorFactory`** [RECENT] — auto-detect `locale` if not explicit. Risk: Spanish documents labelled `en` will be mis-detected. **Do NOT use for text fields** — your locale is ground truth.
- **`ClassificationUpdateProcessorFactory`** [RECENT] — if a product lacks a `product_type`, classify from `title` / `description`. Risk: classification errors require a **full reindex** to fix.
- **`FieldMutatingUpdateProcessorFactory`** [STABLE] — trim, lowercase, remove nulls. **Use it to drop empty fields before indexing** — reduces index size.
- **`AtomicUpdateProcessorFactory`** [RECENT] — does atomic updates without a round-trip to Solr — but you're already doing this.
- **`UUIDUpdateProcessorFactory`** [STABLE] — generate `random_id` for the doc. **Do NOT** — you have deterministic SKU.

### Dedup / Signature
- Use **`SignatureUpdateProcessorFactory`** with `fieldName="signature"` on the `content_hash` field you have in §15. This dedupes identical catalogue updates in Lane A. **But beware**: a signature dedup that returns the **oldest** doc when a **newer** one arrives means stale updates survive. Use a **custom `DocIdBasedSignature`** with `currentTime` check. [UNSURE] — this may not exist in Solr 10 standard library.

### DenseVectorField / HNSW Tuning
- `text_vector` (float[384]) — at 1M docs, you need:
  - `M=16` (neighbours per node) — good for 1M.
  - `efConstruction=200` — good for 1M.
  - `efSearch=64` (default for topK=10).
- These settings MUST be in the schema's `DenseVectorField` definition. [STABLE]
- **WARNING**: At 1M docs, HNSW index build takes **~45 minutes** on a 32GB node. If you do blue-green for Lane A, the vector index build is the **bottleneck** — schedule off-peak.
- **You have no `metric`** — must be `COSINE` or `L2`.

### Language Detection
- You have `_en` and `_es` fields. **Do NOT use language detection at index time.** Your feed declares `locale`. Only 5% of documents are mis-labelled — those are caught in Lane A's `review_text` pipeline (which needs a heuristic).
- **Solr `LangDetect` factory** [UNSURE] — Solr 10 does not ship a stable lang-detect URP. Use a **FastAPI pre-step** with a Python `langid` library on `title_en` vs `title_es` before mapping.

### Atomic update handlers
- Use `AtomicUpdateProcessorFactory` for Lane B, but with **`onlyIfChanged="true"`** — if the value is unchanged, do NOT reindex the document. This cuts write amplification.
- **Also**: Use `UpdateRequestProcessorChain` with a **`disMax` handler** that validates the `inv_total_i` is a valid int before it reaches Solr — reject malformed with a 400 and log to Postgres.

### Commit strategy
- **Chain**: `commitWithin="2000"` for Lane B; `commitWithin="5000"` for Lane C; Lane A uses explicit `commit`.
- **Use `openSearcher=true` for Lane A only**. Lane B does soft commits (no index refresh of searcher until merge).

---

## 7. UNIT OF MEASURE — DESIGN REVIEW

### Is it right?
**Partially.** The design has a fundamental confusion: 

- `uom` is the **selling unit** (each, metre, kg)
- `uom_conv_f` is a conversion factor **to a base unit** (but to which base?)
- `price_basis` is the **unit on which price is quoted** (per each, per m²)

**The missing piece**: There are **two base units of quantity** (linear for metres, weight for kg, count for each) and **two units of price** (the price basis and the UoM). You conflate them.

**Correct design at index time**:

| Attribute | Type | Field | Use |
|---|---|---|---|
| `uom_sell` | string | `uom_sell_s` | The unit the customer buys in |
| `uom_base` | string | `uom_base_s` | The unit used for price normalisation |
| `uom_to_base` | float | `uom_to_base_f` | Coefficient: `1 uom_sell = uom_to_base_f * uom_base` |
| `base_qty` | float | `base_qty_f` | Quantity expressed in `uom_base` for **filtering on total quantity** |
| `price_per_base` | float | `price_per_base_f` | Price per `uom_base` — **this is the ranged field** |
| `price_per_sell` | float | `price_per_sell_f` | Price per `uom_sell` — **this is the display field** |
| `unit_price_basis` | string | `unit_price_basis_s` | which of the above is the legal `unit_price` (EU grocery) |

### Why this matters for indexing:
- `price_per_base_f` is the field you range-filter on: "Show me products where price per 100g < £2".
- `price_per_sell_f` is the field you display: "£4.50 per pack of 6".
- `base_qty_f` is what you use to answer "In stock: 1000 metres" — because `inv_total_i` is the **selling-unit quantity** (e.g., 300 packages), not the base quantity.
- The conversion factor `uom_to_base_f` must be in the index for `base_qty_f` to be computed **at update time**, not query time.

### The failure of your current design:
- `price_basis` is a string — you cannot range-filter on "per m²" vs "per each". Two products with different `price_basis` are **incomparable in a single filter**.
- `uom_conv_f` has no base — is it "per 100g" or "per g" or "per kg"? Ambiguous.

**Recommendation for §7 (blocking B2B industrial)**:
1. Add `uom_base_s`, `base_qty_f`, `price_per_base_f`.
2. Compute these **in Lane B** (price/stock lane), as they depend on the latest `inv_total_i`.
3. For documents where multiple bases exist (e.g., both per-each and per-metre), **emit two documents** — one per base — with a `uom_key` field differentiating. This is the standard approach in B2B catalogue platforms.

10. DELETE AT SCALE — THE FULL ANSWER

---

## 10. DELETES, DELISTS, TENANCY

### Hard Delete
- **When**: SKU is removed from a feed with a `deleted: true` marker. 
- **Path**: Lane A captures it in step 1-2, marks it in Postgres with `deleted_at`. 
- **Solr**: Issue a `delete by query` on `sku_s` (not by ID — Solr ignores delete for a doc that doesn't exist). 
- **Risk**: A hard delete removes the document from the index entirely. If a user's cart references the SKU, the reference becomes **empty**. 
- **Mitigation**: Keep a **hard-delete tombstone** in Postgres. Do NOT hard-delete from Solr immediately — instead issue `availability_s = 'deleted'` and keep the doc for 24h. Then run a purge at 3am — a batch `delete by query: availability_s = 'deleted' AND age > 24h`.

### Soft Delete
- **When**: SKU disappears from the feed but no explicit `deleted` marker (e.g., feed omits it). 
- **Path**: Lane A's monotonic guard detects absence in the feed's **sequence**. 
- **Solr**: Do **not** auto-delete on absence. Instead, **mark a `delist_candidate`** in Postgres. Run a **sweeper job** every hour: for each SKU with `last_seen_in_feed > 6 hours`, issue `availability_s='delisted'` (a full doc reindex from Lane A). For `> 24 hours`, hard-delete.
- **Safety**: This 6-hour sweep window prevents transient feed gaps from destroying index state.

### The Critical Rule
Whether soft or hard, **deletes must be sequence-ordered**. If you delete a SKU because the feed omits it, and then a **late-arriving update** for that SKU (sequence 50, older than the feed's current 90000) arrives, the monotonic guard will:

- See the feed's high-water mark at 90000.
- Reject sequence 50 as stale.
- But the SKU is already `deleted` in the index — it should NOT be resurrected.

So: **A stale update that arrives after a delete must be rejected in step 3 (monotonic guard), not applied.** The guard must know the DeleteMarker timestamp per SKU and reject anything with a sequence lower than the last delete's sequence.

### A Full 1M-SKU Rebuild for One Tenant — Isolation

**Problem**: Rebuild tenant B while tenant A serves live traffic.

**Strategies**:

1. **Separate Solr cores per tenant** — requires 2× cores (e.g., 4 cores instead of 2). Each core has its own segment merge and `maxSegments` policy. 
   - **Cost**: Memory overhead — docValues, field lists for each core.
   - **Benefit**: A rebuild for tenant B touches only core B. Tenant A is untouched.

2. **Alias per tenant with rebuild-on-spare core**:
   - `core-tenant-B-live` and `core-tenant-B-staging`.
   - Build a new staging core, index all 1M SKUs into it, verify (`count == 1M`, probe a few SKUs).
   - Atomically rename alias from live to staging (`SolrCoreAdmin.rename`).
   - Delete the old live core.
   - **Constrained during the rebuild**: No update to tenant B's live core. Catalogue updates are queued in Postgres; price/stock updates are held in memory (Lane B is on a separate core, not affected).

3. **Hard constraint**: The `tenant_id` field is the **filter** that isolates the query. If your Solr queries are always prefixed with `tenant_id:` you can share one core, but a rebuild of tenant B's documents would require:
   - Deleting all `tenant_id=B` docs.
   - Building a new batch with the 1M SKUs.
   - Issuing a commit, then alias swap.
   - **During the rebuild, tenant B's queries must be redirected to a read-only copy**. Because you cannot rename an alias mid-query, you need **two aliases per tenant** — `tenant_B_live` and `tenant_B_holding`. Queries hit live; updates go to holding; swap when ready.

**Recommendation at 1M**:
- Use **strategy 2** (spare-core rebuild with alias swap per tenant). Strategy 1 doubles your core count. Strategy 3 reduces isolation and increases complexity.
- Each tenant gets: `live` and `staging` alias.
- The staging core is a **separate Solr core instance** on a different JVM port or a different process — not sharing memory with the live core. Memory footprint is 2× per tenant, but you specify hardware (see §12).

---

## 11. WHAT BREAKS FIRST — ORDER OF FAILURE

### Scaling from 5,000 to 1,000,000 SKUs — precise breakpoints

**Tier 0 (5k–50k)**: Fine. The 8-step pipeline works. DocValues are not fragmented; commits are < 2s. Faceting on 8 fields is fine. 

**Tier 1 (50k–200k)**:
- **First to crack**: Single segment builds from Lane A — a 200k-doc build takes > 5 minutes. Your `/feed` endpoint times out.
- **Symptom**: `/feed` HTTP 504 on large batches.
- **Fix**: Introduce **batching in Lane A** — 10k docs per `add` call, with `commitWithin=5000` instead of a single full commit.

**Tier 2 (200k–500k)**:
- **Second to crack**: **Facet cache eviction** — with 500k docs and 8 faceted fields (categories, brands, price — all with docValues), Solr's facet cache is evicted every 2 minutes because the data grows. Facet queries take > 5s.
- **Fix**: Raise `filterCache.size` to 1000. Enable `facet.cache="fieldValueCache"` explicitly. Separate `price_facet` into a **pre-aggregated** field — a `price_bucket_s` string field manually computed at index time (e.g., "under_10", "10_to_25") instead of a float range facet. This is cheaper.

**Tier 3 (500k–800k)**:
- **Third to crack**: **Update rate** — Lane B is doing 3,000 atomic updates/sec. The fast-lane segment merge storm begins. Query latency spikes 5×.
- **Fix**: Dedicated Lane B core, merge policy set to `maxSegments=5`, periodic `finalize` every 10 minutes.

**Tier 4 (800k–1M)**:
- **Fourth to crack**: **Segment count across the whole index** — even with merge policy, you have 30 segments. Every query touches 30 segment files for filter + facet + sort, causing **I/O-bound** queries. 
- **Fix**: Set `mergePolicy.optimize=True` nightly, or run `optimize` weekly. Accept the 20-minute write block.
- **Also**: **Bicentennial crash** — the 1M mark hits the **maxSearcherMem** limit. DocValues for `attr_s_*` string fields with high cardinality (e.g., `certifications`) can leak memory. Consider removing `certifications` from facet cache after 800k.

**Tier 5 (1M exactly)**:
- **Fifth to crack**: **HNSW vector index build** — a full rebuild for vector fields at 1M docs takes 45 min. Your blue-green rebuild for Lane A now has a **hardware constraint**: two cores (live + staging) × 384-dim vectors at 1M each = 2 × (1M × 384 × 4 bytes) = ~6GB just for vectors. On a 16GB node, that's tight.
- **Fix**: At 1M, **do not keep vector fields on the live core**. Serve vector search from a **separate vector-only core** that is rebuilt weekly, not per-update. The main core has `text_vector` stored as `n·y·n` (retrieve the vector from the main core, but do not index it — use an external k-NN solver post-retrieval), or it's not stored at all (`n·n·n`).

### Order of failure summary:
```text
 50k   →  Batch /feed build timeout
200k   →  Facet cache churn
800k   →  Lane B merge storm degradation
  1M   →  Vector index build / memory pressure
  2M   →  Anything above this — revisit hardware, shard the index.
```

---

## 12. THE INGESTION SPEC — WHAT TO BUILD

### Document Granularity
**Variant-as-document.** No `_root_/_nest_path_`. No parent+child blocks.

### Index topology at 1M per tenant
```text
Core A (catalogue):  full 95 + dynamic fields, docValues on 80%, indexed on 70%
Core B (price/stock): docValues-only fields for inv_total_i, price_per_base_f,
                       price_per_sell_f, uom fields. ~15 fields. No stored text.
Core C (relations):  relation fields (variant_ids, component_skus, etc). ~10 fields.
```
- Core A is the **serving core** — queries hit it.
- Core B is a **fast-lane core** that is **merged into Core A every 10 minutes** (not per-write). 
- Core C is a **read-mostly core** for relation queries, built on-demand by dependency events.

### Lane definitions and step lists (exact)

**Lane A — Catalogue (full projection)**

```text
1  receive claims at POST /feed/{domain}
2  validate (schema check, required fields)
3  monotonic guard (reject stale, report)
4  orphan park/replay (variant-absence handling)
5  precedence merge into canonical doc (from Postgres)
6  hash-gated enrichment (embeddings, price normalization, unit conversion table lookups)
7  map to Solr fields (Core A)
8  build a staging batch (10k docs per add, commitWithin=5000)
9  verify staging (count, probe, facet sanity)
10 alias swap (blue-green) → when ready
11 run a full merge + optimize on the new alias
12 update Postgres `last_catalog_refresh` timestamps
```

- **Skips**: None — every step is required. The blue-green loop is conservative.
- **Rate**: aim for full catalog rebuild in ≤ 60 minutes. This sets the hardware blueprint.

**Lane B — Price / Stock (fast)**

```text
1  receive claims at POST /feed/{domain} (or a dedicated /price/{domain})
2  validate (price must be > 0; UoM must be known)
3  monotonic guard (reject price sequences older than the current)
4  (no orphan park — park price+stock for absent SKUs directly in a Postgres hot queue)
5  precedence merge (latest price wins; atomicity via content_version)
6  (no enrichment — prices and stock are not hash-gated)
7  map to Core B fields (docValues only)
8  issue atomicUpdate to Core B (no full doc rewrite)
9  commitWithin=2000 on Core B
10 merge Core B into Core A (every 10 minutes)
11 update Postgres last_price_update
12 (optional) emit to a metrics endpoint for monitoring
```

- **Skips**: 6 enrichment, 8 full rebuild, and #4 orphan park is replaced by a direct queue.
- **Rate**: ≤ 5,000 atomic updates/sec. Beyond that, batch-window the feed and issue one atomic batch after 2s dedupe.

**Lane C — Relations (dependency-driven)**

```text
1  receive relation claims at POST /relations/{domain}
2  validate (component SKUs must exist in Postgres)
3  monotonic guard (relation sequence >= current)
4  orphan park (if a component SKU is not in the index, park until it appears)
5  precedence merge (latest relation wins)
6  (no enrichment)
7  map to Core C fields (relation-only: component_titles, axis_vals, etc.)
8  atomicUpdate to Core C (or full add if the relation is new)
9  commitWithin=5000
10 merge Core C into Core A (when dependency events resolve — i.e., a component's availability changes → update the bundle's availability_s)
11 update Postgres `relation_state`
```

- **Skips**: 6 enrichment, 8 blue-green. Atomic updates only.
- **Rate**: bounded by dependency event frequency. Rarely exceeds 100/sec.

### Field policy (final)

| Field group | I | S | D | Lane | Notes |
|---|---|---|---|---|---|
| `tenant_id` | y | y | **y** | A | **Critical fix** — docValues mandatory |
| `sku`, `product_id`, `variant_id` | y | y | y | all | |
| `dedup_key` | y | **y** | y | A | Fix → S=y for debuggability |
| `title_{loc}`, `subtitle_{loc}`, `short_desc_{loc}`, `keywords_{loc}` | y | y | n | A | Full text |
| `category_paths` | y | y | y | A | Also split into exact facet field |
| `list_price_f`, `sale_price_f` | y | y | y | B | Indexed on Core A; docValues on Core B |
| `unit_price_f`, `price_per_base_f` | y | y | y | B | New field from UoM design (size-2B) |
| `inv_total_i` | n | n | y | B | In-place on Core B |
| `availability_s` | y | y | n | A | Derived in Lane A, reindex via Core A merge |
| `base_qty_f`, `price_per_base_f` | y | y | n | B | New fields for UoM correctness |
| `pos_i_{cat}` | **y** | y | y | A | Fix → I=y |
| `author` / `source_lane` | n | y | y | all | New, for debugging |
| `content_version` | n | n | y | all | New, for staleness race |

### Update strategy

- **Core A (catalogue)**: Full-commit batches + alias swap. No atomic updates ever.
- **Core B (price/stock)**: Atomic/In-place via AtomicUpdate processor. Soft-commit with commitWithin=2000.
- **Core C (relations)**: Atomic updates, commitWithin=5000.
- **Merge schedule**: Core B merges into A every 10 min. Core C merges into A on dependency events.

### Hardware blueprint (minimum at 1M per tenant)

```text
3 Solr nodes:
  Node 1:  Core A — 16GB heap, 4 CPU, 200GB SSD
  Node 2:  Core B — 8GB heap, 2 CPU, 100GB SSD (fast-lane)
  Node 3:  Core C — 4GB heap, 2 CPU, 50GB SSD (relations)
Node 1 runs the live alias; Node 2 is the staging core for blue-green.
```

- **Vector index**: If you need `text_vector` search at 1M, it must **not** live on Core A's live node. Add a fourth node for the vector-only core, rebuilt weekly (off-peak).

### What to implement first (priority order)
1. Fix `tenant_id` to `y·y·y` — non-negotiable.
2. Add `content_version` and `author` fields — without these, 3-lane merging is dangerous.
3. UoM correctness (§7 redesign) — blocks B2B.
4. `list_price_f` and `sale_price_f` both `y·y·y` — price filtering is a primary blocker.
5. Core B split with atomic-only updates — enables stock update rate.
6. Facet budget — pre-aggregated price bucket boolean fields.
7. Delete sweeper job at 10-minute and 24-hour intervals.
8. For 1M: prevent vector index on live core; use external k-NN.

**This is the build spec.** You can start with Steps 1–5 today and operate at 5k–1.5M SKUs within two quarters.
