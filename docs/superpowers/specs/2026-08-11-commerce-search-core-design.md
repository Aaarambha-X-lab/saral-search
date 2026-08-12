# Commerce Search Platform — Core Design

- **Date:** 2026-08-11
- **Status:** DRAFT — awaiting review
- **Working name:** `saral-search` (placeholder; product targets US enterprise, name likely to change)
- **Author:** Ajay Agrawal, with Claude
- **Supersedes:** nothing. First design document.

---

## 0. Stated assumptions

These were defaulted, not decided. Each is cheap to overrule now and expensive to overrule later.
Marked 🔴 where being wrong forces a rewrite.

| # | Assumption | Confidence | Cost if wrong |
|---|---|---|---|
| A1 | 🔴 Deployment is **on-prem / customer VPC, single-tenant** per customer | Medium | High — multi-tenant SaaS is a different product |
| A2 | Primary wedge is **Endeca/ATG migration**; second wave is WCS/HCL | High | Medium |
| A3 | 🔴 Engine is **Solr only** for V1, vector layer behind `IndexAdapter` | High | Low — the adapter is the escape hatch |
| A4 | ~~Solr **9.10.1**, not 10, because Querqy is version-coupled~~ **FALSIFIED by Spike S1 (2026-08-11).** Querqy's Solr integration (`querqy-solr`) tops out at `5.9.lucene980.0`, targeting Solr 9.8.0 — it is already incompatible with the previously-pinned 9.10.1 (Lucene 9.12.3). Staying on 9.10.1 bought zero Querqy compatibility. The reason to avoid Solr 10 evaporated, so the project **moved to Solr 10.0.0** for its vector improvements (scalar-quantized dense vectors, cuVS GPU codec, `efSearch` tuning, LTR feature-vector caching). See §11.3. | Medium → **Resolved** | Low |
| A5 | Catalog ceiling **1M SKUs per customer** | High | Medium |
| A6 | Scope flattening strategy **D** (index only filter/facet/sort axes) | **Confirmed by Ajay** | High |
| A7 | English + Spanish; Spanish cross-lingual is a differentiator, not the thesis | Medium | Low |
| A8 | Endeca Application Analyzer is a **separate engine**, parked | **Confirmed by Ajay** | — |
| A9 | Contract pricing resolves to a bounded set of **price groups** | **Unverified** | High — see §6.3 |

---

## 1. Purpose

Build a commerce search platform whose core is independent of source system, ingestion
protocol, search engine, query modality, and tenant. Land customers via Endeca/ATG
migration; retain them on the platform.

**Non-goals for V1:** conversational/agentic shopping, recommendations engine,
learning-to-rank (requires traffic that does not exist yet), multi-location inventory,
catalog machine translation.

---

## 2. Why this exists (market)

Oracle ATG is in **Sustaining Support** — no patches, no security updates, no
certifications. ATG Commerce reached EOL in 2022. Endeca has been unrefreshed for years.
Oracle's own answer is a full replatform to Oracle Commerce Cloud — a multi-year programme
nobody wants just to fix search.

The proven entry pattern (documented publicly by Grid Dynamics) is a **strangler**:
stand up a new search service, integrate it into the running ATG application, retire
Endeca — in months, not years, without touching the commerce platform.

A second stranded population exists on WebSphere/HCL Commerce: its Solr-based search feeds
the index through **DataImportHandler**, which was **removed in Solr 9**. Those customers
cannot upgrade without rebuilding ingestion.

**The moat is domain expertise** (13 years of Endeca), not the search technology.
Anyone can run Solr; almost nobody can map a live Endeca application onto a modern engine
without breaking merchandising.

---

## 3. Architecture overview

```mermaid
flowchart TB
    subgraph SRC["SOURCE SYSTEMS (plugins)"]
        ATG[ATG / Endeca]
        WCS[WCS / HCL Commerce]
        PIM[PIM: Akeneo / Salsify]
        CMS[CMS: AEM / Sitecore / headless]
        REV[Reviews: Bazaarvoice / Yotpo]
        ERP[ERP / POS: price + inventory]
    end

    subgraph ING["INGESTION PLANE"]
        CONN[Connector SDK<br/>full_extract · poll_change_log<br/>ingest_file_drop · on_event]
        FS[(Fragment Store<br/>Postgres — SOURCE OF TRUTH)]
        ASM[Assembler<br/>precedence · monotonic guard · orphan parking]
    end

    subgraph ENR["ENRICHMENT PLANE"]
        DAG[Enrichment Orchestrator<br/>hash-gated · batched · checkpointed]
        E1[attribute_normalizer]
        E2[text_embedder]
        E3[image_embedder]
        E4[vlm_tagger V2]
    end

    subgraph IDX["INDEX PLANE"]
        IA[IndexAdapter]
        SOLR[(Solr<br/>catalog · content · suggest · taxonomy)]
    end

    subgraph QRY["QUERY PLANE"]
        QP[Query Pipeline Runner<br/>13 stages, uniform ctx]
    end

    subgraph MOD["MODALITY ADAPTERS"]
        TXT[Text]
        VOI[Voice → whisper.cpp]
        IMG[Image → SigLIP2]
    end

    subgraph FB["FEEDBACK PLANE"]
        EV[Events → ClickHouse]
        EVAL[Quepid / RRE]
    end

    HYD[(Hydration Store<br/>display payloads)]

    SRC --> CONN --> FS --> ASM --> DAG
    DAG --> E1 & E2 & E3 & E4
    E1 & E2 & E3 & E4 --> IA --> SOLR
    ASM --> HYD
    MOD --> QP
    QP <--> IA
    QP --> HYD
    QP --> EV --> EVAL
    EVAL -.relevance regression.-> QP
```

