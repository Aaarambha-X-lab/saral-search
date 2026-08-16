# Field audit — what each field must support, and what that forces

🟢 **COMPLETE 2026-08-16.** Every emitted field carries a decision; the
remaining open items are named as measurements, not as unanswered questions.

Lane B was blocked on this document. What unblocks it is §A (velocity decides
the shape), §G (the availability split, kept for the right reason) and §H (the
price split). What still gates it is the §J rebuild, because three of those
decisions change flags on existing fields and constraint 3 makes that a
blue/green rebuild rather than a schema edit.

**Generated, not authored.** The table came from the live schema via the snippet
in `docs/superpowers/plans/2026-08-15-indexing-truth-and-write-path-safety.md`
(Task 10). Regenerate it rather than hand-editing; `docs/CAPABILITIES.md` is the
companion record of what the index holds today.

**How a row was decided.** For each field: what must it support — searched,
filtered, faceted, sorted, displayed, updated at high frequency — and `I·S·D`
derived from that answer rather than from what happened to be there. When a new
field is added, decide its row here **before** it ships, because constraint 3
turns a later correction into a rebuild.

---

## The four constraints that decide most rows

**1. In-place updatable requires `I=n S=n D=y`.** A field that must be BOTH
filterable and updated at high frequency has to become two fields, one per job.
This is what forces the availability split, and why Lane B cannot start before
this audit.

**2. Surviving an atomic update requires `S=y` or `D=y`.** A field that is
indexed with neither is silently destroyed whenever any non-in-place update
touches its document. `SolrAdapter.patch()` now refuses to be the cause, but the
constraint belongs to the schema, not to our client.

**3. 🔴 A field's docValues setting CANNOT BE CHANGED IN A LIVE COLLECTION.**
Measured 2026-08-15 while adding docValues to `exclude_from_search_b`:

```
cannot change field "exclude_from_search_b" from doc values type=NONE
to inconsistent doc values type=SORTED
```

Every subsequent write to that collection returned **HTTP 400**. Deleting all
documents did not help. `optimize` with `expungeDeletes` did not help. The
docValues type lives in the index's FieldInfos and survives both. The only
remedy was **deleting the collection and rebuilding it**.

*Consequence for production:* changing `I`/`S`/`D` on an existing field is not a
schema edit, it is a **blue/green rebuild with an alias swap**. Doing it in place
is a total write outage on that collection, and `push-solr-config.sh` will report
success — it validates the configset, which is genuinely fine. Decide every
row here *before* a customer's index exists, because afterwards each change
costs a full rebuild.

**4. 🔴 A rebuilt collection cannot be refilled by re-ingesting.** Also measured
2026-08-15: `tools/load_esci.py` rebuilds by pushing fragments back through
`IngestService.ingest()`, so the monotonic guard correctly drops everything
Postgres already holds at that version. It reported `ingested 3,998 products,
1,000 dropped as stale` and **exited 0**, leaving the index 1,000 documents
short with nothing flagged.

`IngestService.reindex()` is the correct path: it reads `resolution_keys()` and
projects all of them, bypassing the ingest guard entirely. Postgres is the source
of truth and Solr is a disposable projection — but only through `reindex()`, not
through `ingest()`. **`load_esci.py` should be changed to use it**, or it will
silently under-fill the index every time the schema forces a rebuild.

---

## Every emitted field

