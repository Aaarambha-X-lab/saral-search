# Anvi Search — Indexing, Partial Updates & Blue/Green Projection Reference

> **100% Source-Verified Specification.** Drawn directly from `src/csearch/feed/`, `src/csearch/fragments/`, `src/csearch/enrich/`, `src/csearch/index/`, and `ops/solr/configsets/catalog/conf/managed-schema.xml`.

## 1. The Core Storage Law

> **PostgreSQL 17 is the single Source of Truth. The search index (Apache Solr 10 today; OpenSearch 3 on the dual-engine roadmap) is a disposable projection.**

Every catalog claim from upstream enterprise systems (`PIM`, `ERP`, `WMS`, `DAM`) is validated, version-checked, and persisted in PostgreSQL **before** any projection reaches the search engine. If a search cluster is wiped or upgraded, the entire index is rebuilt deterministically from PostgreSQL with zero upstream re-exports.

---

## 2. Why Anvi Has 4 Distinct Indexing Paths (Not One)

Different commerce fields move at **wildly different velocities** and require different Lucene storage flags (`indexed`, `stored`, `docValues`). Putting a flash-sale stock tick through full multi-source assembly and 384-d ONNX neural embedding wastes 99% of CPU; conversely, sending a text attribute through a fast-lane patch corrupts Lucene documents.

| Indexing Lane | API / CLI Trigger | Target Data & Velocity | Touches Postgres? | Runs ONNX Embedder? | Engine Write Mechanism | Safety & Monotonic Guard |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Lane A · Multi-Source Catalog & Fragment Ingestion** | `POST /feed/{domain}` (`catalog`, `pricing`, `inventory`, `media`, `analytics`) | Titles, descriptions, taxonomy, attributes, media, base price groups (minutes to hours). | **Yes** (`fragments` + `orphan_fragments` + `attribute_type_ledger`) | **Yes, Hash-Gated** (`content_hash` SHA-256 skips ONNX if text is unchanged) | Full document projection (`cpd_to_solr_doc` → `IndexAdapter.upsert` + `commit`). | Per-`(tenant, key, source, domain)` `source_version` monotonic guard + per-domain `PrecedenceConfig` (`pim > erp > wms`). |
| **Lane B · Fast-Lane In-Place Partial Update** | `POST /price/{domain}` *(and upcoming Kafka `anvi.fastlane.v1`)* | High-frequency price ticks (`price_grp_f_*`), stock counts (`inv_total_i`), 30-day velocity (`views_30d_i`), variant rank (`seconds to sub-second`). | **Watermark Only** (`fast_lane_watermarks` atomic SQL `ON CONFLICT ... WHERE version > current`) | **Never** (`0 ms` ML cost) | **True In-Place `docValues` Mutation** (`SolrAdapter.patch` → `{"set": v}` on `indexed=false, stored=false, docValues=true` fields). | Two-layer fail-closed guard: `FAST_LANE_FIELDS` allowlist + live schema `FieldFlags.in_place_updatable` check (`NotInPlaceUpdatableError`). |
| **Lane C · Dependency-Driven Relation & Bundle Patching** | `POST /relations` *(and upcoming Kafka `anvi.relations.v1`)* | Component stock crossing `0 ↔ >0` affecting parent bundle buyability (`availability_s`). | Reads `bundle_dependencies` table | **Never** | **Guarded Full Atomic Reconstruction** (`SolrAdapter.atomic_update` on `availability_s`). | **Zero-Boundary Rule** (ignores `54 → 53` ticks; fires *only* on `>0 ↔ 0`) + `survives_reconstruction` schema audit across every concrete field. |
| **Lane D · Zero-Downtime Blue/Green Full Reindex** | `POST /admin/reindex` or `/workbench/indexing/` | Schema migrations, analyzer updates, full projections from PostgreSQL (`on-demand`). | Reads `fragments` + `attribute_registry` | **Yes** (batch-500 streaming assembly + preparation + ONNX enrichment) | Creates `<alias>_<epoch_ms>` collection → bulk upserts → verifies exact doc count → atomic `CREATEALIAS` swap. | **15% Delete-Ratio Quarantine Floor** (`max_drop_ratio=0.15`, `quarantined=True`) + live alias wipe refusal (`_refuse_to_wipe_a_live_alias`). |

---

## 3. Lane A Deep Dive: 12-Step Multi-Source Fragment Assembly & Preparation

Retail product data rarely arrives as one clean JSON object—`PIM` owns titles and attributes, `ERP` owns list/trade pricing, and `WMS` owns warehouse stock, often arriving **out of order**.