### 3.1 What is core vs plugin

**Test:** does it change when the source, modality, engine, or tenant changes?
Yes → plugin. No → core.

| Core (5 modules, 3 contracts) | Plugin |
|---|---|
| Document Model | Connectors (ATG, WCS, CMS, PIM, ERP) |
| Fragment Store + Assembler | Enrichers (embedders, taggers) |
| Enrichment Orchestrator | Retrievers / engines (Solr, later Qdrant) |
| Index Adapter | Rules (Querqy), modality adapters |
| Query Pipeline Runner | Stages themselves |

---

## 4. The three contracts

### 4.1 Document Model

One envelope, typed body. `record_type ∈ {simple, variant, parent, bundle, kit,
configurable, subscription, digital, service, gift_card}`. See §6 for the full 13 blocks.

### 4.2 RetrievalPlan — the engine boundary

Names strategies and weights; contains **no engine syntax**. This is what makes
Solr → Solr+Qdrant a swap rather than a rewrite.

```jsonc
{
  "strategies": [
    { "type": "lexical", "fields": {"title_en": 3.0, "brand_text": 1.5}, "query": "..." },
    { "type": "vector",  "field": "text_vector", "topk": 100, "weight": 0.4 }
  ],
  "filters":  [ {"field":"site_id","eq":"US"}, {"field":"entitlement_tokens","any":["pub","segA"]} ],
  "facets":   [ {"field":"category_paths","type":"hierarchical","prefix":"1/"} ],
  "collapse": "rollup_key",
  "fusion":   {"mode":"weighted", "lexical":1.0, "vector":0.4},
  "rerank":   null
}
```

### 4.3 QueryContext

The single object every stage receives and returns.

```jsonc
{
  "input":   { "raw", "modality", "locale", "site_id", "channel", "customer" },
  "derived": { "corrected", "intent", "entities", "language" },
  "plan":    RetrievalPlan,
  "output":  { "results", "facets", "layout", "redirect" },
  "diag":    { "stages": [{name, ms, actions}], "rules_fired": [] }
}
```

`diag` is not a debug afterthought — it **is** the explainability panel, and the
structural advantage over black-box competitors.

---

## 5. Ingestion

### 5.1 Feed patterns

Enterprise commerce systems do not emit clean product JSON. A product is scattered across
a deeply normalised schema (in WCS: `CATENTRY`, `CATENTDESC`, `CATENTREL`, `ATTRVALUE`,
`OFFER`, `TRADEPOSCN`, `INVENTORY`, `CATGROUP`, `CATGPENREL`). This is exactly why WCS has
a "preprocess into temp tables" step before indexing.

| Pattern | Cadence | Notes |
|---|---|---|
| Full extract (JDBC / export utility) | nightly–weekly | millions of rows; must be resumable |
| Change-log poll (`CACHEIVL`-style) | ~5 min | WCS's own Solr delta ran on this cadence |
| Direct JDBC read | on demand | ⚠️ **read replica only**, never production OLTP |
| Message queue (JMS / Kafka) | near real-time | price + inventory fast lane |
| File drop (SFTP CSV/XML) | daily | still ubiquitous in enterprise retail |

### 5.2 Connector SDK

```python
class SourceConnector(Protocol):
    domain: str            # catalog | price | inventory | reviews | content | entitlement
    def full_extract(self) -> Iterator[RawRecord]: ...
    def poll_change_log(self, cursor) -> tuple[Iterator[RawRecord], Cursor]: ...
    def ingest_file_drop(self, path) -> Iterator[RawRecord]: ...
    def on_event(self, payload) -> Iterator[RawRecord]: ...
    def to_fragment(self, raw: RawRecord) -> Fragment: ...
```

Everything else — queueing, batching (500 docs), retry, checkpointing, rate limiting,
fair scheduling — is shared infrastructure written once.

### 5.3 Fragment Store

```sql
CREATE TABLE fragments (
  tenant_id       text,
  resolution_key  text,      -- GTIN → SKU → source product_id (fallback chain)
  source_id       text,
  domain          text,
  payload         jsonb,
  source_version  bigint,    -- source's own updated_at/version
  content_hash    text,
  received_at     timestamptz,
  PRIMARY KEY (tenant_id, resolution_key, source_id, domain)
);
```

**Three guarantees:**
1. **Monotonic guard** — reject writes whose `source_version` is older than stored.
   Kills the silent out-of-order-event bug.
2. **Per-domain precedence** — explicit config for who wins when ATG and the ERP both
   claim price.
3. **Orphan parking** — reviews arriving before the product exists are held and replayed.

### 5.4 Assembler → CPD

Merges fragments by `resolution_key` using precedence, emits the canonical document,
writes display payloads to the Hydration Store, and hands indexable fields to enrichment.

---

## 6. Document model

### 6.1 The 13 blocks