| Solr field | I·S·D | in-place | survives atomic | must support | decision |
|---|---|---|---|---|---|
| `attr_b_*` | y·y·n | no | yes | filter, facet | **keep.** Stored, so reconstruction-safe. |
| `attr_f_*` | y·y·y | no | yes | filter, range facet, sort | **keep.** |
| `attr_i_*` | y·y·y | no | yes | filter, range facet, sort | **keep.** |
| `attr_ms_*` | y·y·y | no | yes | multi-value facet | **keep.** ⚠️ scale: needs a facet dictionary at 1M (§F). |
| `attr_s_*` | y·y·y | no | yes | filter, facet | **keep.** |
| `attr_t_*` | y·n·n | no | 🔴 **NO** | free-text search on an attribute | 🔴 **`stored=true` before Lane C.** TextField cannot take docValues. |
| `availability_s` | y·y·y | no | yes | filter, facet | **keep**, derived in Lane A. Split resolved in §G. |
| `badges` | y·y·y | no | yes | filter, display | **keep.** |
| `brand_exact` | y·y·y | no | yes | exact filter, facet, sort | **keep.** |
| `brand_text` | y·n·n | no | 🔴 **NO** | tokenised brand search | 🔴 **`stored=true` before Lane C.** Short strings; cost is negligible. |
| `catalog_id` | y·y·y | no | yes | HARD scope filter | **keep.** |
| `category_paths` | y·y·y | no | yes | hierarchical facet, filter | **keep.** ⚠️ scale: 1M × 200 categories needs a dictionary (§F). |
| `channel` | y·y·y | no | yes | scope filter | **keep.** |
| `content_hash` | y·y·y | no | yes | debugging only | **drop docValues** (`docValues="false"`). A hash is never sorted or faceted; docValues here is inherited bloat. |
| `display_min_s` | n·y·y | no | yes | retrieval only | 🔴 **drop docValues.** A JSON blob with docValues costs disk and heap for an operation nobody can perform. Inherited from the `string` type, never intended. |
| `entitlement_tokens` | y·y·y | no | yes | HARD security filter | **keep.** Applied during retrieval, never post-filter. |
| `exclude_from_search_b` | y·n·y | no | yes | HARD merchandiser filter | ✅ **fixed 2026-08-15.** docValues added so reconstruction cannot un-hide a product. |
| `gtin` | y·y·y | no | yes | exact lookup | **keep.** |
| `id` | y·y·y | no | yes | uniqueKey | **keep.** |
| `image_vector` | y·y·n | no | yes | kNN | ⚠️ **inert.** e5 is text-only; a CLIP-class model produces a different space. Leave declared, do not populate until an encoder exists. |
| `inv_total_i` | n·n·y | ✅ yes | yes | fast-lane truth, sort | **keep as the Lane B target.** The only correct shape for it. |
| `manual_boost_f` | n·n·y | ✅ yes | yes | boost multiplier | **keep.** Sort/boost only. |
| `market` | y·y·y | no | yes | scope filter, facet | **keep.** |
| `nterms_i` | n·n·y | ✅ yes | yes | Endeca Nterms ranking | **keep** — and 🔴 **fix the schema comment**, which says nothing populates it. It emits a real term count. |
| `pos_i_*` | y·y·y | no | yes | merchandised sort within a category | **keep.** ⚠️ scale: one dynamic field per category (§F). |
| `price_grp_f_*` | n·n·y | ✅ yes | yes | **range filter, sort, display, high-frequency update** | 🔴 **SPLIT.** See §H. |
| `primary_category` | y·y·y | no | yes | filter, facet | **keep.** |
| `product_id` | y·y·y | no | yes | variant grouping, collapse | **keep.** |
| `rating_bayes_f` | n·n·y | ✅ yes | yes | **filter ("4+ stars")**, sort | 🔴 **make it `y·n·y`.** Ratings change slowly; filterability is worth more than in-place. Loses nothing Lane B needs. |
| `record_type` | y·y·y | no | yes | filter | **keep.** |
| `rollup_key` | y·y·y | no | yes | variant collapse | **keep.** |
| `site_id` | y·y·y | no | yes | HARD scope filter | **keep.** |
| `sku` | y·y·y | no | yes | exact lookup, display | **keep.** |
| `tenant_id` | y·y·y | no | yes | 🔴 HARD isolation boundary | **keep.** Already correct; the consult finding against it was void. |
| `text_vector` | y·y·n | no | yes | kNN | **keep stored.** The comment is right: unstored vectors die on reconstruction. |
| `title_en` | y·y·n | no | yes | primary search, display | **keep.** |
| `title_es` | y·n·n | no | 🔴 **NO** | Spanish search | 🔴 **`stored=true` before Lane C.** |
| `variant_id` | y·y·y | no | yes | filter, identity | **keep.** |
| `views_30d_i` | n·n·y | ✅ yes | yes | popularity sort, high-frequency | **keep.** Genuinely high-velocity; sort-only is the right trade. |