```mermaid
flowchart LR
    IN["<b>1 · POST /feed/{domain}</b><br/>source_id · batch_id · records[]"]
    SRC["<b>2 · UnknownSource Check</b><br/>Refuses unconfigured `source_id`<br/>(prevents silent tie-loss)"]
    VAL["<b>3 · Per-Record Validation</b><br/>Bad row logged in `rejected[]`;<br/>sibling rows continue"]
    ORPH{"<b>4 · Catalog Exists?</b><br/>If domain != catalog<br/>& no catalog yet"}
    PARK["Park in `orphan_fragments`<br/>(zero data loss during backfill)"]
    PUT["<b>5 · Monotonic Store Write</b><br/>`fragments` accepts iff<br/>`source_version > current`<br/>(else `dropped_stale += 1`)"]
    REPLAY["Replay any parked orphans<br/>once `catalog` arrives"]
    ASM["<b>6 · Precedence Assembly</b><br/>Merge claims per domain<br/>(`pim > erp > wms`) → `CPD`"]
    PREP["<b>7–9 · DocumentPreparer</b><br/>Normalise keys/values + `colour_family`<br/>Zero-shot `product_type` classify<br/>Registry policy + `rollup_key` + completeness"]
    EMB["<b>10 · Hash-Gated ONNX</b><br/>384-d `multilingual-e5-small`<br/>Skipped if `content_hash` matches"]
    LEDGER["<b>11 · Attribute Type Ledger</b><br/>Locks first-seen type (`attr_i_` vs `attr_s_`)<br/>so `size=10` & `size='10.5'` never split"]
    SOLR["<b>12 · Project & Commit</b><br/>`cpd_to_solr_doc` → `upsert()`"]

    IN --> SRC --> VAL --> ORPH
    ORPH -->|"No"| PARK
    ORPH -->|"Yes"| PUT --> REPLAY --> ASM --> PREP --> EMB --> LEDGER --> SOLR
```