| # | Block | Contents |
|---|---|---|
| 1 | Identity | `record_type · product_id · variant_id · sku · rollup_key` |
| 1b | Alternate keys | `gtin · upc · ean · isbn · mpn · asin · supplier_sku · legacy_endeca_id` |
| 2 | Scope | `site_id · catalog_id · channel · locale · currency · market · segment · effective_from/to` |
| 3 | Content (per locale) | `title · short_desc · long_desc · brand · manufacturer · model · features[] · bullets[]` |
| 4 | Attributes | registry-driven; split **variant axes** vs **descriptive** |
| 5 | Taxonomy | `primary_category · category_paths[]` multi-tree · `position_in_category[catalog][cat]` |
| 6 | Price | scoped by catalog × segment × currency × date range; `discount_pct · margin` |
| 7 | Availability | `status · inventory[location] · atp_date · lead_time · bopis · weight · dims` |
| 8 | Eligibility | `entitlement_tokens[] · channel_visibility[] · embargo_until · hazmat · state_restrictions[] · prop65 · country_of_origin · recall_status` |
| 9 | Media | `images[{url, role, variant_axis_value, alt_text, hash}] · video · model_3d · ar_asset` |
| 10 | Merchandising | `badges[] · manual_boost · pinned_for_queries[] · buried_for_queries[] · product_synonyms[] · exclude_from_search/nav` |
| 11 | Signals & reviews | windowed `views/atc/purchases/revenue/conv/return` · `rating_bayesian · rating_distribution · aspect_ratings · review_aspects_pos/neg` |
| 12 | Derived / quality / provenance | `text_vector · image_vector · auto_tags · completeness_score · provenance{field→source,version,ts}` |
| 13 | Relationships | `parent · children · bundle_components · kit_of · accessories · substitutes · replaces/replaced_by · cross_sell · up_sell` |

### 6.2 Scope flattening — Strategy D (CONFIRMED)

> **Rule: a scope axis enters the index only if it is used to filter, facet, or sort.
> Everything else is resolved at read time from the Hydration Store.**

Rationale: filtering/faceting/sorting must happen inside the engine — you cannot sort
240,000 results in the application. Display values only matter for the 24–48 records on
screen; fetching those by key is 1–5 ms.

Side effect: long descriptions and localized marketing copy never enter Solr, which keeps
the index small and avoids a known Solr e-commerce failure mode.

Cost: a hydration hop per request. Mitigated by `display_min_s` stored in the index as a
degraded-mode fallback.

| Axis | Filter | Facet | Sort | Decision |
|---|---|---|---|---|
| `site_id` / `catalog_id` / `channel` / `market` | ✅ | – | – | index |
| `locale` | ✅ | – | – | index as field suffix (`title_en`, `title_es`) |
| `effective_from/to` | ✅ | – | – | index, range filter |
| `entitlement_tokens` | ✅ | – | – | index, multi-valued, early binding |
| `currency` | rare | – | via price | index price per currency in use |
| `segment` / `contract` | ✅ | – | ✅ | **price groups — see 6.3** |
| display copy, long desc | – | – | – | hydrate at read |

### 6.3 Contract pricing — price groups ⚠️ UNVERIFIED

Sorting by price must respect contract price, but a float field per contract is impossible
at thousands of contracts.

**Proposed:** index `price_grp_f_{id}` per **price group** (expected 5–50, sparse dynamic
fields are cheap in Lucene). Map `customer → price_group` at query time, sort on that
field. Bespoke long-tail contracts fall back to base-price sort with display prices
corrected at hydration — small sort inaccuracy for a small population.

> 🔴 **Open question for Ajay:** is this how contract pricing actually resolved in your
> Endeca deployments, or did customers demand true per-contract price sorting?
> If the latter, this section needs rework and it is structural.

### 6.4 Solr field layout

```
id                     {tenant}!{site}!{record_id}         composite route key
sku, gtin, upc, mpn    string — never stemmed, never folded
site_id, catalog_id, channel, market                       string, docValues
entitlement_tokens     multi-valued string, docValues
effective_from/to      pdate, docValues

title_en / title_es    text per locale (independent IDF)
brand_exact (string) + brand_text (unstemmed text)
attr_s_* attr_i_* attr_f_* attr_b_* attr_t_* attr_ms_*     registry-driven dynamic
category_paths[]       depth-prefixed  ["0/Apparel","1/Apparel/Shoes","2/…/Running"]
pos_i_{categoryId}     sparse — manual merchandising order where curated
review_aspects_pos_* / review_aspects_neg_*                low weight

price_grp_f_{id}  ┐
inv_total_i       ├─  indexed=false stored=false docValues=true   → FAST LANE
rating_bayes_f    │   in-place update · never re-enriched
views_30d_i       ┘

text_vector, image_vector    stored=true   ← else atomic updates DESTROY them
display_min_s                stored        ← degraded-mode fallback
_version_, content_hash, enrichment_versions
```

**Three non-obvious rules, all derived from verified consult findings:**
1. Vectors **must** be `stored=true`. A Lucene atomic update is delete-and-reindex from
   stored fields; a non-stored vector is silently lost on a price update.
2. True in-place `docValues` update requires `indexed=false stored=false docValues=true`.
3. `brand` needs a separate unstemmed field, and `title_en`/`title_es` must be separate
   fields so BM25 IDF is computed independently per language.

---

## 7. Enrichment

```mermaid
flowchart LR
    CPD[CPD] --> AN[attribute_normalizer<br/>~1ms]
    AN --> TE[text_embedder<br/>~15ms]
    AN --> IE[image_embedder<br/>~50ms]
    AN --> VT[vlm_tagger<br/>V2, offline only]
    TE --> DOC[indexable doc]
    IE --> DOC
    VT --> DOC
```

