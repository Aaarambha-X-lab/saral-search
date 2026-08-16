# Anvi — what is built, what is not, and what to build next

**Compiled 2026-08-15 by reading the source, not from memory.** Every "built"
claim below names the file that proves it; every "not built" was verified by
searching the Python source with Wagtail's bundled static assets excluded (they
produce false positives for words like *suggest* and *recommend*).

---

## Part A — What is built

801 tests, 8,888 lines of source across 16 subsystems.

| Subsystem | LOC | Tests | What it actually does |
|---|---:|---:|---|
| `query` | 1,078 | 129 | The 10-stage pipeline. Fusion, rerank, spell, attribute resolution |
| `workbench` | 1,739 | 107 | 8 merchandiser screens, Django/Wagtail mounted inside FastAPI |
| `api` | 1,091 | 102 | Composition root, 20 endpoints, auth wiring |
| `experience` | 1,021 | 99 | Pages, triggers, widgets, registry, resolution walk |
| `rules` | 508 | 53 | Conditions, effects, synonyms — engine-agnostic |
| `auth` | 510 | 39 | API keys → Principal, scopes, sites |
| `index` | 469 | 38 | The only module that knows Solr syntax |
| `model` | 441 | 25 | Pure data. Imports nothing |
| `events` | 398 | 21 | Behavioural capture, consent, DSAR |
| `observe` | 359 | 23 | Query log, rate limiter |
| `fragments` | 334 | 27 | Postgres, source of truth |
| `feed` | 300 | 14 | Claims, precedence, monotonic guard, blue/green |
| `audit` | 286 | 29 | Append-only, same-transaction |
| `enrich` | 265 | 32 | e5-small under ONNX, hash-gated |
| `nav` | 89 | 14 | Guided navigation, pure computation |

### Retrieval and ranking — shipping

- **Lexical** — edismax, four match modes (`all`, `any`, `partial`, `all_partial`),
  default `all_partial` pinned by a test.
- **Semantic** — `multilingual-e5-small`, 384-dim, ONNX on CPU, POST-only.
- **Fusion** — RRF, `k=60`, in the application layer (`query/fusion.py`).
- **Cross-encoder rerank** — `ms-marco-MiniLM-L6`, opt-in per request, pins exempt.
- **Cross-lingual** — 🟢 works as of 2026-08-15. `ventilador de techo` finds
  Panasonic ventilation fans at rank 6 with zero Spanish in the catalogue.
- **Measured** — nDCG@10: lexical 0.527, vector 0.492, fusion 0.537, +rerank 0.569,
  on 5,482 human judgements.

### Merchandising — shipping

Pages by trigger · depth-before-breadth resolution · cartridges in zones ·
boost (multiplicative) · bury · pin (Solr elevation, `forceElevation`) ·
redirect · filter · scheduling · audience segments · A/B via the same mechanism ·
query-side synonyms (equivalent + one-way).

### Platform — shipping

Claim-based ingestion · source precedence · monotonic guard · orphan replay ·
blue/green reindex · API keys with scopes and site scoping · per-credential rate
limiting · document-level entitlements · tenant isolation tested at two layers ·
append-only audit in-transaction · consent-gated events with DSAR · SBOM +
weekly CVE scan · Solr auth supported.

---

## Part B — 🟡 Half-built: plumbed but unreachable

**This is the most valuable section.** Each of these is 80% done, and the missing
20% is small. They are also the repo's recurring failure mode — *supported but
never requested* — which has already been paid for twice (facets, and the
assembler dropping domains).

| Thing | What exists | What is missing | Effort |
|---|---|---|---|
| **Variant rollup / collapse** | `RetrievalPlan.collapse`, and `solr.py:224` emits `{!collapse}` | Nothing in `src/` ever sets it, and no request field exposes it. It is set in exactly one place: `tests/model/test_plan.py:13` | **S** |
| **Typeahead** | `PageType` includes `"typeahead"`, a template exists | No endpoint. You can author a typeahead page that nothing can ever request | **M** |
| **Image search** | `image_vector` on the document, mapped to Solr at `mapping.py:109` | Zero query path. Also needs a CLIP-class model — e5 is text-only and produces a *different* vector space | **M** |
| **Inventory / availability ranking** | `availability_s`, `inv_total_i` indexed | Never used in ranking or filtering. Out-of-stock products rank identically to in-stock ones | **S** |
| **Behavioural events** | Full capture, consent, HMAC, DSAR, purge job | Off by default; needs a DPIA and a consent decision before it can be switched on | **S** + decision |
| **Cross-lingual precision** | Retrieval now works | Ranks 1–5 are still unrelated. Fusion weighting or a relevance floor needs tuning | **M** |

---

