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
uv run pytest                 # 237 tests
uv run ruff check .
```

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
query/      the pipeline. parse -> synonyms -> rules -> retrieve -> navigate -> spell -> present.
```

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
6. **A test fixture that cannot discriminate is not a test.** Three separate cases here:
   a 2-element vector, `mm` tests whose query terms did not overlap, and a pin test that never
   asserted the baseline order. Each now carries an assertion that fails if it stops discriminating.

## What is measured, and what is not

- 🟢 **The differentiator is real:** vector beats lexical by **+0.206 nDCG@10** on the judged set,
  and on vocabulary mismatches lexical scores exactly zero (`"sneakers"`: 0.000 vs 0.904).
- 🟡 **Fusion beats vector-only by +0.004** — noise. Hybrid is justified by the lexical branch
  owning facets and the sort stack, **not** by relevance.
- 🔴 **RRF vs weighted is undecided.** Both 0.899 on a set that separates other configurations by
  0.21. The `rrf` default rests on a mechanism argument (incomparable score scales), not evidence.
- 🔴 **Judgements are authored, not observed.** Good for regressions and for ranking two
  candidates. **Not a production recall claim.**
- 🔴 **Scalar quantization is blocked** on Solr 10.0.0 — `DenseVectorField` references no
  ScalarQuantized format. See spec §3.6.1 for the probe.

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