---

## Decisions this document must reach

### A · The 8 emitted fields that are not indexed — RESOLVED

Five are correct as they stand, two change, one is a design flaw.

| Field | Verdict |
|---|---|
| `inv_total_i` | ✅ correct — the Lane B target, must be docValues-only |
| `manual_boost_f` | ✅ correct — boost multiplier, sort only |
| `views_30d_i` | ✅ correct — genuinely high-velocity, sort only |
| `nterms_i` | ✅ correct — Endeca ranking module, sort only. Fix the stale comment |
| `display_min_s` | ✅ not indexed, correctly — but **drop its docValues** |
| `content_hash` | **drop docValues** — a hash is never sorted or faceted |
| `rating_bayes_f` | 🔴 **change to `y·n·y`** — "4+ stars" is a filter, and ratings are slow-moving |
| `price_grp_f_*` | 🔴 **split** — see §H |

The pattern: **velocity decides.** A field updated per-second stays
docValues-only and gives up filtering. A field updated per-day should be
indexed. `rating_bayes_f` and `views_30d_i` were given the same shape despite
sitting at opposite ends of that axis.

### B · The 3 fields still exposed to reconstruction — RESOLVED

`title_es`, `brand_text`, `attr_t_*`. All TextFields, which **cannot take
docValues**, so the only fix is `stored=true`.

**Decision: make all three stored, in the §J rebuild.** The cost is index size
on three fields; the alternative is that Lane C cannot use atomic updates at all.
`brand_text` is short strings and effectively free. `title_es` also becomes
available for display and highlighting. `attr_t_*` is the only one with real
size risk, and it is dynamic, so a tenant that abuses it can be capped in the
registry rather than by leaving every tenant broken.

🔴 **Lane C is the lane that actually triggers the reconstruction path**, so this
must be settled before Lane C starts. Given constraint 3, settling it later
means another rebuild — which is why it is in the §J batch and not deferred.

### C · The 41 model attributes that never reach the index

Listed in `docs/CAPABILITIES.md`. For each: map it, or record why not. Eight of
them were invisible until the manifest was fixed, and three — `is_variant_axis`,
`facetable`, `searchable` — are the attribute policy a merchandiser authors and
the mapper throws away, which is the gap the registry exists to close.

Two more, `scope.effective_from` and `scope.effective_to`, are **declared in
`managed-schema.xml` and populated by nothing**. Product-level scheduling looks
supported at the model, the mapper and the schema, and does nothing at any of
them.

**Decision: populate them in Lane A.** The schema fields already exist and are
`y·y·y`, so this costs a mapper line and no rebuild. Campaign scheduling on
*pages and rules* is shipping and lives in Postgres; product-level effectivity
is a different thing and the product page currently claims neither. Populating
is cheaper than deleting and removes a lie from three layers at once.

**Triage for the remaining 41**, so Phase 4 has an order rather than a list:

| Group | Fields | When |
|---|---|---|
| 🟢 **Phase 4, first** | `short_desc`/`long_desc` (§I), `features`, `manufacturer` | measured: +0.042 nDCG@10 |
| 🟢 **Phase 4, first** | `is_variant_axis`, `facetable`, `searchable` | the registry's whole purpose |
| 🟢 **Phase 4** | `rating_avg`, `rating_count`, `purchases_30d`, `images[].variant_axis_value` (swatch), `currency`, `list_price` | ordinary projection gaps |
| 🟡 **Phase 4, needs §F first** | `inventory_by_location` | projecting it naively is the 1-billion-field bomb |
| 🟡 **Phase 8 (Lane C)** | all 6 `relationships.*`, `bundle_components` | the fields are useless until something keeps them fresh |
| 🟡 **Lane A mapper line** | `effective_from`, `effective_to`, `lead_time_days`, `country_of_origin`, `channel_visibility`, `state_restrictions` | cheap, no rebuild |
| ⚪ **Deliberately never** | `pinned_for_queries`, `buried_for_queries` (rules engine owns them), `meta.provenance`, `meta.enrichment`, `media_hash`, `images[].url`/`role`/`alt_text` (display, carried in `display_min_s`), `identity.upc`/`mpn`/`legacy_id` (nobody searches them yet), `scope.locale`, `derived.auto_tags`, `completeness_score`, `embargo_until` | record and move on |

