# Indexing: the steps, the lanes, and where ML actually belongs

Synthesised from everything produced on 2026-08-15: the capability manifest
(generated, not asserted), the attribute catalogue across eleven verticals, the
commerce-indexing consults, and what we verified in the schema.

**Indexing only.** Nothing here is about query.

---

## What forces the design

Four measured facts and five domain axes.

| Measured | |
|---|---|
| Canonical model leaf attributes | **72** |
| Emitted Solr fields | **43** *(was 37 before the 2026-08-16 rebuild)* |
| Model fields that never reach the index | **36** *(was 41)* |
| Emitted fields that cannot be filtered | **7** *(was 8)* |
| `availability_s` | `y·y·y`, but `indexed`+`stored` → **not in-place updatable** |
| Fields destroyed by an atomic update | **0** *(was 4; all fixed in the rebuild)* |
| Schema has `_root_` / `_nest_path_` | **No** → block-join impossible today |

> **The 154 was wrong, and both consults were briefed on it.** An earlier
> version of this row read "Model attributes vs emitted Solr fields — 154 vs
> 37", and that sentence went verbatim into `tools/consult_indexing.py`. 154 is
> the **catalogue's** estimate of what a real commerce SKU should carry
> (`2026-08-15-attribute-catalogue.md`), not what our model holds. The row
> contradicted itself: 154 attributes emitting 37 fields would leave ~117
> unindexed, not 30.
>
> The 30 was wrong too. The capability manifest was hiding eleven gaps — five
> behind fixture value collisions, three because a boolean cannot be
> distinguished by value, three because the fixture never set them at all. The
> real figure is **41**, and it is generated: see `docs/CAPABILITIES.md`.
>
> ⚠️ Several of the consults' "critical" schema findings were aimed at that same
> bad data and are void: `tenant_id` docValues, `pos_i_{cat}` indexing, and the
> claim that the vectors are unstored. Each was already correct in the schema.

| Axis that differs by vertical | Range |
|---|---|
| Variant structure | 0 axes (books) → 2 (apparel) → N (industrial) |
| Pricing model | single · tiered · per-contract · **per UoM** · calendar |
| Velocity | static (books) · daily (apparel) · **real-time** (grocery, marketplace) |
| Identity key | SKU · GTIN · MPN+brand · ISBN · OEM · **fitment tuple** |
| Hard filters | prescription · age · hazmat · region — never overridable |

Today we have **one lane and eight steps**, and every one of these axes goes
through it identically. That is the whole problem.

**Status 2026-08-16:** three lanes, wired and reachable. Lane A runs twelve
steps through `DocumentPreparer`; Lane B is `POST /price/{domain}` with a
Postgres-backed watermark; Lane C is `POST /relations`, dependency-driven and
still deliberately unscheduled.

`tests/test_module_reachability.py` now fails the build when a module has no
caller in `src/`, because for one day every module above had none.

Still open: the registry has no HTTP surface and no workbench screen, so only
Python can configure one; the facet recommender is unbuilt; Lane C does variant
groups not at all; and the model gaps in the field audit's section E remain
unowned.

---

## Three lanes

Not two. Relations change on a different cadence from both catalogue and stock.

```
  LANE A · CATALOGUE          LANE B · PRICE & STOCK      LANE C · RELATIONS
  weekly → daily              minutes → seconds           on dependency change
  full projection             atomic update only          recompute + patch
  blue/green rebuild          no rebuild, no enrichment   no rebuild
```

### Lane A — catalogue (12 steps, was 8)

| # | Step | New? | ML? |
|---|---|---|---|
| 1 | Receive claim, validate payload | | |
| 2 | Monotonic guard — drop stale, **report what was dropped** | | |
| 3 | **Identity resolution** — per-vertical key: SKU / GTIN / MPN+brand / ISBN / OEM | 🆕 explicit | no — deterministic |
| 4 | Orphan park / replay | | |
| 5 | Precedence merge → canonical document | | |
| 6 | **Normalisation** — UoM conversion, unit canonicalisation (`16GB`=`16 GB`), colour → colour_family, size system | 🆕 | **no** — rules + lookup tables |
| 7 | **Classification** — product_type, attribute archetype | 🆕 | ✅ **e5 zero-shot** |
| 8 | **Attribute policy resolution** — registry says which attributes are searchable / facetable / filterable / sortable for THIS product type | 🆕 | no — registry lookup |
| 9 | **Derivation** — `rollup_key`, `dedup_key`, compliance flags, completeness score | 🆕 | no |
| 10 | Enrichment — content-hash gate → embedding → stamp | | ✅ existing |
| 11 | **Policy-driven mapping** → Solr fields (today it is hardcoded) | 🆕 | no |
| 12 | Blue/green build → verify → alias swap | | |