## Part C — Not built at all (verified absent)

| Thing | Verified how | Notes |
|---|---|---|
| **Endeca config importer** | `endeca` appears only in code comments | 🔴 See below — this is the gap that most undermines the positioning |
| **Platform connectors** | No ATG / WCS / Shopify / SFCC module | Adapter contract is defined and stable |
| **Recommendations** | `recommend` matches nothing in `src/*.py` | Not even a registered widget type |
| **Thesaurus** | no `broader` / `narrower` / `thesaur` | Synonyms only |
| **SEO URL resolution** | no `seo_url` / `canonical_url` | A comment in `model/context.py` admits it |
| **SSO / OIDC** | comments only — *"the seam where OIDC will arrive"* | The seam is real; the implementation is not |
| **Approval workflow** | nothing | Audit records changes, does not gate them |
| **Learning to rank** | nothing | Needs real click traffic first |
| **Price-aware ranking** | nothing | |
| **High availability** | 1 shard, 1 replica, 1 node | |

### 🔴 The contradiction at the centre

The product is positioned as an **Endeca migration instrument**. The strongest
claim in the document is that a merchandiser's existing configuration carries
across — pages, triggers, cartridges, boosts, pins.

**There is no importer.** Not a parser, not a mapping tool, not a spike. A
customer with twelve years of Endeca configuration would have to re-author all of
it by hand, which is precisely the objection the whole positioning exists to
answer.

Everything needed to *receive* that configuration exists and is tested. What is
missing is the thing that reads Endeca's side.

---

## Part D — The plan

Sequenced by *return per unit of work*, not by how interesting the work is.

### Phase 0 — Close what is already 80% done (days, not weeks)

Highest return in the whole plan. Each is small, each removes a "supported but
unreachable" trap, and together they close obvious commerce gaps.

- **0.1 Expose `collapse` on the search request.** One request field, wire to the
  plan, tests for grouped variants. Turns a dormant adapter feature into variant
  rollup — a feature every commerce catalogue needs.
- **0.2 Availability-aware ranking.** A default bury for out-of-stock, and a
  filter option. Both fields are already indexed.
- **0.3 Typeahead endpoint.** `GET /suggest` over the existing vocabulary plus
  product titles. The page type already exists.
- **0.4 Cross-lingual precision.** Ranks 1–5 are noise. Try: a relevance floor on
  the vector branch, and a fusion weight sweep. Measure with `tools/xling_probe.py`.

### Phase 1 — Make "migration instrument" true (the positioning debt)

- **1.1 Endeca configuration importer.** Read an Endeca XM export and emit Anvi
  pages, triggers, cartridges, boosts and pins. Start with a *report* — "here is
  what we found and what we can map" — before writing anything. That report is
  itself a sales artefact.
- **1.2 First platform connector.** Shopify is the cleanest REST surface and
  proves the adapter contract; ATG is the actual target audience. Recommend
  Shopify first to validate the contract, ATG second.
- **1.3 Merchandising config export/import.** Portability and backup, and the
  same machinery Phase 1.1 needs.

### Phase 2 — Production readiness (blocks a real deployment)

- **2.1 High availability.** The documented path: stateless API+Solr nodes behind
  a load balancer, each rebuilt from Postgres, indexing on a separate worker. No
  ZooKeeper ensemble. Until this exists, the honest answer to a search architect
  is "not yet".
- **2.2 SSO / OIDC** for merchandisers. The auth seam was designed for it.
- **2.3 Approval workflow.** Two-person rule on merchandising changes.

### Phase 3 — Growth features

- **3.1 Recommendations.** Similar-items is cheap: the embeddings already exist,
  so it is a kNN query against `text_vector` excluding the seed. Co-purchase and
  trending need event data, so they depend on Phase 4.
- **3.2 Thesaurus** — broader/narrower over the existing synonym store.
- **3.3 SEO URL resolution.**
- **3.4 Image search** — needs a CLIP-class model and a second vector space.
- **3.5 Learning to rank** — depends on Phase 4.

### Phase 4 — Decisions only you can make

- Enable behavioural capture (needs a DPIA and a consent design).
- Commission a penetration test.
- Answer a SIG / CAIQ questionnaire.

---

## Dependency notes

- **LTR and co-purchase recommendations both require events**, which require the
  Phase 4 privacy decision. Nothing in Phase 3 that depends on clicks can start
  before that.
- **Image search cannot reuse e5-small.** A CLIP-class model produces a different
  vector space, so `image_vector` and `text_vector` are not comparable without a
  shared encoder.
- **Phase 1.1 and 1.3 share machinery** — do the importer's internal model and
  the export format together or they will diverge.
- **Phase 0 has no dependencies** and can start immediately.