### D · Which fields split in two — RESOLVED

Exactly one field needs splitting today, and one more was a candidate and is not.

| Field | Split? | Derived half |
|---|---|---|
| `price_grp_f_*` | ✅ **yes** | `price_flt_f_*` (`y·n·y`, Lane A) — see §H |
| `inv_total_i` / `availability_s` | ✅ **already split** | `availability_s` is the derived half — see §G |
| `rating_bayes_f` | ❌ **no** — just make it indexed | ratings are slow-moving; a split would be two fields to keep consistent for no gain |
| `views_30d_i` | ❌ **no** | nobody filters on view count; sort-only is correct |

The rule the registry should encode: **split only when a field is filterable AND
updated faster than the Lane A cadence.** Two fields that must agree are a
consistency bug waiting to happen, so the bar for creating a pair is high.

### E · 🔴 Model gaps — fields that do not exist at all

**Nothing in the current plan owns these.** Every phase operates on the model →
index projection, so no registry work can project a field the CPD does not have.

**Decision: they need a phase of their own — "Phase 3b · model extension" —
sequenced by which vertical is sold first**, which is a commercial call, not a
technical one. The registry (Phase 4) can then govern them from day one instead
of being retrofitted twice.

| Priority | Fields | Unblocks | Why this rank |
|---|---|---|---|
| **1** | `variant_rank_i`, `parent_rep_score` | flat variant grouping | Variant-as-document is **already decided and pinned**, and DeepSeek says it *requires* both. Without `parent_rep_score` a product group ranks by whichever variant sorts first. This is a defect in a decision already taken, not a new feature. |
| **2** | the 7 UoM fields | B2B industrial **and** grocery | Two verticals, one model change. `price_per_base_f` is also the only honest way to filter "cheapest per 100g". |
| **3** | review text, FAQ/Q&A | review search | The catalogue marks both 🔴, and §I shows description text is the highest-value relevance lever measured so far. Review text is more of the same. |
| **4** | contract pricing | B2B | Needs UoM (2) first; the index side is already decided (tiers + hydration). |
| **5** | warranty, hazmat, prescription, age | compliance HARD filters | Regulatory, so they cannot be approximated — but they gate verticals we are not selling yet. |
| **6** | cost, margin, tax class | merchandising and finance | Wanted, never blocking. |
| **7** | condition, supplier/seller | marketplace | One vertical, furthest out. |
| **8** | dimensions, weight class | shipping, furniture | As above. |
| ⏸️ | fitment | auto parts | **PARKED** (Ajay, 2026-08-15). Nothing depends on it. |

🔴 **Rank 1 is not optional.** It is the only row that fixes something already
broken rather than adding something absent, and it costs two fields.

| Missing | Blocks |
|---|---|
| Review text, FAQ/Q&A | review search; the catalogue marks both 🔴 |
| The 7 UoM fields (`uom_sell_s`, `uom_base_s`, `uom_to_base_f`, `base_qty_f`, `price_per_base_f`, `price_per_sell_f`, `unit_price_basis_s`) | B2B industrial **and** grocery |
| Contract pricing | B2B |
| `variant_rank_i`, `parent_rep_score` | flat variant grouping — DeepSeek says variant-as-document *requires* both |
| cost, margin, tax class | merchandising and finance reporting |
| warranty, hazmat, prescription, age | compliance HARD filters |
| condition, supplier/seller | marketplace |
| dimensions, weight class | shipping, furniture |
| fitment | auto parts — ⏸️ PARKED, out of scope |

### F · 🔴 The scale rule — no attribute ships without a scale decision

**An attribute may not be projected until its behaviour at 1M SKUs is decided
and written down here.** This exists because the registry makes it *easy* to
project everything, and two attributes in the model are actively dangerous:

- **`availability.inventory_by_location`** — projecting it naively gives one
  dynamic field per location. Gemini: 1,000 stores × 1M SKUs = **1 billion
  docValues fields**, JVM heap exhaustion, and 1,000 docValues files to merge
  per segment. Both consults independently said do not. Choose regional
  aggregation (`qty_region_*`) or a multi-valued `stores_in_stock_mv`, and
  hydrate exact per-store stock after retrieval.