### Lane B — price and stock (4 steps)

1. Receive, validate
2. Monotonic guard
3. Identity resolution
4. **Atomic / in-place update** — no projection, no enrichment, no rebuild

✅ **Unblocked by the field audit (2026-08-16), gated on the §J rebuild.**
In-place needs `indexed=false stored=false docValues=true`. After the rebuild the
only in-place targets are `inv_total_i`, `price_grp_f_*`, `views_30d_i` and
`manual_boost_f` — `rating_bayes_f` deliberately gives up in-place to become
filterable, because ratings move slowly and "4+ stars" is a filter.

`availability_s` stays derived in Lane A, and the two must never be written in
one update. `SolrAdapter.patch()` now enforces exactly that: it refuses any field
that is not in-place updatable, and fails closed on unknown names.

### Lane C — relations (dependency-driven)

- **Bundle availability** — `bundle_dependency(component_sku, bundle_id)` in
  Postgres; a component crossing the zero boundary emits an outbox event that
  patches only the affected bundle documents. Not on every tick — only on the
  boundary.
- **Variant group membership** — a new variant changes its group's swatch set.
- ⏸️ **Fitment — PARKED (Ajay, 2026-08-15).** Auto parts is out of scope for
  now, so the part↔vehicle many-to-many relation is not a problem we have to
  solve. Noted for later: ACES/PIES is the industry standard feed, so importing
  it is solved; only the index representation would be open. **Nothing else in
  this document depends on it.**

---

## Where ML genuinely belongs

**Three places. Everything else is rules, lookups or statistics.**

| Where | What | Why ML |
|---|---|---|
| **Before ingest** (offline batch) | **Attribute extraction** from messy supplier text | The only job needing real reasoning. Local LLM, offline, human-reviewed. Never in the ingest path |
| **Step 7** (per product, cached) | **product_type + attribute archetype classification** | Zero-shot cosine against business-type descriptors using the e5 model **already loaded**. No training data, no new dependency, and the similarity scores are showable |
| **Step 10** | Embeddings | Already there, hash-gated |

**Where ML would be fashion, not value:**

- **Normalisation** — `16GB` → `16 GB` is a lookup table. An ML model here would be non-deterministic on a job that must be exact.
- **Identity resolution** — deterministic keys. ML would introduce false merges, and a wrong product merge is a catastrophic, silent data error.
- **Precedence** — configuration. The customer decides whose PIM beats whose ERP; a model must not.
- **Dedup** — 🔴 **UNRESOLVED.** Gemini says do not use `SignatureUpdateProcessorFactory` and dedupe in Postgres; DeepSeek says use it, and flags its own answer `[UNSURE]`. One vote each, with the uncertainty on the pro side. Decide with a measurement, not a preference.
- **Facet recommendation** — statistics (coverage, cardinality, entropy, selectivity), precomputed per category during Lane A so query time pays nothing. The reason is in `2026-08-15-attribute-registry-design.md`: there is no click data, so a model would be trained on nothing. *(An earlier version of this line credited the consults. Facet recommendation was not among the twelve questions asked, and the claim appears in none of the four consult files.)*

---

## Order of work

1. ✅ **Field audit — DONE 2026-08-16** (`2026-08-15-field-audit.md`). Every
   emitted field carries a decision. It resolved the availability split (keep it,
   but for the staleness-vs-scan-cost reason, not the false one), split price
   into a fast-lane and a filterable half, and found two fields carrying
   docValues they can never use.

   🔴 **It also added a step 0.** Three decisions change flags on EXISTING
   fields, and a docValues change cannot be made in a live collection — every
   write returns 400 until the collection is rebuilt. So they ship as **one
   blue/green rebuild** (§J), which also carries `desc_en`. Nothing else should
   touch the schema until that batch lands, and Phase 4 must not run before it:
   a registry projecting ~100 fields into today's schema bakes the same defect
   class in at three times the scale.