```python
class Enricher(Protocol):
    name: str
    version: str
    reads:  list[str]     # ["content.title", "content.brand"]
    writes: list[str]     # ["derived.text_vector"]
    def run(self, batch: list[CPD]) -> list[CPD]: ...
```

**Three cost controls:**
- **Hash-gated** — skip when `reads` fields unchanged **and** enricher version matches.
  A price webhook changes neither `content_hash` nor `media_hash`, so it triggers **zero**
  enrichment.
- **Batched** — 64–256 docs per model call.
- **Checkpointed** — a 12-hour catalog embed resumes; it never restarts.

A model upgrade is a version bump plus a backfill of **one node**, not a reindex.

---

## 8. Index lifecycle — blue/green

```mermaid
sequenceDiagram
    participant O as Orchestrator
    participant FS as Fragment Store
    participant S as Solr
    participant A as Alias

    Note over A,S: alias catalog_acme → catalog_acme_v1 (live)
    O->>FS: replay all fragments
    O->>S: build catalog_acme_v2 (new schema / new model)
    O->>S: verify doc count + spot checks
    O->>O: run RRE relevance regression suite
    alt suite passes
        O->>A: atomic swap → catalog_acme_v2
        Note over A: v1 retained 24h for instant rollback
    else suite fails
        O->>S: drop v2, alert
    end
```

This single mechanism delivers schema evolution, embedding-model upgrades, analyzer
changes, and A/B testing of relevance configurations — with instant rollback.
**Build it in week one**, not when it is needed.

---

## 9. Query pipeline

```mermaid
flowchart TB
    V[🎤 Voice<br/>whisper.cpp] --> S1
    T[⌨️ Text] --> S1
    I[📷 Image<br/>SigLIP2] --> S5

    S1[1 Parse<br/>normalize · NFKD · locale] --> S2[2 Correct<br/>SymSpell EN+ES]
    S2 --> S3[3 Understand<br/>intent SetFit · entities GLiNER]
    S3 --> S4[4 Rewrite<br/>Querqy rules · synonyms · ES→EN]
    S4 --> S5[5 Plan<br/>build RetrievalPlan]
    S5 --> S5b[5b Federate<br/>catalog + content + redirect]
    S5b --> S6[6 Retrieve<br/>IndexAdapter.query]
    S6 --> S7[7 Fuse]
    S7 --> S8[8 Rerank · V2]
    S8 --> S9[9 Decorate<br/>pins · boosts · OOS demotion]
    S9 --> S10[10 Fallback ladder]
    S10 --> S10b[10b Compose<br/>slots / cartridges]
    S10b --> S11[11 Present<br/>hydrate · emit events]
```

```python
class Stage(Protocol):
    name: str
    def run(self, ctx: QueryContext) -> QueryContext: ...
```

Uniform signature makes the pipeline **configuration, not code** — an ordered list of
stage names per tenant. That single property yields: peak-load degraded mode (drop stages
3, 8, and the vector strategy), per-tenant behaviour, and A/B testing of whole pipelines.

**Stage 5 (Plan) is where the product's intelligence lives.** Navigational queries
(`"nike air max 90"`) run lexical-heavy; descriptive Spanish queries run vector-heavy;
image queries skip stages 1–4 entirely; category browse pages have no query at all and
rank by bestseller/newest.

### 9.1 Facet correctness under hybrid retrieval

kNN's `topK` truncates the match set, which corrupts facet counts on a PLP.
**Resolution: kNN runs as a reranker (`rq`), not a `should` clause**, so the lexical query
defines the facet domain.

> A prior consult proposed a facet domain filter of `score:[0.5 TO *]`. This is **invalid**
> — `score` is not a field. Recorded here so it is not reintroduced.

### 9.2 Layout contract — the Experience Manager replacement

The response is not a list of products; it is a composed page.

```jsonc
{
  "layout": [
    {"slot":"hero", "type":"banner",       "content_id":"cms:promo-running"},
    {"slot":"main", "type":"product_grid", "results":[...], "facets":{...}},
    {"slot":"rail", "type":"content_list", "results":[...]}
  ],
  "redirect": null,
  "diag": {"rules_fired":["boost:nike-q3"], "intent":"category_browse"}
}
```

Without this, merchandisers lose the tooling they run the business with, and the
migration fails on day one regardless of engine quality.

---

## 10. Deployment topology (assumption A1)

```mermaid
flowchart TB
    subgraph CUST["CUSTOMER VPC / ON-PREM"]
        LB[Load balancer]
        QS[Query Service<br/>N replicas]
        SOLR[(Solr — leader + read replicas)]
        PG[(Postgres<br/>fragments + hydration)]
        VK[(Valkey<br/>cache + queues)]
        IW[Ingest Workers]
        ML[Model Server<br/>ONNX int8 CPU]
        ADM[Admin Console]
        CH[(ClickHouse<br/>events)]
    end
    SRC[Commerce platform<br/>ATG / WCS] --> IW
    LB --> QS
    QS --> SOLR & PG & VK & ML
    IW --> PG --> SOLR
    QS --> CH
    ADM --> PG
```

Single-tenant per customer. No cross-customer data flow. Air-gap capable — all models are
permissively licensed and self-hosted.

---

## 11. Open spikes — must run before implementation