- **`taxonomy.position_in_category`** — already `pos_i_{cat}`, one dynamic field
  per category. DeepSeek flags the same explosion at 200 categories.

Also carrying scale warnings from the consults: `category_paths`, `tags` and
`certifications` as unbounded multi-valued facets.

---

## G · The availability split — RESOLVED

**Keep the split.** `inv_total_i` (`n·n·y`) stays the Lane B truth;
`availability_s` (`y·y·y`) stays the filterable field, derived in Lane A.

But keep it for the **right reason**, which is not the one the consult gave.
DeepSeek argued `inv_total_i` "is `I=n` so it cannot be filterable". That is
false — a docValues-only field can be filtered with `{!frange}`. Gemini said so
and proposed dropping `availability_s` entirely.

The real trade:

| | staleness | filter cost at 1M |
|---|---|---|
| Derived `availability_s` | Lane A cadence | index lookup, ~free |
| `{!frange l=1}inv_total_i` | **zero** | **linear docValues scan, every query** |

A per-query linear scan over a million values is a worse failure than a stale
badge, and it is paid on every search rather than on stock changes. So: split.

Three conditions on keeping it, all from the consults and all real:

1. **Lane A must derive `availability_s` continuously, not in the nightly
   batch.** Target staleness < 30s. Otherwise ghost stock is a real defect, not
   a theoretical one.
2. **`availability_s` is a derived enum, not a boolean** —
   `in_stock | low_stock | out_of_stock_backorderable | out_of_stock | preorder |
   discontinued`. `backorderable` has nowhere else to live.
3. **`inv_total_i` and `availability_s` must never appear in the same update.**
   The `patch()` guard now enforces exactly this: `availability_s` is not
   in-place updatable, so a mixed patch raises.

🔴 **Still to measure before 1M:** the actual cost of `{!frange}` at scale. If it
is cheap, condition 1 gets easier. Nobody has measured it.

---

## H · Price — SPLIT, and the currency gap

`price_grp_f_*` is `n·n·y`. It must support a **range filter** ("under £50"),
**sort**, **display**, and **minute-level updates**. Those cannot coexist in one
field.

**Decision — two fields per price group:**

| Field | I·S·D | Lane | Job |
|---|---|---|---|
| `price_grp_f_*` | `n·n·y` | **B** | fast-lane truth, in-place, sort |
| `price_flt_f_*` | `y·n·y` | **A** | range filter and facet, derived |

The filter field lags the fast lane by one Lane A cycle. That is acceptable for
a price *filter* and unacceptable for a price *display*, so display reads the
in-place field. Say so in the registry, or someone will filter on the stale one.

🔴 **Two gaps this exposes, neither of them a policy question:**

- **`currency` is not in the index at all.** A multi-currency catalogue cannot be
  filtered or even correctly displayed. Add `currency` (`y·y·y`), Lane A.
- **`list_price` never survives.** The mapper emits `sale_price or list_price`,
  so one number per group. A strike-through price is impossible from the index.
  Add `list_grp_f_*` alongside, or accept display-time hydration from Postgres
  and write that down.

Contract pricing stays out: tiers or price groups in the index, exact contract
price hydrated for the rendered page only. Both consults agree, and it needs
model fields we do not have (§E).

---

## I · Add `desc_en` — the highest-value single change

Not a policy correction: a new field, and the measurement in this document says
it is worth **+0.042 nDCG@10**, more than the cross-encoder reranker earns for
150ms of latency.

| Field | I·S·D | Lane | Job |
|---|---|---|---|
| `desc_en` | `y·n·n` → **`y·y·n`** | A | description search |

`stored=true` for the same reason as `title_es`: a TextField cannot take
docValues, and an unstored one dies on reconstruction. Ship it stored the first
time, because §3 means changing it later costs a rebuild.

Recommended `qf`: `title_en^3 brand_text desc_en^0.5`.

---

## J · The rebuild — ✅ SHIPPED 2026-08-16

