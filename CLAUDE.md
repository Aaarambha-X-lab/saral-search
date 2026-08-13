# saral-search — project hub

Commerce search platform on **Solr 10**. Python package is `csearch`; the repo is
`github.com/Aaarambha-X-lab/saral-search`. Read this first.

## What it is

An **Endeca migration instrument** with a differentiator attached. Parity features (match modes,
ranking stack, merchandising rules, guided navigation) exist so an Endeca deployment can be moved
across and *measured* rather than argued about. The differentiator is cross-lingual semantic
retrieval: a Spanish query finds an English product.

Source of truth for design: `docs/superpowers/specs/2026-08-12-query-features-design.md`.
Read §3 before changing anything about ranking — it records what was measured, including several
things that turned out to be false.

## Dev environment — LOCAL, no Docker

```bash
./ops/bin/start-dev.sh        # brew postgresql@17 + ~/opt/solr-10.0.0 on :8983, creates csearch_test
./ops/bin/init-db.sh          # create the application schema -- REQUIRED, see below
uv run pytest                 # 265 tests
uv run ruff check .
uv run uvicorn csearch.api.app:app --port 8080     # the HTTP API
```

🔴 **Run `init-db.sh` after every test run.** The `db` fixture creates its tables and **drops them
at teardown**, so a green suite leaves the dev database with no schema at all. That is not
hypothetical: the API served searches with HTTP 200 while `rules` and `synonyms` did not exist,
because `PipelineRunner` records a stage exception in `diag` and keeps going. `/health` now reports
`missing_tables` for exactly this.

There is no Docker on this machine. Solr 10 runs SolrCloud by default with embedded ZooKeeper on
`:9983`; the old `-c` flag errors out.

**Changing the Solr schema:**

```bash
./ops/bin/push-solr-config.sh <field_to_verify>
```

Never `zk upconfig` by hand. Editing `ops/solr/configsets/catalog/conf/` does nothing on its own —
SolrCloud reads from ZooKeeper — and **an invalid configset fails silently**: Solr keeps the last
good schema and `RELOAD` still answers `"status": 0`. The script validates XML before uploading and
asserts the field is live afterwards.

## Architecture

```
model/      pure data. Engine-agnostic plans and contexts. Imports nothing.
fragments/  owns Postgres. Source of truth; Solr is a disposable projection.
enrich/     the enrichment DAG. e5-small under ONNX Runtime, hash-gated.
index/      owns Solr. THE ONLY module that knows Solr syntax exists.
rules/      merchandiser rules + synonyms. Engine-agnostic by construction.
nav/        guided navigation. Pure computation over facet counts, no I/O.
feed/       ingestion. Claims in, canonical documents out. Monotonic guard,
            orphan replay, blue/green reindex with verify-before-swap.
query/      the pipeline. parse -> synonyms -> rules -> retrieve -> navigate -> spell -> present.
api/        the composition root. FastAPI. The ONE module allowed to know about
            Postgres, Solr, rules and the pipeline at once -- wiring them is its job.
```

**Endpoints:** `GET /health` · `POST /search` · `PUT|GET|DELETE /rules/{id}` · `PUT|GET /synonyms/{id}` ·
`POST /feed/{domain}` · `GET /feed/status/{batch_id}` · `GET /feed/orphans` · `POST /admin/reindex`.
Tenancy comes from the `X-Tenant-Id` header, **never the body** — a `tenant_id` in the body is a
422, not a silently ignored field. ⚠️ That header is a placeholder for real auth: it must be set by
an authenticating gateway and never accepted from the public internet.

**`tests/test_layering.py` enforces these boundaries.** Adding a module means adding it to
`FORBIDDEN`. `EXEMPT` holds `(module, import)` pairs, deliberately tiny — `rules/store.py` and
`rules/schema.py` may import sqlalchemy and nothing else in `rules/` may. That is what makes "the
rule engine knows nothing about storage" a checked statement instead of a hope.

## Traps this repo has already paid for

Every one of these produced green tests or a success response while being broken.

1. **`live`-marked tests are NOT excluded from the default run.** `addopts` only drops `spike`.
   They skip via fixture when a service is down, so a broken Solr turns the suite red, not yellow.
2. **A double hyphen inside an XML comment is invalid XML.** Solr discards the whole schema, keeps
   the previous one, and `RELOAD` still returns `status: 0`. Cost: 20 minutes of chasing a
   phantom cache. Use `push-solr-config.sh`.
3. **`/select` must be POST, never GET.** A real 384-dim vector serialises to a ~8,950-char URL
   against Jetty's 8192-byte `requestHeaderSize` → **414 on every semantic query**. This hid behind
   77 green tests because the only vector fixture was `[0.1, 0.2]`.
4. **Vector test fixtures must be full-precision and roughly half negative.** `[0.05] * 384` is
   2,733 chars and sails under the limit — it passes against the broken GET and proves nothing.