| # | Spike | Why it is architecture-determining |
|---|---|---|
| S1 | **Querqy on Solr 9.10.1** — confirm the JAR loads | If unavailable, the rules layer must be rebuilt |
| S2 | **Embedding CPU latency** — e5-small vs Qwen3-Embedding-0.6B, ONNX int8, real hardware | Consults disagree 3–5× (25–45 ms vs 110–150 ms), both marked confident |
| S3 | **Price range filter on docValues-only fields** | In-place update requires `indexed=false`; range filtering then falls back to a docValues scan. Trade-off between fast inventory and fast price filtering |
| S4 | **`rq={!rerank}` + `{!knn}` + faceting** end-to-end with a real vector literal | `{!knn}` takes a **vector literal, not text** — Solr has no query-time inference |
| S5 | **Elevation vs LTR interaction** — does `forceElevation=true` survive `rq={!ltr}`? | Undocumented; two consults gave contradictory answers |
| S6 | **Reranker latency** — `ms-marco-MiniLM-L6-v2` (22M) vs `Qwen3-Reranker-0.6B` at top-10/20 | Decides whether reranking is V1 or V2 |

### 11.1 S1 finding — Querqy has no build for Solr 9.10.1 (2026-08-11)

**A4 is wrong. Recommendation: revisit the rules-layer design; do not upgrade or downgrade
Solr to chase Querqy — treat Querqy as unavailable for now.**

**What was checked.** Maven Central (`https://repo1.maven.org/maven2/org/querqy/`) is
where Querqy actually publishes; the GitHub Releases API for `querqy/querqy` returns only
one entry (`querqy-core-4.2.0`, no JAR assets) — releases are not how this project ships
binaries, so the repo directory listing is the source of truth, not GitHub Releases.

Solr 9.10.1's installed jar is `lucene-core-9.12.3.jar`
(`~/opt/solr-9.10.1/server/solr-webapp/webapp/WEB-INF/lib/`) — Solr 9.10.1 bundles
**Lucene 9.12.3**.

**Artifacts found.** Two relevant groups under `org.querqy`:

- `querqy-solr` — the actual Solr `QParserPlugin` integration (synonyms/boost/filter
  rules, the thing assumption A4 depends on). Full version list, newest first:
  `5.9.lucene980.0` (published 2025-02-28), `5.8.lucene961.1`, `5.8.lucene961.0`,
  `5.7.lucene961.0`, `5.7.lucene942.0`, `5.6.lucene900.0`, … back to `4.7.lucene720.0`.
  **`5.9.lucene980.0` is the newest release and it targets Lucene 9.8.0** — confirmed by
  reading its POM directly: `<solr.version>9.8.0</solr.version>`. There is no
  `querqy-solr` build for Lucene 9.9, 9.10, 9.11, or 9.12, and none for Lucene 10 either
  — the `querqy-solr` line stops at `5.9.lucene980.0`.
- `querqy-lucene` (the successor name for the core Lucene rewriting engine, not the Solr
  integration) has newer builds — `5.9.lucene101.0`, `5.9.lucene1010.0`,
  `5.9.lucene1021.0`, `5.9.lucene1032.0`, `5.9.lucene1040.0`, up to `5.12.lucene1040.0` —
  but these jump straight from Lucene 9.8.0 to **Lucene 10.1.0**, skipping 9.9–9.12
  entirely, and this artifact has no `QParserPlugin`/Solr wiring on its own.
- `querqy-unplugged-solr` (latest `0.3.0`) is a separate, much smaller project —
  its POM describes it as "a lightweight Solr plugin that allows the usage of some
  lucene queries via Solr JSON DSL." It is not a replacement for Querqy's rewriting
  chain (synonym maps, boost-up/down rules, pinning, filtering authored by
  merchandisers) — different feature surface, does not satisfy what the design needs.

**Gap, precisely.** Solr 9.10.1 → Lucene 9.12.3. The newest `querqy-solr` release was
built and tested against Lucene 9.8.0 (Solr ≈9.8.0), four Lucene minor versions behind.
Lucene does not guarantee Java API binary compatibility across minor releases (only the
on-disk index format is guaranteed readable forward); dropping a jar built for 9.8.0 onto
a 9.12.3 classpath is not a "clearly compatible" install per the spike's own stop
condition — it is a live risk of `NoSuchMethodError`/`NoClassDefFoundError` at
class-load time, or worse, a silent behavioral difference in analysis-chain hooks.

**Test outcome — baseline, no install attempted (Step 4 stop condition met).**
`uv run pytest tests/spikes/test_spike_s1_querqy.py -v -m spike`:

```
FAILED tests/spikes/test_spike_s1_querqy.py::test_querqy_queryparser_is_registered
AssertionError: querqy parser not available: HTTP 400 — {
  "error":{
    "msg":"invalid query parser 'querqy' for query 'shoe'",
    "code":400
  }
}
```

This is the expected clean-install baseline (no Querqy JAR present, no `solrconfig.xml`
declaration) and is left as the recorded, un-forced result — no install was attempted
because no artifact clearly targets Solr 9.10.1 / Lucene 9.12.3.

**Recommendation.**
1. Do **not** downgrade Solr to 9.8.x to chase Querqy compatibility — 9.8.x is stale and
   the design already treats the Solr version as low-confidence-but-low-cost-if-wrong
   (A4 confidence Medium, cost Low). This finding raises the cost: revisit A4 rather than
   overrule it silently.