Constraint §3 is the scheduling constraint for this whole document: an `I·S·D`
change is a blue/green rebuild with a write outage, not a schema edit. So every
decision above that alters a field's flags landed in **one** rebuild.

**Result:** 43 fields emitted (was 37) · 7 unfilterable (was 8) · **36 model
attributes dropped (was 41)** · lexical nDCG@10 **0.1801 → 0.2218** with
`qf=title_en^3 brand_text desc_en^0.5`.

**The batch, as shipped:**

| Change | Field | Reason |
|---|---|---|
| `stored=true` | `title_es`, `brand_text`, `attr_t_*` | survive reconstruction — blocks Lane C |
| `docValues=false` | `display_min_s`, `content_hash` | inherited bloat, never used |
| `y·n·y` | `rating_bayes_f` | make "4+ stars" filterable |
| new `y·n·y` | `price_flt_f_*` | filterable price |
| new `y·y·y` | `currency` | multi-currency |
| new `y·y·n` | `desc_en` | +0.042 nDCG@10 |
| comment fix | `nterms_i` | the schema says nothing populates it; something does |
| new `y·y·y` | `effective_from`, `effective_to` | declared and populated by nothing; a mapper line, no rebuild needed |

⚠️ **One correction found during the rebuild.** `desc_en` shipped
`multiValued="true"` rather than as one joined string. Joining `short_desc` and
`long_desc` made neither individually traceable — the capability manifest still
reported both as dropped, because it matches whole values. Multi-valued is also
better Solr: `positionIncrementGap` stops a phrase matching across the seam
between two descriptions. Relevance is unchanged (0.2218 vs 0.2223 joined).

⚠️ **`currency`, `price_flt_f_*` and `rating_bayes_f` are shipped but unexercised.**
ESCI carries no prices and no ratings, so all three are empty in the dev index.
Their flags are verified against the live schema; their behaviour is not.

**Not in the batch, deliberately:** `pos_i_*`, `category_paths`, `attr_ms_*` and
`inventory_by_location` all carry scale warnings (§F) but no scale *measurement*.
Changing them on a guess costs a rebuild and buys nothing. Measure at 250k
documents first, then batch them together.

**Order of operations:**

1. ✅ **Rebuild — done.** Lane C is unblocked and the relevance win is in.
2. **Registry (Phase 4)** now projects into the corrected schema.
3. **Lane B (Phase 6)** is unblocked: after this rebuild the only in-place
   targets are `inv_total_i`, `price_grp_f_*`, `views_30d_i` and
   `manual_boost_f`, and `SolrAdapter.patch()` enforces exactly that set.

---

## Measured: what indexing descriptions is worth

*Measured 2026-08-15 · 4,998 ESCI products · 5,482 human judgements · 191
queries · lexical only, `match_mode=all_partial`, `rows=10`.*

| `qf` | nDCG@10 | delta |
|---|---|---|
| `title_en^3` *(today)* | 0.1801 | — |
| `title_en^3 brand_text` | 0.1833 | +0.003 |
| `title_en^3 desc_en` | 0.2178 | **+0.038** |
| `title_en^3 desc_en^0.5` | 0.2183 | **+0.038** |
| `title_en^3 brand_text desc_en^0.5` | **0.2223** | **+0.042** |

🟢 **Indexing descriptions is worth +0.042 nDCG@10, a +23% relative gain.** For
comparison, the cross-encoder reranker was measured at **+0.035** and judged
worth wiring at a cost of 112ms -> 266ms per query. This costs one field and no
query-time latency. **It should lead Phase 4, not follow it.**

Descriptions are near-weight-insensitive (0.5 and 1.0 score within 0.0005), so
this is not a tuning artefact. Brand contributes almost nothing on its own
(+0.003) and a little alongside descriptions.

⚠️ **Three honest caveats.**

1. **The absolute numbers do not match the 0.527 recorded in `CLAUDE.md`.** That
   figure comes from a different configuration whose field set and parameters
   are not written down anywhere. This measurement fixes `qf`, `match_mode` and
   `rows` explicitly and varies only the field under test, so the **delta** is
   sound; the absolute level is not comparable to the documented table until
   someone reconciles the two setups. Do that before quoting either.