2. **Registry + policy-driven mapping** (steps 8 and 11) — replaces the hardcoded
   mapping. This is what lets the target schema's ~100 fields reach the index
   instead of 37, and closes the 41 model attributes dropped today.
3. **Normalisation and derivation** (steps 6 and 9) — unlocks UoM, colour
   families, rollup and dedup keys.
4. **Lane B** — atomic updates. Real-time verticals become possible.
5. **Classification** (step 7) — the first genuine ML addition.
6. **Lane C** — bundles and variant groups. Fitment is parked, so this lane is
   now small and well understood.

---

## Open, and honest

- **Per-contract pricing** at hundreds of contracts cannot be a field per
  contract. Either tiers plus post-retrieval hydration, or a different structure.
- 🟢 **DECIDED 2026-08-15: variant-as-document, flat. No nested blocks.** Both
  consults independently, for the same reason: an update to one child re-indexes
  the entire block, so a 30-variant product costs 31 writes for one stock
  change. Pinned by `tests/index/test_document_granularity.py`. Reversing it
  needs `_root_`/`_nest_path_`, a full reindex, and a rewrite of both the query
  parser and the ingest pipeline — which is why it is decided now rather than
  after the first customer.

  ⚠️ Two fields DeepSeek says flat variants still need, neither of which exists:
  `variant_rank_i` for collapse-sort order, and `parent_rep_score` — the best
  variant's score, used to rank the *group* on a results page. Without the
  second, groups rank by whichever variant happens to sort first.

- 🔴 **Per-tenant collections.** Both consults independently recommended
  collection- or core-per-tenant at 1M SKUs, and it is the only architectural
  recommendation they agreed on that appears nowhere in our design. Their
  objection is not security — it is noisy-neighbour segment merges, a shared
  `filterCache`/`documentCache`, and rebuild isolation. It interacts with
  `tests/api/test_isolation_boundary.py`, which proves isolation by route rather
  than by structure.

- 🔴 **The availability split was kept against a false premise.** DeepSeek
  argued for it on the grounds that `inv_total_i` is `I=n` and "cannot be
  filterable". That is wrong — a docValues-only field can be filtered, sorted
  and faceted, and Gemini said so explicitly. The split may still be right, but
  the trade is **staleness versus scan cost**, not capability. Gemini's
  alternative (`fq={!frange l=1}inv_total_i`, zero staleness) needs measuring at
  1M docs before this is settled. Note its suggested
  `fq=({!frange l=1}inv_total_i OR backorderable_b:true)` will not parse — local
  params bind only at the start of a query string.

- ⚠️ **What NOT to take from the consults.** DeepSeek's three-core topology
  rests on "merge Core B into Core A every 10 minutes". Solr's `MERGEINDEXES` is
  a Lucene `addIndexes`: it appends documents, it does not merge field values
  into a document with the same `uniqueKey`. The blueprint and its hardware plan
  do not stand up. Both models also gave HNSW tuning under Lucene's internal
  names (`M`, `efConstruction`, `efSearch`); Solr's `DenseVectorField` takes
  `hnswMaxConnections` and `hnswBeamWidth`, and our schema already declares
  `vectorDimension` and `similarityFunction` correctly on the fieldType.

- 🔴 **The plan closes projection gaps, not model gaps.** Every step above
  operates on the model → index projection, so nothing here can supply a field
  the CPD does not have. Absent from the model entirely: review text, the seven
  UoM fields, contract pricing, cost, margin, tax class, warranty, hazmat,
  condition, supplier/seller, fitment, dimensions — plus `variant_rank_i` and
  `parent_rep_score` above. Those need model changes, and no phase owns them.
- The consults answered field policy and document granularity **without seeing
  the attribute catalogue** — only a five-axis summary of it. Those two answers
  should be re-taken with the real inventory embedded.