2. Track upstream: if `querqy-solr` ships a Lucene-9.12-targeted release, or if the
   project consolidates onto `querqy-lucene` with a maintained Solr wiring layer, redo
   this spike.
3. In the meantime, the merchandising rules layer (synonyms, boosts, pins, filters) needs
   a fallback design that does not depend on Querqy: candidates are Solr's native
   `ManagedSynonymGraphFilterFactory` + payload-based boosting for synonyms/boosts, and a
   custom `fq`/sort-rule table (already partially covered by `Merchandising` in the CPD
   model — `manual_boost`, `pinned_for_queries`, `buried_for_queries`) evaluated in the
   `query/` pipeline stages rather than inside Solr. This is materially less capable than
   Querqy's rule DSL and should be flagged to stakeholders, not silently substituted.

### 11.2 S3 finding — docValues price filter is fast; vector survives atomic update (2026-08-11)

**Both measurements came back GREEN at 50k SKUs, on real local hardware (Apple Silicon,
single Solr node, single shard, one replica) — no tuning or retrying was needed to get
this result; this is the number as measured on the first run.**

**Measurement 1 — price range filter on the docValues-only fast lane.**
`price_grp_f_*` in `ops/solr/configsets/catalog/conf/managed-schema.xml` is declared
`indexed="false" stored="false" docValues="true"` — the "fast lane" field intended for
cheap in-place atomic price updates (no re-index of the full document). The open question
in spec §11 was whether filtering a range query (`fq=price_grp_f_default:[50 TO 150]`)
against a **non-indexed**, docValues-only numeric field would be fast enough at catalog
scale, since Lucene range queries normally use the indexed structure (BKD tree) and a
docValues-only field forces a full scan-and-compare of the docValues column instead.

Indexed 50,000 documents (10 batches of 5,000 via `SolrAdapter.upsert`), committed, then
ran 20 range-filtered queries (`rows=24`, matching a real results-page size) and took
p50/p95 over the wall-clock timings:

```
SPIKE S3 — 50000 docs: p50=0.8ms  p95=7.9ms
```

p95 = 7.9 ms is well inside the 50 ms budget. **At 1M SKUs (the A5 catalog ceiling) this
should be re-run before shipping** — a docValues scan is expected to degrade roughly
linearly with segment size, and 50k is 5% of the A5 ceiling — but at this scale there is
no evidence the docValues-only design needs a separate indexed price field. No schema
change is recommended from this result alone; flag for a follow-up spike at 1M docs
before calling A5-scale performance confirmed.

**Measurement 2 — vector survival on atomic ("fast lane") update.** The trap this guards:
Solr's atomic/in-place update path silently drops any field that is not `stored="true"`,
because the update handler reconstructs the document from stored values plus the
new/patched fields — an unstored field simply isn't there to reconstruct. `text_vector`
in the schema is already declared `stored="true"` (with the schema comment: "vectors:
MUST be stored, or atomic updates destroy them" — the schema already documents this
correctly). Indexed one document with a 384-dim `text_vector`, then applied
`adapter.patch(doc_id, {"inv_total_i": 0}, collection)` (an atomic `set` on the
docValues-only inventory field, exactly the fast-lane update path this system will use
for live price/inventory changes), and re-fetched `id,text_vector`:

```
tests/spikes/test_spike_s3_docvalues_price.py::test_in_place_update_does_not_destroy_the_vector PASSED
```

The vector survived: 384 values still present after the atomic update. This confirms the
schema's existing `stored="true"` decision on `text_vector`/`image_vector` is correct and
load-bearing — do not remove `stored="true"` from either vector field as a storage
optimization; doing so would silently break every subsequent atomic price/inventory
update on any document that has a vector.

### 11.3 Migration outcome — Solr 9.10.1 → 10.0.0 (2026-08-11)

**A4 falsified, project moved to Solr 10.0.0.** §11.1 established that `querqy-solr` was
already incompatible with the pinned Solr 9.10.1 (built against Solr 9.8.0 / Lucene 9.8.0,
four minors behind 9.10.1's bundled Lucene 9.12.3). The stated reason for avoiding Solr 10
— "Querqy is version-coupled and Solr 10 is too new for it" — never held: Querqy was
already unsupported on the version this project had pinned. There was therefore no
Querqy-compatibility cost to moving to Solr 10, and Solr 10 brings vector-search
improvements relevant to this design's `IndexAdapter`/vector layer (scalar-quantized
dense vectors, a cuVS GPU codec, `efSearch` tuning, and LTR feature-vector caching in both
query phases). Ajay decided to move to Solr 10.0.0.

**Step 0 re-investigation — does the Solr-10 move recover Querqy?** No. Before migrating,
this question was re-checked specifically because `querqy-lucene` (the lower-level
rewriting engine, not the Solr integration) has continued shipping newer releases after
`querqy-solr` stopped. The Maven Central *search* API (`search.maven.org`) initially
returned an incomplete picture (capped/stale index, no versions past `5.9.lucene980.0` for
either artifact); the canonical source — `repo1.maven.org`'s directory listing and each
artifact's `maven-metadata.xml` — tells the real story:

- `org.querqy:querqy-solr` — **latest is still `5.9.lucene980.0`** (`lastUpdated
  20250228113303`). This is the artifact that actually registers Solr's `QParserPlugin`
  and is what assumption A4 depended on. Its POM declares
  `<solr.version>9.8.0</solr.version>`. No release exists past this one — nothing for
  Lucene 9.9–9.12, and nothing for Lucene 10 / Solr 10.