2. **`tools/eval_configs.py` is the wrong instrument and `CLAUDE.md` points at
   it.** It scores the *authored* judged set -- 15 queries over 40 products --
   and returns vector 0.895 vs lexical 0.689, reproducing the **exact +0.206
   gap this repo has already retracted** as "an exam written around the
   candidate". The convention "ranking changes must move nDCG@10
   (`tools/eval_configs.py`)" should name a tool that reads
   `judged_set_esci.json`.

3. **What was indexed is ESCI's `product_bullet_point`, mapped to
   `content.short_desc` and capped at 400 characters.** `long_desc` is empty in
   this corpus, so the gain from a genuine long description is unmeasured and
   is probably larger. The plan assumed `long_desc`; the data is in
   `short_desc`.


---

## Measured: autocomplete latency

*Measured 2026-08-16 · 4,998 ESCI products · Apple Silicon dev machine, local
Solr 10 · caches warmed, ten prefixes including two multi-word.*

| | ms |
|---|---|
| median | **0.5** |
| p90 | 0.6 |
| max | 0.6 |

Comfortably inside a search box's budget — a suggester slower than ~50 ms is
unusable, and this is two orders of magnitude under it.

⚠️ **Every prefix returned exactly 8 suggestions, which is the limit.** That is
the signature of a query matching everything, so it was checked rather than
recorded: `bath` returns bathing products, `gard` returns garden products, and
`zzzznotathing` returns **zero**. The uniform 8 is a 4,998-product corpus in
which every real prefix has at least eight matches, not a broken filter.

🔴 **4,998 documents is not a scale test.** The query is a filtered lexical
lookup with `rows=8`, so it should stay cheap, but this number says nothing
about 1M SKUs and must not be quoted as if it did. Re-measure before any claim
at scale.


---

## Measured: agent-shaped queries

*Measured 2026-08-16 · 191 ESCI queries · 5,482 human judgements · lexical,
`all_partial` two-pass, `title_en^3 brand_text desc_en^0.5`.*

The market moved to agent traffic in 2026 and nobody knows how their engine
handles it. Agent queries are longer, conversational and constraint-bearing;
ours are measured on 6.2-word human queries.

| phrasing | words | nDCG@10 | delta |
|---|---|---|---|
| as the shopper typed it | 6.2 | **0.441** | — |
| "I am looking for …" | 10.2 | 0.413 | −0.029 |
| "what is the best … to buy right now" | 14.2 | 0.412 | −0.030 |
| "can you find me a good … that is well reviewed" | 16.2 | 0.377 | −0.064 |
| "show me options for … as a gift" | 16.2 | 0.439 | −0.003 |
| "I need … reliable and reasonably priced" | 14.2 | **0.506** | **+0.065** |

🟢 **Conversational phrasing costs between −0.064 and +0.065.** The pipeline
handles agent-shaped queries without a change, and the wordiest phrasing loses
about 15% relative. One phrasing scores *higher*, which is not a fluke to build
on: a longer query gives `any` more chances to match a judged-relevant product.

### 🔴 The first version of this measurement said 0.000, and was wrong

The harness passed `all_partial` straight to the adapter. **`all_partial` is two
passes and the adapter does not know that** -- `RetrieveStage` requires every
term and only loosens to `any` on zero results, because "retry with a looser
rule" is a policy decision that lives in the pipeline.

So the harness measured a single strict pass: a 16-word query demanding every
conversational filler word appear in a product title, which returns nothing.
nDCG 0.000 on every phrasing, and the number was an artefact of the harness
rather than a property of the system.

**This is the "test the path prod runs" rule, and it nearly produced a false
alarm of the worst kind** -- a catastrophic, memorable, wrong number.

### ⚠️ It also explains an open discrepancy

The description measurement recorded above (0.1801 → 0.2218) used the same
single-pass harness. Both baseline and treatment used it, so the **delta of
+0.042 stands** -- but the absolute figures understate the real pipeline, which
scores 0.441 on the same corpus through the two-pass path.

That resolves the note above that these numbers "do not match the 0.527 recorded
in CLAUDE.md". They were measuring one pass of a two-pass mode.

**Anything quoting an absolute nDCG must state which path it measured.**
