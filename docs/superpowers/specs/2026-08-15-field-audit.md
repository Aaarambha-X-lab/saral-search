# Field audit — what each field must support, and what that forces

Lane B is blocked on this document. Nothing in `2026-08-15-indexing-steps.md`
past step 1 can start until every row below carries a decision.

**Generated, not authored.** The table came from the live schema via the snippet
in `docs/superpowers/plans/2026-08-15-indexing-truth-and-write-path-safety.md`
(Task 10). Regenerate it rather than hand-editing; `docs/CAPABILITIES.md` is the
companion record of what the index holds today.

**How to fill it in.** For each field, answer *what must it support* — searched,
filtered, faceted, sorted, displayed, updated at high frequency — and derive
`I·S·D` from that answer rather than from what is there today.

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
| `attr_b_boxed` | y·y·n | no | yes | | |
| `attr_f_weight` | y·y·y | no | yes | | |
| `attr_i_size` | y·y·y | no | yes | | |
| `attr_s_colour` | y·y·y | no | yes | | |
| `availability_s` | y·y·y | no | yes | | |
| `badges` | y·y·y | no | yes | | |
| `brand_exact` | y·y·y | no | yes | | |
| `brand_text` | y·n·n | no | 🔴 **NO** | | |
| `catalog_id` | y·y·y | no | yes | | |
| `category_paths` | y·y·y | no | yes | | |
| `channel` | y·y·y | no | yes | | |
| `content_hash` | y·y·y | no | yes | | |
| `display_min_s` | n·y·y | no | yes | | |
| `entitlement_tokens` | y·y·y | no | yes | | |
| `exclude_from_search_b` | y·n·y | no | yes | | |
| `gtin` | y·y·y | no | yes | | |
| `id` | y·y·y | no | yes | | |
| `image_vector` | y·y·n | no | yes | | |
| `inv_total_i` | n·n·y | yes | yes | | |
| `manual_boost_f` | n·n·y | yes | yes | | |
| `market` | y·y·y | no | yes | | |
| `nterms_i` | n·n·y | yes | yes | | |
| `pos_i_txcat` | y·y·y | no | yes | | |
| `price_grp_f_default` | n·n·y | yes | yes | | |
| `price_grp_f_trade` | n·n·y | yes | yes | | |
| `primary_category` | y·y·y | no | yes | | |
| `product_id` | y·y·y | no | yes | | |
| `rating_bayes_f` | n·n·y | yes | yes | | |
| `record_type` | y·y·y | no | yes | | |
| `rollup_key` | y·y·y | no | yes | | |
| `site_id` | y·y·y | no | yes | | |
| `sku` | y·y·y | no | yes | | |
| `tenant_id` | y·y·y | no | yes | | |
| `text_vector` | y·y·n | no | yes | | |
| `title_en` | y·y·n | no | yes | | |
| `variant_id` | y·y·y | no | yes | | |
| `views_30d_i` | n·n·y | yes | yes | | |

---

## Decisions this document must reach

### A · The 8 emitted fields that are not indexed

Is each genuinely sort/display-only, or an accident? The interesting case is
`price_grp_f_*`: price filtering runs as a docValues scan rather than an index
lookup, which is fine at 5k documents and is one of the first things both
consults expect to break at scale.

### B · The 3 fields still exposed to reconstruction

`title_es`, `brand_text`, `attr_t_*`. All TextFields, which **cannot take
docValues**, so the only fix is `stored=true` — and that costs index size.
`exclude_from_search_b` was fixed on 2026-08-15 because BoolField can take
docValues; these three cannot.

🔴 **Lane C needs atomic updates for relations, so it is the lane that will
actually trigger the reconstruction path.** This must be settled before Lane C
starts, not during it. Given constraint 3, settling it later means a rebuild.

### C · The 41 model attributes that never reach the index

Listed in `docs/CAPABILITIES.md`. For each: map it, or record why not. Eight of
them were invisible until the manifest was fixed, and three — `is_variant_axis`,
`facetable`, `searchable` — are the attribute policy a merchandiser authors and
the mapper throws away, which is the gap the registry exists to close.

Two more, `scope.effective_from` and `scope.effective_to`, are **declared in
`managed-schema.xml` and populated by nothing**. Product-level scheduling looks
supported at the model, the mapper and the schema, and does nothing at any of
them. Decide whether it is a feature or a deletion.

### D · Which fields split in two, and what the derived half is called

Every attribute that is both filterable and high-velocity. Name both halves here
so the registry projects them consistently.

### E · 🔴 Model gaps — fields that do not exist at all

**Nothing in the current plan owns these.** Every phase operates on the model →
index projection, so no registry work can project a field the CPD does not have.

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