- `org.querqy:querqy-lucene` — **latest is `5.12.lucene1040.0`** (`lastUpdated
  20260731112017`), whose POM declares `<lucene.version>10.4.0</lucene.version>` — this
  *is* a genuine Lucene 10 build. But `querqy-lucene` is the core query-rewriting engine
  only; its artifact contains no `QParserPlugin` and no Solr wiring (confirmed by listing
  its jar/POM contents — no Solr classpath dependency). It cannot be dropped into
  `solrconfig.xml` as a query parser on its own.

**Conclusion: the Solr 10 migration does not recover the merchandising rule engine.**
Querqy's project has forked its release cadence — the core rewriting library
(`querqy-lucene`) kept pace with Lucene through 10.4.0, but the Solr integration layer
(`querqy-solr`) has not been updated since February 2025 and remains stuck on Solr 9.8.0.
Querqy stays unavailable on Solr 10.0.0 for exactly the reason it was unavailable on
9.10.1 — no maintained `QParserPlugin` build exists for either version. §11.1's fallback
recommendation (native `ManagedSynonymGraphFilterFactory` + payload boosting + rule
evaluation in the `query/` pipeline stages, or a from-scratch Solr wiring layer built
against `querqy-lucene` 5.12.lucene1040.0/Lucene 10.4.0) still stands and was **not**
attempted in this task — that is separate work.

**Migration execution.** Solr 10.0.0 was installed alongside the existing 9.10.1 (which
was left intact as the rollback path, not deleted). `ops/bin/setup-solr.sh`,
`ops/bin/start-dev.sh`, and `ops/bin/stop-dev.sh` were updated to reference
`solr-10.0.0`; `ops/solr/configsets/catalog/conf/solrconfig.xml`'s
`<luceneMatchVersion>` was bumped from `9.10.1` to `10.0.0`. No other schema or config
change was made — this was a like-for-like migration, not a feature adoption; scalar
quantization and the cuVS codec are deliberately deferred to a follow-up task with its own
measurement.

**CLI syntax change found.** Solr 10's `bin/solr start` no longer accepts `-c` to launch
SolrCloud mode; SolrCloud (with embedded ZooKeeper in dev) is now the *default* mode, and
the old standalone mode is opt-in via `--user-managed`. `ops/bin/start-dev.sh`'s
`"${SOLR_HOME}/bin/solr" start -c -p 8983` was changed to
`"${SOLR_HOME}/bin/solr" start -p 8983`. `bin/solr zk upconfig` syntax was unchanged
(`-n`/`-d`/`-z` all worked as before).

**Collection creation.** `catalog_test_v1` was created against the Solr-10-hosted
`catalog` configset with `action=CREATE&numShards=1&replicationFactor=1`. The response
body was inspected (not just the HTTP status, per this project's standing rule that Solr
reports schema errors in the body) and came back clean: `"status":0`,
`"core":"catalog_test_v1_shard1_replica_n1"` — no schema errors.

**Test suite result: all 66 default tests pass on Solr 10.0.0, unchanged.**
`uv run pytest -v` → `66 passed, 3 deselected in 3.71s`. `uv run ruff check .` →
`All checks passed!`. No source or test changes were required — this configset and the
adapter code are Solr-10-clean as-is.

**Spike S1 (Querqy) — before/after.** Unchanged failure, as expected (Step 0 above
established no compatible artifact exists to install):

```
FAILED tests/spikes/test_spike_s1_querqy.py::test_querqy_queryparser_is_registered
AssertionError: querqy parser not available: HTTP 400 —
{"error":{"msg":"invalid query parser 'querqy' for query 'shoe'","code":400}}
```

**Spike S3 (price filter latency + vector survival) — before/after:**

| Metric | Solr 9.10.1 (baseline) | Solr 10.0.0 |
|---|---|---|
| p50 | 0.8 ms | 1.1–1.3 ms (two runs) |
| p95 | 7.9 ms | 4.9–15.7 ms (two runs) |
| Vector survives atomic update | 384/384 | 384/384 |

Both Solr-10 runs stayed well inside the 50 ms p95 budget from spec §11.2; the small
increase in absolute latency is consistent with run-to-run JIT/OS noise at this scale (50k
docs, single local node) rather than a regression — p95 varied by more than 3× between two
consecutive Solr-10 runs (15.7 ms vs 4.9 ms) with no code change between them. Nothing
here indicates Solr 10 made the docValues-only fast lane slower; a 1M-SKU re-run (already
flagged as a follow-up in §11.2 regardless of Solr version) is the right way to get a
non-noisy number. The vector-survival guarantee (`stored="true"` required on vector
fields, or atomic updates destroy them) holds identically on Solr 10.

**Recommendation.** No schema or design change needed at 50k scale. Re-run this same
spike at ~1M documents (A5 ceiling) before final sign-off on the docValues-only price
field design — the current result is a valid data point, not proof the design holds at
20x the tested scale.

---

## 12. Verified OSS stack — all commercially licensed

Licenses verified against the GitHub and Hugging Face APIs on 2026-08-11.

