# Anvi — project hub

Commerce search platform on **Solr 10**. Python package is `csearch`; the repo is
`github.com/Aaarambha-X-lab/saral-search`. **Default branch is now `master`** (2026-08-15);
`feature/core-foundation` still exists at the same commit. VPS3 tracks `origin/master`.

## What it is

An **Endeca migration instrument** with a differentiator attached. Parity features (match modes,
ranking stack, merchandising rules, guided navigation) exist so an Endeca deployment can be moved
across and *measured* rather than argued about. The differentiator is cross-lingual semantic
retrieval: a Spanish query finds an English product.

🟢 **Cross-lingual WORKS as of 2026-08-15 — and the bug was ours.** `ventilador de techo` returned
air vents because the lexical fallback ran BEFORE the vector branch: loosening to `any` matches the
Spanish preposition **"de"**, which is in nearly every Spanish title in the corpus, pulling in 38
arbitrary products at fusion weight 1.0 against the vector branch's 0.4. Trying the vector branch
first moved the first real ventilation fan from **rank 26 → rank 6** (Panasonic WhisperCeiling),
with `title_en:ventilador` = **0 documents** — so it genuinely crossed languages. ⚠️ Ranks 1-5 are
still unrelated WITHOUT reranking. 🟢 **MEASURED 2026-08-15: `rerank=true` takes the first
real fan from rank 6 → rank 2** (3 of the top 6 are fans, vs 1 of 6), and the English control is
unchanged at rank 1 either way. The English-trained `ms-marco-MiniLM-L6` helps cross-lingually
anyway — the DOCUMENTS are English, so the cross-encoder is doing English document understanding.
A multilingual reranker is still worth testing but is no longer urgent. Pinned by
`tests/query/test_vector_tried_before_fallback.py`, which fails if the order is tidied back.

**Start with [`docs/OVERVIEW.md`](docs/OVERVIEW.md)** — the whole system in one document, including
what was measured and what does not work. Then this file for working detail.

Source of truth for design: `docs/superpowers/specs/2026-08-12-query-features-design.md`.
Read §3 before changing anything about ranking — it records what was measured, including several
things that turned out to be false.

## Dev environment — LOCAL, no Docker

```bash
./ops/bin/start-dev.sh        # brew postgresql@17 + ~/opt/solr-10.0.0 on :8983, creates csearch_test
./ops/bin/init-db.sh          # create the application schema -- REQUIRED, see below
./ops/bin/init-workbench.sh   # Django migrate + Wagtail root page/site -- ALSO required, see below
uv run pytest                 # 1457 tests
uv run ruff check .
uv run uvicorn csearch.api.app:app --port 8080     # API *and* workbench, one process
```

The workbench (Wagtail) is served by the SAME uvicorn process at `/workbench/`. There is no second
service and no second port.

🔴 **Run `init-db.sh` after every test run.** The `db` fixture creates its tables and **drops them
at teardown**, so a green suite leaves the dev database with no schema at all. That is not
hypothetical: the API served searches with HTTP 200 while `rules` and `synonyms` did not exist,
because `PipelineRunner` records a stage exception in `diag` and keeps going. `/health` now reports
`missing_tables` for exactly this.

🔴 **Run `init-workbench.sh` after every test run too.** One test
(`test_screen_links_and_form_actions_carry_the_MOUNT_PREFIX`) must use `transaction=True`, because
`TestClient` drives the ASGI app in a separate thread with its own connection and cannot otherwise
see the session row. pytest-django then FLUSHES every Django table at teardown, deleting the
`Locale`, root `Page` and default `Site` that Wagtail's migrations created. `/workbench/admin/` then
answers **HTTP 500** with `NoReverseMatch: wagtailadmin_explore` — a message that says nothing about
its cause. `migrate` will not fix it: the migrations are already applied, and nothing notices their
DATA was removed.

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
auth/       API keys and permission checks. Credential -> Principal, and nothing
            downstream touches a key -- that seam is where OIDC will arrive.
audit/      the append-only trail. The audit row is written INSIDE the changing
            store's transaction, so a change and its record commit together.