5. **`rq={!rerank}` and `sort` are mutually exclusive** — Solr keeps the rerank and silently drops
   the sort. `SolrAdapter` raises `SortRerankConflictError` rather than allow it; the pipeline
   avoids it by running two branches and fusing in the application layer.
6. **`mm` and explicit boolean operators do not mix.** `(shoe OR sneakers)` with `mm=100%`
   returns **zero** — edismax applies mm to the OR'd clauses and demands both. So enabling a
   synonym silently broke the query it was meant to fix, under the DEFAULT match mode, while every
   synonym unit test passed. Expansion now emits `+(shoe OR sneakers)` when all terms are required.
7. **A kNN reranker with no base query reranks noise.** `rq={!rerank}` only reorders the first
   `reRankDocs` of `q`, and with no lexical strategy `q` is `*:*`. Vector-only nDCG@10 was 0.009
   — "bathroom fan" returned *The Skyrim Library*. Invisible at 40 documents (40 < reRankDocs=50).
8. **The tenant filter is a security boundary.** doc_ids are namespaced `tenant!site!sku`, but the
   QUERY was not filtered by tenant until 2026-08-12 — two tenants sharing a `site_id` saw each
   other's products. The existing tenancy tests missed it: they covered *rules*, not *products*.
9. **A test fixture that cannot discriminate is not a test.** Three separate cases here:
   a 2-element vector, `mm` tests whose query terms did not overlap, and a pin test that never
   asserted the baseline order. Each now carries an assertion that fails if it stops discriminating.

## What is measured, and what is not

Measured on **4,998 real Amazon products with 5,482 HUMAN judgements** (ESCI, Apache-2.0):

| | nDCG@10 |
|---|---|
| lexical only | 0.527 |
| vector only | 0.492 |
| **fusion RRF** | **0.537** |
| fusion weighted | 0.535 |

- 🔴 **RETRACTED: "vector beats lexical by +0.206".** That was measured against a judged set we
  wrote ourselves, full of deliberate vocabulary mismatches — an exam written around the
  candidate. On human judgements vector **loses** to lexical by 0.035.
- 🟢 **Fusion wins by +0.010** and is earning it for the first time: the branches fail on
  different queries.
- 🔴 **RRF vs weighted is still undecided** (0.002). Three judged sets have failed to separate them.
- 🔴 **Scalar quantization is blocked** on Solr 10.0.0 — `DenseVectorField` references no
  ScalarQuantized format. See spec §3.6.1 for the probe.

**Recall@K on the same corpus** (`tools/eval_recall.py`, spec §3.9) — answers what nDCG cannot:
*is the right answer in the pool at all*, which is the only question that gates a reranker.

| recall@50, grade ≥ 2 | |
|---|---|
| lexical `all` *(the default)* | **0.133** |
| lexical `all_partial` | 0.494 |
| lexical `any` | 0.613 |
| vector | 0.575 |
| **fusion RRF** | **0.645** |

- 🟢 **FIXED 2026-08-12: the default is now `all_partial`.** It was `all` (mm=100%), which returned
  ZERO documents for 133 of 191 real queries (70%).
  `mm=100%` demands every term appear in a title, which long queries never satisfy — trap #6 in a
  second form. Scoped honestly: 74% zero for >3-word queries, 35% for ≤3 words, and ESCI queries
  average 6.2 words, so real traffic will be less severe. Changing the default is **open question
  §8.5**, resolved in favour of parity. `any` scores 0.119 higher on recall@50 but abandons
  MatchAll semantics. Pinned by `tests/query/test_match_mode_default.py`.
- 🟢 **Reranking is gated GO, at pool depth 50.** 84.8% of queries already hold an Exact document
  in the top 50. But its value is **reordering, not widening**: 79.6% already have one in the top
  10, so widening 10 → 50 gains just +5.2pp, and depth 200 adds +3.2pp for 4× the inference.
- 🟢 Fusion RRF wins at every depth on a metric independent of nDCG. Vector's distinct
  contribution is **coverage** — 0 zero-result queries against lexical's 5.
- ⚠️ The corpus **is** the judged set (4,998 products = 4,998 judged docs), so production recall
  will be lower. This ranks configurations; it is not a production recall claim.

## Deliberately not built

- **LTR** — needs real click traffic. A model trained on synthetic clicks is a model of nothing.
- **Voice** — needs ASR; an external service and a privacy decision, not a search feature.
- **Image search** — `image_vector` and the orchestrator are ready, so this is wiring plus a
  model. ⚠️ e5-small is text-only: a CLIP-class model produces a **different** vector space, so
  `image_vector` cannot be compared against `text_vector` without a shared encoder.

## Conventions

- **TDD, against live Postgres and Solr. No mocks** — that is how the core found ~14 defects.
- **Ranking changes must move nDCG@10** (`tools/eval_configs.py`) or they are not changes worth
  making.
- Plans live in `docs/superpowers/plans/`, specs in `docs/superpowers/specs/`.