| Layer | Component | License |
|---|---|---|
| Engine | Apache Solr · Querqy · Quepid · RRE | Apache-2.0 |
| Data | PostgreSQL · ClickHouse (Apache-2.0) · **Valkey** (BSD-3) | permissive |
| Text embed | `intfloat/multilingual-e5-small` | MIT |
| Rerank | `BAAI/bge-reranker-v2-m3` · `Qwen3-Reranker-0.6B` | Apache-2.0 |
| Image | `Marqo/marqo-ecommerce-embeddings-*` · `google/siglip2-*` · `fashion-clip` | Apache-2.0 / MIT |
| Visual sim | `facebook/dinov2-base` | Apache-2.0 |
| Speech | whisper.cpp · `whisper-large-v3-turbo` | MIT |
| NLU | GLiNER (code **and** checkpoints) · spaCy · SetFit | Apache-2.0 / MIT |
| Spelling | SymSpell | MIT |
| Serving | ONNX Runtime · FastEmbed · TEI | MIT / Apache-2.0 |
| UI | React Aria · InstantSearch · Radix · shadcn/ui · TanStack | Apache-2.0 / MIT |
| Eval data | Amazon ESCI dataset | Apache-2.0 |

### 12.1 Rejected — with substitute

| Rejected | License | Substitute |
|---|---|---|
| Elasticsearch | AGPL-3.0 | Solr |
| Typesense | GPL-3.0 | Solr |
| Redis (post-2024) | RSALv2/SSPL | Valkey (BSD-3) |
| ultralytics / YOLO | AGPL-3.0 | RT-DETR / D-FINE |
| jina-clip-v2, jina-reranker-v3.5 | CC-BY-NC-4.0 | Marqo / SigLIP2, Qwen3-Reranker |
| BRIA RMBG-1.4 | non-commercial | BiRefNet (MIT) |
| **Moonshine non-English models** | non-commercial | whisper.cpp — ⚠️ English models are MIT but **other languages are not**; a scanner reporting "MIT" would have shipped a violation |
| DINOv3 | custom `dinov3-license` | DINOv2 (Apache-2.0) |
| embeddinggemma-300m | Gemma (field-of-use) | e5-small |
| All NVIDIA Nemotron | `openmdw-1.1` / NVIDIA Open Model | Apache-2.0 equivalents |

### 12.2 Grey zone — resolve before adoption

`Xenova/multilingual-e5-small`, `onnx-community/whisper-large-v3-turbo`, and
`openai/clip-vit-large-patch14` declare **no license**. Community ONNX conversions do not
automatically inherit the upstream license. **Convert upstream models yourself** with
`optimum-cli export`. PostHog, GrowthBook and Meilisearch show `NOASSERTION` and need a
license-file read.

### 12.3 Compliance obligations

Apache-2.0 requires a `NOTICE` file, attribution, and statement of modifications.
Add a **CI license gate** (allowlist: MIT / Apache-2.0 / BSD-2 / BSD-3 / ISC / PostgreSQL)
and a **model registry** pinning every model's revision hash, license, source URL, and
verification date.

---

## 13. Build sequence

**Core first — each step independently testable.**

| # | Deliverable | Proves |
|---|---|---|
| 1 | Document model + Fragment Store + Assembler | Correct data, no search yet |
| 2 | IndexAdapter (Solr) + projection build + alias swap | Rebuildability from day one |
| 3 | Enrichment Orchestrator + one trivial enricher | DAG, hash-gating, resumability |
| 4 | Query Pipeline Runner, 3 stages: Parse → Retrieve → Present | End-to-end query |
| 5 | Tenant + Attribute Registries | Configuration-driven behaviour |
| 6 | Spikes S1–S6 | Unblocks the rest |
| 7 | Real connector #1 (ATG or WCS) | First real data |
| 8 | Full 13-stage pipeline + Querqy | Merchandising |
| 9 | Storefront SDK (React Aria, WCAG 2.2 AA) + Admin Console | Demo-able |
| 10 | Semantic + cross-lingual | The differentiator |
| 11 | Voice, then image | Multimodal |
| — | Endeca Application Analyzer | Parked — separate engine |

---

## 14. Open questions for review

1. **A1 — deployment.** On-prem/VPC single-tenant, or multi-tenant SaaS? Biggest fork.
2. **§6.3 — contract pricing.** Do price groups reflect reality, or is per-contract price
   sorting required?
3. **§6.4 — `pos_i_{categoryId}`.** Does sparse per-category ordering express what Endeca
   customers actually did?
4. **§6.1 — completeness.** What is missing from the 13 blocks?
5. **Precedence rules.** Solr has no equivalent for Endeca's control over *which
   refinements appear when*. Proposed: reimplement in Stage 5 + a facet-visibility policy
   engine. How much of the real-world usage does that need to cover?
6. **Relevance parity.** Endeca's stacked ranking modules produce different result orders
   from BM25. Is that a technical problem or a change-management problem?
7. **Navigation-state URLs.** Do customers demand `N=` URL parity for SEO?

---

## 15. Provenance

Design informed by four LLM consults (`docs/CONSULTS/`), all with claims independently
verified. Notable corrections applied:

- `score:[0.5 TO *]` as a facet domain filter — **invalid**, `score` is not a field
- `disableCoord` — **removed** in Lucene 7
- `shards.preference=local` — a replica preference, **not** shard routing (`_route_` is)
- HNSW graph overhead — first estimate was ~20× too pessimistic; corrected formula
  `numDocs × (dims×4 + M×8×1.1)`
- `{!knn}` accepts a **vector literal, not text**
- In-place `docValues` update requires `indexed=false stored=false docValues=true` —
  a consult's own example contradicted its advice