model/      pure data. Engine-agnostic plans and contexts. Imports nothing.
fragments/  owns Postgres. Source of truth; Solr is a disposable projection.
enrich/     the enrichment DAG. e5-small under ONNX Runtime, hash-gated.
index/      owns Solr. THE ONLY module that knows Solr syntax exists.
            🔴 ATTRIBUTE TYPE CONFLICTS. `_attr_field` typed an attribute by the
            value of THAT document, so `size = 10` and `size = "10.5"` landed in
            attr_i_size and attr_s_size -- one attribute in TWO fields, the facet
            showing half the catalogue, a range filter matching half the documents,
            and no error anywhere. `resolve_attribute_types()` is pure and returns
            (first-seen types, conflicts); registry/type_store.AttributeTypeLedger
            persists them per tenant and the feed passes the ledger in as
            `known_types`, exactly as it passes `policy`. FIRST-SEEN WINS -- the
            insert is ON CONFLICT DO NOTHING so two workers cannot each decide a
            type. Conflicts are reported ONCE PER KEY: a 400k push with one bad
            attribute would otherwise produce 400k rows.
            ⚠️ Only the value-type FALLBACK path can conflict; a registry policy
            names a stable solr_field. `GET /schema/discovered` (admin) reports the
            inferred schema, the conflicts, and says so about its own scope.
rules/      merchandiser rules + synonyms. Engine-agnostic by construction.
nav/        guided navigation. Pure computation over facet counts, no I/O.
feed/       ingestion. Claims in, canonical documents out. Monotonic guard,
            orphan replay, blue/green reindex with verify-before-swap.
query/      the pipeline. parse -> synonyms -> page -> rules -> retrieve -> rerank ->
            navigate -> attributes -> spell -> constraints -> present.
            🔴 **ELEVEN stages**, captured from the running composition root on
            2026-08-18 and pinned by tests/query/test_frozen_pipeline_order.py.
            This line said TEN and omitted `constraints`, while the docstring on
            Services.pipeline names only SEVEN. Both were wrong, which is why the
            test reads the list from the code rather than from either document.
api/        the composition root. FastAPI. The ONE module allowed to know about
            Postgres, Solr, rules and the pipeline at once -- wiring them is its job.