### Key Data-Integrity Protections Built Into Lane A
1. **Orphan Parking & Automatic Replay (`orphan_fragments`)**: During initial ERP/WMS backfills, price or inventory fragments frequently arrive hours before the PIM catalog record. Dropping them loses prices; failing the batch blocks backfill. Anvi parks them in `orphan_fragments` and automatically replays them the instant the matching `catalog` fragment arrives (`orphan_count` is exposed at `GET /feed/orphans` and `/workbench/indexing/`).
2. **First-Seen Attribute Type Ledger (`attribute_type_ledger`)**: Without type locking, one feed sending `{"size": 10}` maps to `attr_i_size` while a later feed sending `{"size": "10.5"}` maps to `attr_s_size`—silently splitting one facet across two fields. `AttributeTypeLedger` locks the first-seen prefix per tenant and exposes any upstream type conflicts at `GET /schema/discovered`.
3. **The Price Split (`price_grp_f_*` vs. `price_flt_f_*`)**:
   - In Lucene/Solr, an **in-place updatable** field **must** declare `indexed="false" stored="false" docValues="true"`. Because it is `indexed="false"`, BKD point-tree range filters (`[20 TO 100]`) cannot use an index structure on it.
   - Anvi splits price projection cleanly in [`managed-schema.xml`](../ops/solr/configsets/catalog/conf/managed-schema.xml#L132-L139):
     - `price_grp_f_<group>` (`indexed=false, stored=false, docValues=true`): **Fast-lane display & sort truth**, mutable in single-digit milliseconds via Lane B.
     - `price_flt_f_<group>` (`indexed=true, stored=false, docValues=true`): **Indexed BKD range-filter companion**, refreshed on Lane A cycles.
   - Furthermore, `_display_price()` in `src/csearch/index/mapping.py` strictly selects the `"default"` public price group (using `sale_price or list_price`) so B2B `"trade"` contract prices never leak onto public cards due to JSON array ordering.

---

## 4. Lane B Deep Dive: Fast-Lane In-Place `docValues` Partial Indexing

Implemented in [`src/csearch/feed/fast_lane.py`](../src/csearch/feed/fast_lane.py) + [`src/csearch/feed/watermark.py`](../src/csearch/feed/watermark.py) + [`SolrAdapter.patch()`](../src/csearch/index/solr.py#L110-L139).

### Why Naive Atomic Updates Corrupt Search Indices
In Apache Solr, sending `{"id": "SKU-1", "some_indexed_field": {"set": "val"}}` forces Solr to **reconstruct the entire document** internally rather than mutating columnar `docValues` in place. Any schema field without `stored="true"` or `docValues="true"` is **silently wiped** during reconstruction (for example, un-hiding a product whose `exclude_from_search_b` flag lacked `docValues`, or dropping unstored text copyFields).

### Anvi's Two-Gate Fast-Lane Architecture
1. **Domain Allowlist (`FAST_LANE_FIELDS` & `FAST_LANE_PREFIXES`)**:
   Only `price_grp_f_*`, `inv_total_i`, `views_30d_i`, `variant_rank_i`, and `parent_rep_score_f` are admitted into Lane B. Even though `manual_boost_f` is also `docValues`-only, an ERP price feed is forbidden from touching merchandising boosts.
2. **Cross-Worker Atomic PostgreSQL High-Water Mark (`WatermarkStore.admit`)**:
   Executes a single atomic `INSERT INTO fast_lane_watermarks ... ON CONFLICT (tenant_id, doc_id) DO UPDATE SET source_version = EXCLUDED.source_version WHERE fast_lane_watermarks.source_version < EXCLUDED.source_version RETURNING doc_id`. Two concurrent workers processing out-of-order updates can **never** overwrite a newer price with a stale replay.
3. **Live Schema Introspection Guard (`FieldFlags.in_place_updatable`)**:
   `SolrAdapter.patch()` inspects the live Solr schema flags (`indexed == False and stored == False and docValues == True`). Any field violating in-place requirements raises `NotInPlaceUpdatableError` immediately (fail-closed) rather than triggering a destructive document reconstruction.

---

## 5. Lane C Deep Dive: Zero-Boundary Bundle & Relation Updates

Implemented in [`src/csearch/feed/relations.py`](../src/csearch/feed/relations.py).

- **The Problem**: A kit or furniture bundle depends on 5 component SKUs. Warehouse stock ticks constantly (`120 → 119 → 118`), and `availability_s` (`in_stock` / `out_of_stock`) must be `indexed="true"` so storefronts and AI agents can filter out unbuyable products—meaning it **cannot** use a `docValues`-only in-place patch.
- **The Zero-Boundary Solution**:
  - `RelationLane` tracks each component's boolean `in_stock` side of the zero boundary (`quantity > 0`).
  - Ticks from `120 → 119` or `0 → 0` increment `ticks_ignored` and make **zero** search-engine writes.
  - **Only** when a component crosses `>0 → 0` or `0 → >0` (`boundary_crossings = 1`) does `RelationLane` look up dependent bundles in PostgreSQL (`bundle_dependencies`) and call `SolrAdapter.atomic_update()`.
  - Before issuing the atomic update, `SolrAdapter.atomic_update()` verifies `resolve_flags(spec, types).survives_reconstruction` across **every** concrete field in `managed-schema.xml` (`title_es`, `brand_text`, `attr_t_*`, `text_vector`, and `exclude_from_search_b` all carry `stored="true"` or `docValues="true"` so zero fields are lost).

---

## 6. Lane D Deep Dive: Blue/Green Verify-Before-Swap Reindexing & Quarantine

Implemented in [`IngestService.reindex()`](../src/csearch/feed/service.py#L298-L365).

```mermaid
sequenceDiagram
    participant Op as Operator / POST /admin/reindex
    participant PG as PostgreSQL 17 (fragments)
    participant S_OLD as Live Alias (catalog_live → catalog_live_100)
    participant S_NEW as Shadow Collection (catalog_live_200)

    Op->>PG: Load resolution_keys(tenant_id)
    Op->>S_OLD: Check live tenant doc count
    alt Shrink > max_drop_ratio (15%) & allow_shrink=False
        Op-->>Op: QUARANTINE! Return HTTP 409 (quarantined=True)<br/>Live alias untouched
    else Safe document count
        Op->>S_NEW: CREATE shadow collection `catalog_live_<epoch_ms>`
        loop Batches of 500 keys
            PG->>Op: Assemble CPD + DocumentPreparer + Hash-Gated ONNX
            Op->>S_NEW: Bulk upsert(500 docs)
        end
        Op->>S_NEW: Commit & Verify (`numFound == projected`)
        alt Verification Passes
            Op->>S_OLD: Atomic `CREATEALIAS` `catalog_live → catalog_live_200`
            Op-->>Op: Return HTTP 200 (`swapped=True`)
        else Verification Fails
            Op-->>Op: Abort swap! `catalog_live_100` keeps serving uninterrupted
        end
    end
```

### Three Production Outage Classes Prevented by Lane D
1. **Truncated Upstream Export Outage (`15%` Quarantine Floor)**: If an upstream PIM job crashes halfway and truncates a 100,000-SKU catalog down to 12,000 SKUs, `reindex()` detects the `88% > 15%` drop ratio, sets `quarantined=True`, refuses to swap the alias, and returns HTTP `409` until an administrator explicitly passes `allow_shrink=True`.
2. **Silent Empty Build Swap (`_verify`)**: Queries `rows=0` on the shadow collection after commit and requires exact document-count parity (`total == report.projected`) before calling `swap_alias()`.
3. **Accidental Live Alias Wipe (`_refuse_to_wipe_a_live_alias`)**: Because Solr resolves aliases on **writes** as well as reads, running a bulk loader with `delete_by_query(*:*)` against an alias name or its active target collection would empty live production search. `tools/load_esci.py` queries `LISTALIASES` first and exits immediately if the target is either an active alias or pointed to by one.

---

## 7. Next Evolution on the Roadmap (`docs/ROADMAP.md` Pillar 2 & Pillar 3)

- **Kafka / Redpanda 3-Lane Streaming Consumer (`RM-06`, `RM-07`)**: Connects `anvi.catalog.v1` → Lane A, `anvi.fastlane.v1` → Lane B (with `250ms–1s` windowed `doc_id` coalescing + batched `patch_many()`), and `anvi.relations.v1` → Lane C, routing malformed or non-updatable records to `anvi.dlq.v1`.
- **Dual-Engine `OpenSearch3Adapter` (`RM-09`)**: Maps Lane A to `/_bulk`, Lane D to atomic `POST /_aliases`, and Lane B to windowed-compacted `/_bulk` `update` (`detect_noop: true`)—solving the fact that OpenSearch 3's native `ingestion-kafka` pull plugin rejects partial `update`/`upsert` actions.
