# Anvi Search — Query & Retrieval Pipelines Reference

> **100% Source-Verified Specification.** Every stage order, field weight, fusion formula, fallback rule, and latency profile below is drawn directly from `src/csearch/query/`, `src/csearch/index/solr.py`, `src/csearch/recommend/engine.py`, and `src/csearch/api/routes/`.

Anvi Search does **not** force every user interaction through a single monolithic search query. Instead, it exposes **six distinct retrieval & ranking execution paths**—each sharing the exact same **server-enforced multi-tenant, site, entitlement, and merchandiser-exclusion security boundary** (`tenant_id`, `site_id`, `entitlement_tokens`, `-exclude_from_search_b:true`, and effective-date windows), while executing only the stages and neural models appropriate for its latency budget and intent.

---

## 1. Side-by-Side Comparison of All 6 Retrieval Pipelines

| Pipeline Mode | Entry Point & Trigger | Retrieval Mechanics | Ranking & Merchandising Formula | Typical CPU Latency | When to Use |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Normal / Lexical Pipeline** | `POST /search` (`semantic=false`, `rerank=false`) | 1-branch `edismax` over `title_<lang>^3.0`, `brand_text^1.5`, `desc_en^0.5` (+ tenant registry `search_fields`); `mm=100%` (`all_partial` pass 1) → exact `identifiers` branch → `mm=1` fallback on 0 hits. | BM25 × Rule Boosts × ART Bayesian CTR Boosts × In-Journey Session Boosts, with `QueryElevationComponent` (`forceElevation=true`) locking pins & Endeca `sort_stack` (`score desc, id asc`). | **8–18 ms** | Pure keyword/SKU storefronts, sub-20ms SLA paths, or deployments running without ONNX model weights. |
| **2. Hybrid Relevance Pipeline *(Default)*** | `POST /search` (`semantic=true`, `rerank=false`) | **2 parallel-logical branches**: Branch A (Lexical `edismax` + Facets + Sort Stack) + Branch B (384-d `multilingual-e5-small` HNSW `{!knn topK=max(rows,50)}`). | **Application-layer Reciprocal Rank Fusion (`RRF, k=60`)**: `1.0/(60 + rank_lex) + 0.4/(60 + rank_vec)`. Pins & boosts applied to **both** branches so pins never flicker. | **35–55 ms** | Default storefront search (`+0.010 nDCG@10`, `Recall@50: 0.494 → 0.645`, rescues cross-lingual & zero-result intent). |
| **3. Deep Neural Relevance Rerank Pipeline** | `POST /search` (`semantic=true`, `rerank=true`) | Runs Hybrid RRF retrieval first, separates pinned `elevate_ids` (`head`), then scores the top `depth=25` unpinned candidates (`tail[:25]`) through CPU ONNX Cross-Encoder (`ms-marco-MiniLM-L6-v2`). | `head (merchandiser pins, untouched)` + `tail[:25] sorted by Cross-Encoder logit` + `tail[25:] in RRF order`. Extractive `QAReader` answers `how/what/why/?` queries inline. | **95–260 ms** *(4-core CPU)* | High-intent natural-language queries, research/comparison searches, and question-answering (`+0.035 nDCG@10` on Amazon ESCI). |
| **4. Typeahead / Autocomplete Pipeline** | `GET /suggest?q=<prefix>` (`len >= 2`) | Dedicated low-latency `Suggester` (`src/csearch/query/suggest.py`) bypassing the 11-stage rules/rerank waterfall, **but** running through `IndexAdapter.query()` with full security filters (`tenant_id`, `site_id`, `entitlement_tokens`, `-exclude_from_search_b:true`). | `edismax` over `title_en^3.0`, `brand_text^1.0` with trailing token wildcard (`q="<prefix>*"`, `mm=all_partial`, `rows=8`), reading `display_min_s` directly. | **4–12 ms** | Keystroke-by-keystroke search box dropdowns (`>= 2` characters) where security & exclusion parity with `/search` is mandatory. |
| **5. Category Browse & Guided Navigation** | `POST /search` (`q=""`, `page_type="category"`, `nav_state=["mens","shoes"]`) | `q=*:*` filtered by `nav_state` / `filters`, resolved through depth-before-breadth `PageStage` (`category:mens>shoes@<profile>`), returning layout cartridges + `DNEEngine` dynamically ordered facets. | Page & Rule `elevate_ids` (`forceElevation=true`) + Endeca multi-module `sort_stack` (`nterms_i`, `exact_match_i`, `price_grp_f_*`, `rating_bayes_f`, `id asc`). | **10–22 ms** | Category PLPs, brand landing pages, personalized segment campaigns (`profile`), and faceted browsing. |
| **6. Agentic MCP & Structural Recommendations** | `POST /mcp/tools/search_products` & `GET /recommend/{doc_id}` | MCP runs the tenant's resolved 11-stage pipeline (`ConstraintStage` diagnoses binding filters on 0 hits); `Recommender` scores in-stock, non-excluded catalog peers. | MCP: Full 11-stage pipeline (drops any spoofed client `tenant_id` filter). Recommender: `10.0 × same_primary_category + 1.0 × shared_attributes`, deterministic `(score desc, doc_id asc)`. | **5–45 ms** | AI shopping assistants (zero-result constraint relaxation) and PDP *"Similar in Catalogue"* carousels on cold-start day 1. |