capability/ what this deployment can do, produced by EXECUTING the system.
            capability/declare.py holds the frozen `Capability` type, the `SKELETON`
            of named pipeline slots (core owns the ORDER; a capability only says
            which slot it FILLS, never where the slot goes) and `CAPABILITIES`, an
            in-code MappingProxyType validated at IMPORT time so a bad declaration
            fails the build. 🔴 The database will store only booleans naming these
            entries -- resolving a name from a DB value to a callable would make
            Postgres write access into code execution, which
            tests/capability/test_no_dynamic_lookup.py forbids by scanning source.
            capability/resolve.py is the RESOLVER:
            effective = deployment ∩ tenant ∩ runtime ∩ privacy ∩ health, evaluated
            in that order and stopping at the FIRST failure, so the reason reported
            is the most actionable. 🔴 `validate_activation` NEVER auto-cascades:
            enabling `personalize` while `signals` is off RAISES rather than turning
            behavioural capture on as a side effect. 🔴 Probes EXECUTE (load the
            ONNX graph) rather than stat the file -- api/deps.py:126 stats, and a
            zero-byte model passes a stat. 🔴 `tenant_capability` is writable ONLY
            via ops/bin/capability.py; tests/capability/test_cli.py parses src/ and
            fails on a write from any api module. A privacy_sensitive capability
            additionally needs --acknowledge-dpia.
            🟢 The pipeline is now built FROM the Resolution:
            `Services.pipeline(PipelineKey)` assembles PROVIDERS and
            query/compose.build_pipeline walks capability.declare.SKELETON. An
            unfilled optional slot is OMITTED, never stubbed. Two tenants in one
            process get DIFFERENT pipelines -- impossible before, when the pipeline
            was one hardcoded list for the whole deployment.
            🔴 Each capability OWNS the stage that fills its slot: PageStage lives
            in experience/, RulesStage and SynonymStage in rules/.
            tests/test_layering.py::test_core_does_not_import_an_optional_capability
            fails the build if core reaches back. That move also forced PageType out
            of experience/trigger.py into model/enums.py -- model/ must import
            NOTHING, and it had been importing an optional capability.
            ⚠️ The api test fixture PROVISIONS rules+cms+semantic for its tenants.
            The gating itself is proven in tests/api/test_pipeline_from_resolution.py
            against a tenant with no rows at all.
            🟢 The DEGRADATION CONTRACT is live. `requires(capability)` gates the
            13 routes capabilities declare: 🔴 **404 when off** at the deployment,
            tenant or privacy gate -- NOT 501, which would confirm the software
            contains the feature and disclose the roadmap to an unauthenticated
            prober -- and the body carries NO detail. **503** when it is ON but its
            runtime probe or health gate failed: "here and broken" is an operator's
            problem and must not look like a deployment choice.
            `GET /capabilities` is CALLER-SCOPED: a search key sees effective NAMES,
            an admin key also sees gate REASONS (a detail like "model not found at
            /opt/..." discloses filesystem layout). `query_modes` are now DERIVED
            from the resolution, so that module's "nothing here is hand-written"
            claim is finally true. Every search response carries
            `diag.capabilities.{effective,suppressed}`.
            `GET /architecture` is an admin-only attestation: commit, ACTIVE
            pipeline topology with the concrete provider class per slot, model
            SHA-256, and the test-evidence summary -- which states honestly when
            there is no artifact.
            🔴 Runtime probes are cached PER PROCESS. They were re-probed on every
            request, and probe_model_dir() LOADS the ONNX graph -- ~130MB per
            search. Caught by the rate-limit test, which stopped seeing 429s because
            requests became slow enough for the token bucket to refill between them.
            The HEALTH gate is deliberately NOT cached; that one is meant to move.
🎨 DESIGN SYSTEM. static/workbench/workbench.css is the DAYLIGHT counterpart of
            the console: the same brass-and-charcoal palette, Instrument Serif over
            DM Mono, inverted for a screen someone stares at all day. Both files now
            speak ONE token vocabulary (paper/card/sunk/line, ink..ink-4, amber,
            hit/warn/err/variant) -- renamed on 2026-08-18 with the console's VALUES
            untouched.
            🔴 NOTHING is hardcoded. Colours, FONTS and spacing all come from :root,
            and tests/workbench/test_design_system.py (18 assertions) fails the build
            on: an undefined token, a dead token, a hex outside :root, a font family
            outside :root/@font-face, an inline style that is not a pure custom
            property, an outbound URL, or a contrast pair below its WCAG floor.
            🔴 That contrast test REJECTED FOUR hand-picked values from the design
            spec before a line of CSS changed. Nobody notices a 3.7:1 label by
            looking.
            🔴 EDIT static/, NEVER _static/ -- the latter is the collectstatic output
            and an edit there survives until the next collect. A test asserts they
            agree. Fonts are SELF-HOSTED in static/workbench/fonts/; a Google Fonts
            CDN is an outbound request on every admin page load.
            ⚠️ DEBUG=False enables Django's cached template loader, so a template
            edit needs a server restart to show up.
events/     behavioural capture. OFF in production (no CSEARCH_EVENT_PEPPER).
            🔴 `subject_id` on an event is the LEDGER'S RANDOM UUID, not the
            HMAC. It used to be the HMAC and that could not be repaired later:
            rotating the pepper orphaned every row, so erasure found nothing and
            REPORTED SUCCESS. events/ledger.py maps identifier -> random uuid,
            keyed by HMAC(pepper, tenant‖raw) -- a bare SHA-256 would be
            brute-forceable for an email or phone number, on the one table that
            maps to a human. Erasure deletes the ledger row; the history becomes
            permanently unlinkable (crypto-shredding).
            ⚠️ Rotation is LAZY and cannot be otherwise: re-keying needs the raw
            identifier, which is deliberately not stored, so a row is re-stamped
            the next time that shopper appears. The previous pepper stays
            readable and `forget()` erases under BOTH -- a shopper who never
            returned after a rotation is still reachable by a DSAR.
            🔴 events/impressions.py is what makes a click trainable. Before
            2026-08-20 there was NO `query_id` in the codebase at all, so a click
            was an isolated fact in a result set nobody could reconstruct. The
            impression records the rendered doc_ids IN ORDER, each document's
            features, the rules that fired, which docs were pinned, the model
            version and the fallback flag -- none of it recoverable later.
            Written from api/ (query/ is CORE, events/ is OPTIONAL) and ONLY
            when `signals` is EFFECTIVE.
            🔴 Its durability is NEITHER query_log's nor audit_log's: never
            raises (a search must not fail for it) and never silent (a drop
            corrupts a training pair, so `dropped` is counted and logged).
            🔴 RANGE-partitioned by month; retention is DROP TABLE. A partitioned
            parent with no matching child REJECTS the insert, so
            ops/bin/partition-events.py must run from cron AHEAD of time.
            NOT done on the write path: creating a partition is DDL and takes an
            ACCESS EXCLUSIVE lock on the parent.
            ⚠️ `Impression.at` is REQUIRED and is the SEARCH time, not the write
            time. A UNIQUE index on a partitioned table must include the
            partition key, so with a defaulted `at` a RETRY inserts a second row
            and double-counts every position. Caught by the idempotency test.
observe/    query telemetry + rate limiting + REDACTION. observe/redact.py runs
            inside PostgresQueryLog.record() -- the only writer, so the rule
            cannot be forgotten by the next caller -- and on WRITE, because
            redacting on read leaves the raw value in the table. Measured: 0
            false positives over the 26,416 real queries in the judged set.
            ⚠️ Catches FORMATTED identifiers only. "jane smith montreal" is
            indistinguishable from a brand and a place; retention carries that.
workbench/  the merchandiser workbench. Django + Wagtail, MOUNTED INSIDE the FastAPI
            app at /workbench. An admin SHELL, not an ORM: pages and widgets stay
            pydantic in experience/, and the widget forms are GENERATED from
            model_json_schema() so the screens and the API cannot drift.
            workbench/services.py is the only module allowed to reach into csearch.
```

**Endpoints:** `GET /health` · `POST /search` · `PUT|GET|DELETE /rules/{id}` · `PUT|GET /synonyms/{id}` ·
`POST /feed/{domain}` · `GET /feed/status/{batch_id}` · `GET /feed/orphans` · `POST /admin/reindex`.

**Workbench:** `/workbench/inspector/` (S1, why a page resolves) · `/workbench/tree/` (S2, the
nav_state hierarchy) · `/workbench/editor/` (S3+S4, Lego page editor) · `/workbench/preview/` (S5) · `/workbench/timeline/` (S6) · `/workbench/synonyms/` (S8) · `/workbench/health/` (S7, **leads with FALLBACK RATE**) · `/workbench/admin/`
(Wagtail's own admin, for logins). A login needs a `WorkbenchProfile` binding it to one tenant, or
it is **403** — the tenant comes from the session and a `?tenant=` in the URL is ignored. The
workbench and the API authenticate DIFFERENTLY on purpose: a session cookie for humans, a bearer key
for machines. A Django login is not an API credential.

**API auth is a bearer API key.** `Authorization: Bearer sk_live_<key_id>_<secret>`; the tenant comes
from the KEY and there is no input that can change it. `X-Tenant-Id` is **deleted** — a request
carrying it gets 401 like any other unauthenticated one. Mint keys with `./ops/bin/apikey.py issue`.

Scopes are `search` and `admin`, and **`admin` does NOT imply `search`** — a key's grants are exactly
what was written on it. A storefront holds `search` alone, so it cannot rewrite merchandising. A key
may name `sites`; a request for a site it does not list is **403, never an empty result**.
401 never says which part was wrong (missing / unknown / wrong secret / expired / revoked are
indistinguishable), because differing responses let an attacker enumerate valid key ids.

⚠️ **Every page write is AUDITED and the actor is REQUIRED** — `PageService.save(page, actor)` has
no default, because "we could not determine who" must never look like a real actor. The API records `api_key:<key_id>`, the workbench
`workbench:<username>`, and `apikey.py` the shell user. Audited: **pages, rules, synonyms and
API key issue/revoke** — issuing a key GRANTS ACCESS, so it matters more than any page edit, and the
trail never records `key_hash`. The trail is append-only
(`tests/audit/test_append_only.py` scans `src/` and fails on any `audit_log.update/delete`), and it
is written in the SAME transaction as the change — a separate connection would leave records of
changes that rolled back. ⚠️ That is an application guarantee, not a database one; a customer who
must resist database access needs INSERT+SELECT-only grants (see `docs/SECURITY.md`).

⚠️ **A page may only be written through `PageService.save`**, which validates then puts.
`validate_page` used to live in `api/app.py`, which was correct only while the API was the sole
writer. `tests/test_single_write_path.py` scans `src/` and fails if anything else calls `pages.put`.

**Rate limiting is per CREDENTIAL** (token bucket, 429 + `Retry-After`, `CSEARCH_RATE_LIMIT_PER_MINUTE`,
`0` = unlimited). 🔴 **In-process** — N uvicorn workers permit N× the rate; VPS3 runs 1 worker, and
nothing warns you if that changes. Unauthenticated floods are NOT limited (auth runs first) — that
belongs at the proxy.

🔴 **Behavioural capture exists and is OFF without `CSEARCH_EVENT_PEPPER`.** Consent is an INPUT with
NO default (`unknown` = denied); `subject_id` = HMAC(pepper, tenant‖raw) so the raw identifier is
never stored; DSAR export/erase take the identifier in the BODY (a URL path would log it). **Events
never reach Solr** — a rebuild would undo an erasure — and a test enforces that. **Pseudonymisation
is NOT anonymisation**: still personal data, DSARs still apply. Rotating the pepper ORPHANS old rows
and breaks erasure for them. Customer-facing: `docs/PRIVACY.md`.

**Solr auth is SUPPORTED but OFF by default** — `CSEARCH_SOLR_USER`/`CSEARCH_SOLR_PASSWORD`, enabled
by `ops/bin/enable-solr-auth.sh`. 🔴 **Order matters:** credentials into `.env` → restart the app →
*then* run the script. Solr enforces the instant `security.json` lands in ZooKeeper, so doing it the
other way round is a self-inflicted outage. Customer-facing deployment steps live in
`docs/HARDENING.md`.

🔴 **A nonsense query returns 207 results with `fell_back=yes`** (measured on prod 2026-08-13). The
strict pass finds nothing and the pipeline loosens, so **zero-result queries are RARE because the
fallback hides them** — Query Health (S7) should lead with the FALLBACK RATE, not the zero-result
count it was specced around.

**`query_log` is BEST EFFORT and `audit_log` is ATOMIC** — the contrast is deliberate. Telemetry must
never fail a shopper's search; evidence must never be lost. `query_log` has no user/session/IP column
and a test enforces that, but free-text queries can still contain PII, so
`ops/bin/purge-query-log.py` enforces retention from cron.

🔴 **`PageResolver.resolve(include_drafts=True)` is for the workbench PREVIEW ONLY.** It defaults to
False so the query pipeline keeps the property that a draft can never reach a shopper. The
resolution walk is ONE component (`workbench/resolution.py`) shared by S1 and S5 — the screens spec
requires that, so the two cannot disagree about why a page won.

🟢 **Cross-encoder reranking is WIRED and OPT-IN** (`rerank: true` per request; model absent = stage
does nothing). **MEASURED before wiring: nDCG@10 0.533 → 0.569 (+0.035)** on 5,482 human judgements —
3x the gain fusion earned. Cost on VPS3 (4 cores, no GPU): **112ms → 266ms**.
🔴 **Pinned docs are NOT reranked and not even scored** — a model reordering a pin would silently
overrule a merchandiser. 🔴 **The pool IS `rows`**, so `rows` < `rerank_depth` under-delivers; diag
says `shallow_pool` when that happens. The earlier "gated GO at depth 50" came from RECALL and only
showed the ceiling exists — it did NOT show the reranker reaches it.

**Tenant isolation is a checked BOUNDARY, at two layers.**
`tests/api/test_isolation_boundary.py` is driven by the app's own route table: every route must be
classified as `NO_TENANT_DATA` or `ISOLATION_TESTED` (naming its proof), so a NEW endpoint fails the
build until someone decides. `tests/test_tenant_scoping.py` works one layer down, over every store
method taking a `tenant_id`.

🔴 **Both layers are needed, and that was demonstrated, not assumed.** Removing the tenant filter
from `PostgresPageStore.list_all` left all 17 route tests GREEN — `list_all` is reachable only from
the workbench, whose tenancy tests use the IN-MEMORY repo and cannot see a broken SQL filter.

**`tests/test_layering.py` enforces these boundaries.** Adding a module means adding it to
`FORBIDDEN`. `EXEMPT` holds `(module, import)` pairs, deliberately tiny — `rules/store.py` and
`rules/schema.py` may import sqlalchemy and nothing else in `rules/` may. That is what makes "the
rule engine knows nothing about storage" a checked statement instead of a hope.

## Traps this repo has already paid for

0. 🔴 **`tools/load_esci.py` OVERWRITES `tools/judged_set_esci.json`.** Running it to
   seed a demo replaced the committed 26,416-query / 502,289-judgement set with the
   191 queries that run happened to load -- a strict subset, silently, as a side
   effect of a step whose stated purpose was indexing products. Recovered with
   `git checkout -- tools/judged_set_esci.json`. **Check `git status` after any
   corpus load**, and pass `--out` or restore the file if you only wanted the index.
   The judged set is the evidence every relevance number in this repo rests on.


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
10. **Django's test client bypasses the mount.** The workbench is served at `/workbench/`, but
    `django.test.Client` talks to the URLconf directly at `/inspector/`. So hard-coded paths in a
    template pass all 29 view tests and **404 on every click in a browser** — found by driving a
    real browser, not by the suite. Use `{% url %}` and `reverse()`, never a literal path;
    `tests/api/test_workbench_mount.py` now drives the mount and asserts the prefix.
11. **`{# … #}` is a SINGLE-LINE comment in Django.** A multi-line one is not a comment at all: it
    renders as page text. It also became a third grid child of `.lego`, pushing the palette below
    the zones — a layout bug whose cause was a comment. Use `{% comment %}…{% endcomment %}`.
12. **The `db` fixture only created the tables whose schema module had been imported.** `pages`
    existed when some other test module happened to import `csearch.experience`, and not otherwise,
    so the suite was order-dependent. The fixture now imports every schema module, as
    `init-db.sh` already did.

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
  🟢 But the SUBSTRATE is built as of 2026-08-20 (Phase 0 of
  `docs/superpowers/specs/2026-08-20-behavioural-tier-design.md`): query_id,
  impressions with per-document features, crypto-shredding, redaction,
  partitioned retention. 🔴 `fuse()` was discarding the lexical and vector
  scores and RerankStage was discarding the cross-encoder's — the exact features
  LTR needs — so an impression logged before that fix would have had empty
  feature columns and nobody would have noticed until a model underperformed.
- **Voice** — needs ASR; an external service and a privacy decision, not a search feature.
- **Image search** — `image_vector` and the orchestrator are ready, so this is wiring plus a
  model. ⚠️ e5-small is text-only: a CLIP-class model produces a **different** vector space, so
  `image_vector` cannot be compared against `text_vector` without a shared encoder.

## 🔴 IDENTIFIER SEARCH — four indexed fields nobody was searching

Until 2026-08-23 a shopper pasting a part number got **nothing**. `sku`,
`product_id`, `mpn` and `gtin` are all indexed (`type="string"`) and populated,
and the lexical strategy queried only `title_en^3 brand_text^1.5 desc_en^0.5`.
Proven on the live ESCI collection:

```
q=sku:1441316698                                  -> 1 hit
the same string through the production field list -> 0 hits
```

**This was the SECOND time.** The comment above that field list records the
first: `desc_en` was "indexed, populated and NOT SEARCHED for a day". Indexing a
field and searching a field are different acts and nothing connects them.

🔴 **The obvious fix is WRONG and was measured to be wrong.** Adding the four
fields to `qf` changes edismax's `mm` computation for EVERY query:

| | |
|---|---|
| `"- it's not you (sara eckel)"` | **153 hits → 0** |
| nDCG@10 over 400 judged queries | 0.1421 → **0.1386** |

Same query, same `mm`, only the field COUNT changed. Every regression was a
query containing numbers.

🟢 **Shipped instead: a separate branch** (`RetrieveStage._identifier_branch`)
that runs ONLY when the strict pass found nothing, and BEFORE loosening. A query
that already works is never touched, so nDCG is **0.1421 → 0.1421** by
construction. Expressed as a `Filter` on a plan with no lexical strategy, so
edismax — and therefore `mm` — stays out of it entirely.

🔴 **`identifiers` is a copyField, populated at INDEX TIME**, fed by sku,
product_id, mpn, gtin and upc. The first version queried each source field in
turn — four Solr round trips on every zero-result query. A collection indexed
before the field existed has it in the schema and NOTHING in it, so the branch
finds nothing **silently**: an empty result is indistinguishable from "no such
identifier", and every unit test still passes because they drive a fake adapter.
`tests/api/test_identifier_search_live.py` is the one that catches it, and it
was verified to go red when the field is wrong. **A schema change here needs a
reindex.**

⚠️ No "does this look like a SKU" heuristic anywhere: that regex is wrong for
somebody's catalogue, because part numbers are words and words are part numbers.
Only whitespace is used to skip the lookup, because a `string` field cannot
match a multi-word value at all.

## 🔴 FED but not INDEXED — and the repo already had the list

`Identity` carries eight identifiers; the mapper wrote three. `mpn`, `upc` and
`legacy_id` were accepted by the feed, stored in Postgres and never indexed, so
a customer sends them, gets a 202, and finds them unsearchable. Two are also
copyField sources for `identifiers`, so identifier search shipped with dead
inputs. Fixed 2026-08-26; `legacy_id` also gained a schema field, and it matters
most of the three because this is an ENDECA MIGRATION instrument.

⚠️ **The repo already knew.** `tests/test_capability_manifest.py::KNOWN_UNINDEXED`
listed all three under *"alternate identifiers nobody searches by yet"* — true,
and self-fulfilling, since nothing searched by identifier at all. The audit
rediscovered an inventory that was already being kept; what changed is the
answer, not the knowledge. **Read that list before concluding a field is
missing by accident.**

Still on it as REAL gaps, unfixed: `merchandising.pinned_for_queries` /
`buried_for_queries`, `content.manufacturer`, `eligibility.country_of_origin` /
`state_restrictions` / `embargo_until`, `availability.lead_time_days` /
`inventory_by_location`, and the whole `relationships.*` set — which the
`recommend` capability will need.

`tests/index/test_fed_but_not_indexed.py` guards it. 🔴 It RUNS the mapper
rather than scanning its source: the first version matched
`"field": doc.identity.` with a regex and went blind the moment the projection
became a loop over `getattr`.

## 🟢 DEMO media — generated, and labelled as such

The ESCI parquet has **no price and no image column**. `ops/bin/seed-demo-media.py`
invents both and feeds them through the real ingestion path.

| | |
|---|---|
| prices | plausible-by-category, `.99`, ~1 in 5 on sale. A $900 pocket notebook discredits every number on the screen |
| tiles | flat data-URI SVG, brand initials, the word PLACEHOLDER. Not a URL — an image fetched from somewhere is an outbound request on a customer's page |
| source | 🔴 `pim`, not `demo-media`. The feed REFUSES an unconfigured source, correctly: it would rank below every known one and silently never win |
| removal | `DELETE FROM fragments WHERE source_id='pim' AND domain IN ('price','media')` |

⚠️ `Image.role` must be `hero`. `mapping.py` picks the display image with
`next(i.url for i in doc.images if i.role == "hero")` — any other role is
indexed and then silently never shown.

The console renders a thumbnail and a was/now price when they exist, and the
thumbnail COLUMN appears only when there is one: a fixed column leaves an empty
gutter on catalogues with no imagery, which reads as broken rather than absent.

## 🔴 WHICH fields are searched now comes from the REGISTRY

The hardcoded field list is what caused BOTH bugs above — a field becomes
searchable only when a human remembers to edit a literal, and twice nobody did.
The third case was worse and no audit would have found it: a **merchandiser**
marks a custom attribute `searchable` and nothing happens.

`AttributeDef.searchable`, `AttributeDef.search_weight` and
`AttributePolicy.search_fields` **already existed, complete and correct** — and
nothing called `search_fields`, while its sibling `facet_fields` three lines
above it was wired into the query path.

`RetrieveStage._search_fields()` now merges the registry OVER the measured core:

| | |
|---|---|
| no registry | `title 3.0 / brand 1.5 / desc 0.5` — exactly today |
| registry declares an attribute | merged in at its `search_weight` |
| registry re-weights a core field | the registry wins |
| registry is EMPTY | falls back to core, not to "search nothing" |

`diag.notes["search_fields_source"]` names which answered. ⚠️ Adding fields
changes `mm` for that tenant — the same effect measured above — but confined to
a tenant who declared them, and attributable through the diag note.

## 🟢 Embedding the DESCRIPTION: measured, and it does not matter

`document_text()` excludes the description, saying long copy "dilutes the
vector". **Measured 2026-08-23** (`tools/eval_embed_description.py`, vector
branch alone, 2,557 judged queries that land in the corpus):

| | nDCG@10 |
|---|---|
| title only (today) | 0.1324 |
| title + description (400 chars) | 0.1313 |

**delta -0.0011 — indistinguishable.** The claim is neither confirmed nor
refuted; on this corpus the recipe simply does not matter to the vector branch.
⚠️ It DOES cost: embedding took 99s → **333s**, 3.4x, for no measured gain. So
the exclusion stays — now for a recorded reason rather than an assumption.
⚠️ `desc_en` is still searched LEXICALLY at 0.5, where it was worth +0.042.

## 🔴 Embedding throughput — the number this repo quoted for weeks was WRONG

**Measured 2026-08-23 on VPS3 with `tools/measure_embed_throughput.py`:**

| | docs/s | 400k |
|---|---|---|
| **`TextEmbedder`, real `document_text()` output** | **158** | **0.7 h** |
| same model, longer synthetic prose (raw ORT) | 97.7 | 1.1 h |
| ~~"the embedder does 29.4 docs/s"~~ | ~~29.4~~ | ~~3.8 h~~ |

🔴 **29.4 was quoted in specs, source comments and four Gemini consults, and has
NO recorded measurement behind it anywhere.** It reached the consults through our
own context and came back cited as "KNOWN, measured on VPS3" — an unverified
number laundered into a fact by being asked about.

The real path is ~5x faster because `document_text()` emits a SHORT templated
string (`passage: title: X | brand: Y | category: Z`), not prose. Tokenised
length is what costs, so a fixture of long random text measures a document this
product never produces.

⚠️ **Always state how a throughput number was measured.** A uniform-length
fixture once measured 612 docs/s here — 20x wrong in the other direction.

**Profiled and ruled OUT as bottlenecks** (`tools/profile_ingest_nplus1.py`):
`vec.tolist()` is 27% of enrichment; `fragments_for_record` is an N+1 (24x
slower than a batched read, but only ~1 min at 400k); a per-batch Solr commit is
~114 ms (~3 min at 400k). All real, none large.

**ONNX threads** are capped by `CSEARCH_ONNX_THREADS` (default 0 = ORT uses every
core). Both sessions are built by `enrich/onnx.py` so they cannot diverge.
Measured cost of capping on VPS3: 3 threads 72.5% of default, 2 threads 53.1%,
1 thread 27.2%. ⚠️ Default deliberately unchanged — the same embedder serves
`embed_query` on the REQUEST path, so a global cap trades query latency for
indexing politeness and that trade is unmeasured.

## Conventions

- **TDD, against live Postgres and Solr. No mocks** — that is how the core found ~14 defects.
- **Ranking changes must move nDCG@10** (`tools/eval_configs.py`) or they are not changes worth
  making.
- Plans live in `docs/superpowers/plans/`, specs in `docs/superpowers/specs/`.