---

## 2. The Canonical 11-Stage Search Pipeline (`SKELETON`)

Defined in [`src/csearch/capability/declare.py`](../src/csearch/capability/declare.py#L101-L113) and pinned by `tests/query/test_frozen_pipeline_order.py`. Core owns the stage order; optional capabilities (`synonyms`, `page`, `rules`, `rerank`, `spell`) plug into fixed slots and are **omitted** (never stubbed with misleading `0.0 ms` no-ops) when disabled for a tenant.

```mermaid
flowchart TB
    REQ["<b>Incoming Request</b><br/>POST /search · Bearer sk_live_...<br/>q · site_id · locale · nav_state · profile · filters · semantic · rerank"]

    S1["<b>1 · parse</b> (core)<br/>Whitespace & case normalisation · language tag extraction (`en`, `es`)"]
    S2["<b>2 · synonyms</b> (capability: rules)<br/>Query-time directional & bidirectional synonym expansion<br/><i>Must run BEFORE rules so rules match expanded intent</i>"]
    S3["<b>3 · page</b> (capability: cms)<br/>Depth-before-breadth trigger walk (`nav_state` + `profile`)<br/>Emits baseline layout zones + page pins/boosts"]
    S4["<b>4 · rules</b> (capability: rules)<br/>Evaluates active merchandiser conditions (`always`, `query`, `category`)<br/>Layers `elevate_ids`, `exclude_ids`, `boosts`, `filters`, or short-circuit `redirect`"]
    S5["<b>5 · retrieve</b> (core)<br/>Executes Lexical / 2-Branch Hybrid RRF / Identifier / Fallback cascade<br/>Applies ART Bayesian CTR boosts + In-Journey Personalization boosts"]
    S6["<b>6 · rerank</b> (capability: rerank, opt-in)<br/>CPU ONNX `ms-marco-MiniLM-L6-v2` Cross-Encoder over top 25 unpinned hits<br/><i>Merchandiser `elevate_ids` are split out and NEVER reordered</i>"]
    S7["<b>7 · navigate</b> (core)<br/>`NavigationEngine` + `DNEEngine` (Pinned → Click Affinity → Shannon Entropy)<br/>Marks zero-narrowing facets as `implicitly_selected`"]
    S8["<b>8 · attributes</b> (core, fires on 0 hits only)<br/>Resolves out-of-vocabulary terms (`'blackish shoes'`) against live facet vocabularies<br/>Converts matched token into `Filter(field, eq)` and retries retrieval"]
    S9["<b>9 · spell</b> (capability: core/spell, fires on 0 hits only)<br/>Index-derived vocabulary edit-distance Did-You-Mean (`did_you_mean`)<br/><i>Runs AFTER attributes so valid colour/brand variants aren't 'corrected'</i>"]
    S10["<b>10 · constraints</b> (core, fires on 0 hits only)<br/>Probes non-HARD client filters one-by-one against live index<br/>Identifies exact `binding` constraint & `would_return` counts for agents/UI"]
    S11["<b>11 · present</b> (core)<br/>Assembles layout zones (`top`, `main`, `sidebar`), effective display price,<br/>extractive Smart QA snippet (`qa_answer`), and full `diag` waterfall"]

    REQ --> S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7 --> S8 --> S9 --> S10 --> S11
```

### Why Three Stage Adjacencies Are Non-Negotiable Invariants
1. **`2. synonyms` BEFORE `4. rules`**: If reversed, `RulesStage` inspects the raw unexpanded query while `RetrieveStage` searches the expanded query—causing merchandiser rules to silently miss synonym searches.
2. **`3. page` BEFORE `4. rules`**: The Experience Page establishes the baseline category/landing layout and pins; query-specific merchandising rules layer overrides *on top* of that baseline.
3. **`8. attributes` BEFORE `9. spell`**: A shopper typing `"blackish"` typed a valid semantic variant of catalog color `Black`, not a typo. Running edit-distance spelling first "corrects" `"blackish"` to `"blackest"` (2 edits) instead of resolving `attr_s_colour="Black"`.

---

## 3. Deep Dive Into `RetrieveStage`: The 4-Step Zero-Result & Cross-Lingual Cascade

Inside [`src/csearch/query/stages/retrieve.py`](../src/csearch/query/stages/retrieve.py), a single search executes a carefully measured retrieval cascade:

```mermaid
flowchart TD
    A["<b>Pass 1 · Strict Lexical Branch</b><br/>edismax: title^3.0 · brand_text^1.5 · desc_en^0.5 (+ registry search_fields)<br/>mm = 100% (`all` / `all_partial` first pass)<br/>Injects mandatory server filters: tenant_id, site_id, entitlement_tokens,<br/>-exclude_from_search_b:true, -effective_from:[NOW TO *], -effective_to:[* TO NOW]"]
    B{"query_vector present?<br/>(semantic=true)"}
    C["<b>Pass 2 · Dense Vector Branch + App-Layer RRF Fusion</b><br/>{!knn f=text_vector topK=max(rows,50)} with identical filters, pins & boosts<br/>Fused in Python: score = 1.0/(60 + r_lex) + 0.4/(60 + r_vec)<br/><i>Facets taken strictly from Lexical branch so category counts never distort</i>"]
    D{"results.total == 0?"}
    E["<b>Pass 3 · Exact Identifier Branch (`identifiers` copyField)</b><br/>Single-token query only (`' ' not in raw`)<br/>q=*:* + fq=identifiers:&quot;raw&quot; (covers sku, product_id, mpn, gtin, upc, legacy_id)<br/><i>Kept OUT of edismax `qf` so numeric queries never corrupt `mm`</i>"]
    F{"Still total == 0 AND<br/>requested == 'all_partial'?"}
    G["<b>Pass 4 · Relaxed Lexical Fallback (`mm = 1`)</b><br/>Re-runs lexical branch with `match_mode='any'` (+ re-fuses vector if present)<br/>Stamps `diag.notes['match_fallback'] = True`"]
    H["Stamp lexical provenance & check `pins_not_returned` → Output `ResultSet`"]

    A --> B
    B -->|"Yes"| C --> D
    B -->|"No"| D
    D -->|"Yes"| E --> F
    D -->|"No"| H
    F -->|"Yes"| G --> H
    F -->|"No"| H
```

### Critical Engineering Decisions Inside `RetrieveStage`
- **Why Fusion Happens in Python Instead of Solr `{!rerank}`**: When Solr receives both `rq={!rerank ...}` and an explicit `sort=...`, **Solr keeps the rerank and silently discards the `sort` parameter with HTTP 200**. Running two clean branches and fusing via RRF (`k=60`, lexical weight `1.0`, vector weight `0.4`) in `csearch/query/fusion.py` preserves deterministic Endeca sort stacks and tie-breaking (`id asc`).
- **Why Vector Runs *Before* Loosening `all_partial → any`**: Measured on `"ventilador de techo"` against an English catalog: loosening to `mm=1` first matches the Spanish preposition `"de"` across 38 random products at weight `1.0`, pushing real ceiling fans from rank 6 down to rank 26. Running the vector branch *before* loosening rescues cross-lingual queries cleanly.
- **Why Identifiers Use a Dedicated `copyField` Branch Instead of `qf`**: Adding `sku`, `product_id`, `mpn`, and `gtin` directly to `edismax` `qf` changes the `mm` clause denominator for *every* query in the system (measured on ESCI: `nDCG@10` dropped `0.1421 → 0.1386` and `"- it's not you (sara eckel)"` dropped from 153 hits to 0). Collapsing all 6 IDs into `<copyField dest="identifiers"/>` and probing it *only* when Pass 1+2 return `0` hits gives O(1) exact SKU/GTIN/legacy-ID lookup with zero ranking regression.

---

## 4. Ranking Signals & Boost Precedence

Within a single query, Anvi combines **five layers of ranking control** in strict precedence order:

1. **Hard Security & Visibility Filters (Non-Overridable)**:
   `tenant_id`, `site_id`, `entitlement_tokens`, `-exclude_from_search_b:true`, and `effective_from` / `effective_to` schedule gates.
2. **Explicit Merchandiser Pins (`elevate_ids` + `forceElevation=true`)**:
   Authored in `PageStage` or `RulesStage`. Locked at the top of both retrieval branches and explicitly excluded from `ARTEngine` (`exclude_doc_ids=pinned_ids`) and `RerankStage` (`head` split) so **AI/ML models can never demote a human merchandiser's pin**.
3. **Cross-Encoder Neural Rescoring (`RerankStage`, when `rerank=true`)**:
   Reorders the top `25` unpinned hits using joint query-title attention (`ms-marco-MiniLM-L6-v2` ONNX) for `+0.035 nDCG@10`.
4. **Multiplicative Intent Boosts (`plan.boosts`)**:
   - **Merchandiser Boost / Bury Rules** (`factor > 1.0` boost, `0 < factor < 1.0` bury).
   - **Automatic Relevance Tuning (`ARTEngine`, `src/csearch/query/art.py`)**: Empirical Beta-Binomial smoothed CTR boost `(clicks + 5) / (impressions + 100)` capped at `3.0x`.
   - **In-Journey Session Personalization (`PersonalizationEngine`, `src/csearch/query/personalize.py`)**: Real-time session brand/category affinity boosts from `context`.
5. **Multi-Pipeline A/B Experiment Routing (`ExperimentRouter`, `src/csearch/query/experiment_engine.py`)**:
   When `CSEARCH_EXPERIMENT_SPEC` is configured (e.g., `exp_rerank_q4=default:80,semantic_heavy:20`), FNV-1a deterministic hashing routes sessions consistently across named `PipelineKey(tenant_id, pipeline=arm_name)` capability configurations and logs `experiment_id` + `experiment_variant` in `diag.notes`.

---

## 5. Typeahead (`GET /suggest`) vs. Full Search (`POST /search`)

Why does Typeahead **not** use Solr's built-in `SuggesterComponent`?

- **Security Boundary Integrity**: Solr's `SuggesterComponent` builds a flat global FST dictionary from a field—it knows **nothing** about `tenant_id`, B2B `entitlement_tokens`, effective date windows, or `exclude_from_search_b`. Using it in a multi-tenant or B2B deployment leaks hidden or rival-tenant product titles on every keystroke.
- **How `csearch/query/suggest.py` Works**:
  1. Rejects `< 2` character prefixes (`MIN_PREFIX = 2`) to prevent full-index wildcard scans.
  2. Injects `tenant_id`, `site_id`, and `entitlement_tokens` server-side from the `Bearer` credential, plus `include_excluded=False` (`-exclude_from_search_b:true`).
  3. Runs a minimal `RetrievalPlan` (`title_en^3.0`, `brand_text^1.0`, `q="<prefix>*"`, `rows=8`) directly through `IndexAdapter.query()`—skipping rules, pages, facets, embeddings, and cross-encoder reranking for single-digit millisecond response time.
