# Experience Layer — CMS, Experience Manager, Preview/Publish, Signals

Status: **design, not started.** Written 2026-08-12 after running two candidate platforms locally.

Companion to `2026-08-11-commerce-search-core-design.md` (§9.2 named the layout contract "the
Experience Manager replacement" but did not say what builds it) and
`2026-08-12-query-features-design.md` (§3.9 measured the retrieval side).

---

## 0. Scope, and an honest warning about it

Four subsystems, requested together:

| | What it is |
|---|---|
| **CMS** | content storage + an editing UI a merchandiser can use |
| **XM** | Experience Manager: cartridges, page composition, placement rules |
| **Preview / publish** | see an unpublished change; move it to live under control |
| **Signals** | capture what shoppers did; personalise and experiment on it |

**These are four projects, not one.** They are specified together because they share the
`layout[]` contract, but they must be built and shipped separately. A single implementation plan
covering all four would be wrong. §5 gives the order.

---

## 1. Half of this is already built

The **runtime** half of Experience Manager exists. Nothing below re-implements it.

| Endeca XM concept | Where it already lives |
|---|---|
| Cartridge → slot | `content` effect (`zone`, `style`, `payload`) — `rules/model.py` |
| Page zones, deterministic order | `_ZONE_ORDER` — `query/stages/present.py` |
| Composed page response | `layout[]` slots — `present.py` |
| Trigger rules, priority, exclusivity | `RuleEngine` — `rules/engine.py` |
| Explainability | `diag.rules_fired`, `diag.stages`, `diag.notes` |

What is missing is the **authoring** half: typed cartridge schemas, a page model, content storage,
preview, publish workflow, and a UI.

**This asymmetry drives every decision in this document.** The expensive part of an Experience
Manager is the runtime — ordering, rule composition, explainability. We have it. What we lack is,
in software terms, a CRUD application over content plus a preview frame.

---

## 2. Evidence

Both candidates were built and run locally on 2026-08-12, not read about.

### 2.1 Bloomreach brXM 16.0.0 (formerly Hippo CMS) — evaluated and REJECTED

> Kept as the record of why, not as a live option. See D2.


Built from the **public** `maven2` community repository with no credentials. `cms.war`,
`site.war` and `essentials.war` all produced. CMS, Experience Manager and Essentials all reached
in a browser; zero console errors.

**Confirmed good:**

- Source is genuinely open. `LICENSE` is Apache-2.0; repository metadata agrees; commit history is
  real (feature branches, JIRA ids), so a fork *can* merge upstream tags. An earlier claim in
  discussion that there is "no merge path" was wrong.
- Delivery API is wired by **default**: the archetype writes `hst:pagemodelapi: resourceapi` into
  `hosts.yaml`. Headless consumption needs no extra work.
- Content model maps cleanly onto ours — see §4.3.

**Confirmed blocking:**

| # | Finding | Evidence |
|---|---|---|
| 1 | 🔴 **The four capabilities we want are the paid ones.** | Plugin metadata carries a literal `"license": ["enterprise"]`. Relevance (personalisation), Relevance Collectors (signals), Relevance Experiments and Trends (A/B), Projects (publish workflow) are all enterprise. 27 of 39 features are community; the 10 enterprise ones are the merchandising intelligence. |
| 2 | 🔴 **Phone-home, against our air-gap requirement.** | Live requests observed to `cdn.pendo.io` and `hippocdn.global.ssl.fastly.net`. `hippo-cms-config-16.0.0.jar` ships a CSP whitelisting pendo.io (6 domains), `cdn.segment.com`, `maps.googleapis.com`, `bloomreach-products.auth0.com` and `tools.bloomreach.com`. Overridable — but default on. Core design §10 requires air-gap capability. |
| 3 | 🔴 **The documented dev workflow is enterprise-gated.** | `mvn -Pcargo.run` fails: `org.onehippo.cms:hippo-cargo-extensions` stops at **14.0.0** in the community repo; 16.0.0 is behind a 401. Getting it running required hand-assembling Tomcat 10.1, adding the H2 driver, and setting `log4j.configurationFile` and `project.basedir` manually. |
| 4 | 🔴 **24-month embargo, now measured not quoted.** | Commits in `brxm-16.0.0` are dated **2024-06-27**; the open-source release was announced **2026-06-29**. |
| 5 | ⚠️ **Not extractable in part.** | The Experience Manager UI (`channel-manager`, 1,448 files ≈ 10% of 14,660) renders as three nested iframes around an AngularJS-era app, coupled to JCR and HST. Taking the 10% we want means taking the platform. |

**Cost to evaluate:** ~40 minutes, ~500 MB Maven artifacts, a 319 MB JDK 17 install, a 168 MB
distribution.

### 2.2 Wagtail 7.4.2

Installed in **1.6 seconds**; running with an admin user in about 30.

| Check | Result |
|---|---|
| Licence | **BSD-3-Clause** (repo metadata) |
| Language | Python / Django 6.1 — **our stack** |
| Workflow, versioning, scheduled publishing, locking | ✅ **core, free** — verified by importing `Workflow`, `WorkflowState`, `TaskState`, `Revision` and reading `Page.go_live_at` / `expire_at` / `locked_by`. This is precisely what brXM sells as **Projects**. |
| Typed content blocks | ✅ `StreamField`. A malformed block raises `StructBlockValidationError` at **author time**, not render time. |
| Headless | ✅ built-in API v2 |
| External requests from the admin | ✅ **zero**, after `WAGTAIL_ENABLE_UPDATE_CHECK = False` |
| Community | 20,440 ★, pushed same day |

**White-labelling was performed, not assumed.** Six files — four template overrides
(`base.html`, `login.html`, `home.html`, `skeleton.html`), one hook for brand CSS custom
properties, one logo — plus `WAGTAIL_ENABLE_WHATS_NEW_BANNER = False` and
`WAGTAIL_ENABLE_UPDATE_CHECK = False`. Verified: no occurrence of "Wagtail" remains in the admin
UI, zero console errors, zero failed requests.

⚠️ **One template must be vendored.** The dashboard's editor-guide link sits inside a
`{% blocktrans %}`, not a named block, so there is no override seam;
`wagtailadmin/home/account_summary.html` has to be copied (24 lines) and re-diffed on upgrade.
Everything else brands through blocks and settings, which are upgrade-safe.

**Licence note.** BSD-3 permits rebranding provided the copyright notice is retained in source
distributions. Its non-endorsement clause additionally means we must *not* market the product as
"Wagtail-powered"; using our own name is exactly what the licence contemplates.

### 2.3 Licence matrix for the integration stack

Read from `LICENSE` files or repository metadata on 2026-08-12, not from vendor pages.

| Purpose | Tool | Licence | Verdict |
|---|---|---|---|
| Relevance evaluation UI | Quepid | Apache-2.0 | ✅ adopt |
| Experimentation | GrowthBook | **MIT**, with `packages/*/enterprise` fenced under a separate licence | ✅ adopt, do not ship the enterprise directories |
| Events store | ClickHouse | Apache-2.0 | ✅ later |
| Analytics UI | Superset | Apache-2.0 | ✅ later |
| Analytics UI | Metabase | 🔴 AGPL + commercial | ❌ |
| Feature flags | Flagsmith | BSD-3 | 🟡 redundant if GrowthBook lands |
| Feature flags | Unleash | 🔴 AGPL-3.0 | ❌ |
| Relevance regression | RRE | Apache-2.0 | ❌ — last push 2025-11; `tools/eval_configs.py` already does this in Python |
| Product analytics | PostHog | ⚠️ mixed | ⚠️ needs a directory-level read before use |
| Policy engine | OPA | Apache-2.0 | ❌ wrong fit — authorisation policy, not merchandising |
| Query rewriting | Querqy | Apache-2.0 | ❌ already rejected, §6 of query-features design |

🔴 **AGPL is disqualifying for this product.** Shipping into a customer VPC is distribution, and
AGPL extends obligations to network use.

---

## 3. Decisions

**D1 — CMS is Wagtail.** BSD-3, Python/Django, no new runtime, no phone-home, white-labelling
proven, and it gives away free what brXM charges for.

**D2 — brXM is dropped entirely.** Decided 2026-08-12 after the evaluation in §2.1. Not forked,
not integrated, not kept as a supported option. §2.1 is retained as the record of *why*, so the
question is not reopened without new evidence.

**D2a — Every boundary is a Protocol. Revised 2026-08-12 (Ajay).**

An earlier version of this decision said the opposite: one CMS, no interface, introduce it when a
second implementation actually appears. That was overruled, and the requirement is now explicit —
**anything we may want to swap or add later must be pluggable from the start.** Recorded as a
reversal rather than edited away, so the trade-off stays visible.

Concretely, three seams in this layer are Protocols, following the `IndexAdapter` and `Enricher`
pattern already in the repository (`typing.Protocol`, `@runtime_checkable`):

| Seam | Protocol | Implementations now | Plausible later |
|---|---|---|---|
| Where pages are stored | `PageRepository` | `PostgresPageStore` | a CMS-backed store |
| What cartridge types exist | `CartridgeRegistry` (an instance with `register()`, not a module-level dict) | built-in cartridges | plugin or CMS-declared types |
| Where content bodies come from | `ContentSource` | — (phase 4) | Wagtail, brXM, AEM |

**`ContentSource` is declared in phase 4, not phase 1.** Not a hedge against the decision above: it
has no consumer until content is hydrated by reference, and a Protocol with no implementation and
no caller is not a seam, it is a comment that lies. The other two are load-bearing immediately.

**The registry is the important one.** It is what "integrate something else tomorrow" actually means
in practice: a new cartridge type — from a plugin, from a CMS, from a customer — is a `register()`
call, not an edit to a core dict. That is the difference between a modular tree and a tree with
modules in it.

**The cost, stated honestly:** each Protocol is one more indirection to read through, and a
Protocol with one implementation cannot be proven correct by use — the second implementation is
what discovers whether the interface was right. `tests/test_layering.py` keeps the boundaries from
rotting; nothing keeps them from being slightly wrong until something else plugs in.

brXM's *concepts* — the workspace-versus-locked configuration split, the component catalogue — are
adopted freely (§4.3). Its code is not.

**D3 — The CMS owns content; saral-search owns placement.** A rule's `payload` carries
`{"content_id": "cms:promo-running"}` and nothing else. This is already the shape in core design
§9.2. Letting the CMS own placement would bypass `RuleEngine` and make `diag.rules_fired` a lie.

**D4 — Preview runs the real pipeline.** `QueryInput` gains a `preview` context; stores read draft
state when it is present. `PipelineRunner` is unchanged, because every stage is already
`run(ctx) -> ctx`. A second "preview pipeline" would drift from the real one and preview would
stop predicting production.

**D5 — Signals use our own event schema.** A `query_id` join key, written server-side at
`/search`, referenced by client-side events. PostHog is a product-analytics tool with a mixed
licence; Apache Unomi requires Elasticsearch 9.x, which means a second search engine in an
air-gapped deployment purely for signals.

**D6 — Experimentation is GrowthBook.** Every CMS's A/B testing — brXM's, Wagtail's, all of them —
tests **pages**. We need to test **rankings**: RRF versus weighted, reranker on versus off.
GrowthBook is metric-agnostic: it assigns variants and computes statistics over metrics we supply,
so it is the one off-the-shelf component that fits. Assignment happens in `deps.py`, never inside
a stage.

**D7 — Relevance evaluation is Quepid.** We already hold 5,482 human ESCI judgements and
`tools/eval_ndcg.py`, `eval_configs.py`, `eval_recall.py`. Quepid turns those into something a
merchandiser — or an Endeca buyer being shown parity — can operate. Already named in
query-features design §3.2.1 ("proving parity at cutover with Quepid/RRE") and §7.

---

## 4. Architecture

```
        ┌──────────────── AUTHORING (new) ────────────────┐
 Wagtail│  cartridge registry (StreamField)               │
 (BSD-3)│  page model · draft state · publish workflow    │
        └───────────────────────┬─────────────────────────┘
                                │ content/  (the only module that knows a CMS exists)
        ┌───────────────────────▼─────────────────────────┐
        │  QUERY PIPELINE (exists)                        │
        │  parse → synonyms → rules → retrieve →          │
        │        [compose] → navigate → spell → present   │
        └───────────────────────┬─────────────────────────┘
                                │ layout[] + diag + query_id
        ┌───────────────────────▼─────────────────────────┐
        │  SIGNALS (new) → GrowthBook (variants + stats)  │
        └─────────────────────────────────────────────────┘
```

### 4.1 New modules

```
experience/
  model.py        cartridge schemas + Page. Pure data. Imports pydantic only.
  registry.py     CartridgeRegistry — an instance with register(). The extension point.
  repository.py   PageRepository Protocol. No I/O, no sqlalchemy.
  store.py        PostgresPageStore — one implementation of PageRepository.
  schema.py       the pages table.
content/        Content access behind a ContentSource Protocol, with a Wagtail
                implementation. The ONLY module that knows a CMS exists — mirrors
                index/ owning Solr. Introduced in phase 4, when it has a caller.
events/         impression and event capture. Owns its Postgres tables.
```

`tests/test_layering.py` must gain each of these in `FORBIDDEN`, or the boundaries are a hope
rather than a checked statement.

### 4.2 Pipeline changes

One new stage, between `RetrieveStage` and `NavigateStage`:

```
ParseStage → SynonymStage → RulesStage → RetrieveStage
           → [ComposeStage]                    ← hydrates content_id via content/
           → NavigateStage → SpellStage → PresentStage
```

`ComposeStage` resolves the `content_id` values that `RulesStage` placed into `ctx.output.zones`
into real content. It must degrade to omitting a cartridge when the CMS is unreachable —
`PipelineRunner` already records a stage exception in `diag` and continues, so a CMS outage
degrades the page rather than failing the search.

### 4.3 Cartridges are typed

Today `Effect.payload` is `dict[str, Any]`: a malformed banner fails at render time, in front of a
shopper. Cartridges get schemas validated at author time, which is the existing repository pattern
(`Effect._required_arguments` already does this for effects).

Concept mapping, read from the brXM instance run on 2026-08-12 (since deleted — this table is the
surviving record):

| brXM | Ours |
|---|---|
| `hst:catalog` → `hst:containeritempackage` | cartridge registry |
| `hst:workspace/hst:containers` | `_ZONE_ORDER` (exists) |
| `hst:workspace/hst:pages` | page model |
| workspace (runtime-editable) vs configuration (locked, in git) | **draft vs published** |

That last row is the design worth stealing: developer-owned configuration lives in version control
and cannot be edited at runtime; merchandiser-owned configuration lives in the database and can.

### 4.4 Signals

```
POST /search ──► pipeline ──► response carries query_id
        │ async                        │ browser retains it
        ▼                              ▼
 search_impressions            POST /events {query_id, doc_id, position, type}
```

| `search_impressions` | `search_events` |
|---|---|
| `query_id` PK · `session_id` · `tenant_id` | `query_id` FK · `doc_id` · **`position`** |
| `raw_query` · **`expanded_query`** | `event_type` (click/atc/purchase) |
| `variant_id` · `stage_timings` · `rules_fired` | `occurred_at` |
| `returned_doc_ids[]` · `total` · `occurred_at` | |

Three requirements, each of which has a specific failure behind it:

1. **Write asynchronously.** A synchronous insert makes Postgres a latency dependency of search.
2. **Store the expanded query, not only the raw one.** Otherwise "which synonym destroyed CTR" is
   unanswerable.
3. **`position` is mandatory.** Click-through rate without position is meaningless, because
   position 1 always wins.

`diag` already carries `stages`, `rules_fired` and `notes`, and is described in `model/context.py`
as "the explainability payload". It is most of the impression record already.

### 4.5 Personalisation

Blocked on two things, and honest about both: there is no event capture yet, and `X-Tenant-Id` is
documented in `api/app.py` as a **placeholder for real authentication**. Building user identity on
a forgeable header would repeat the cross-tenant leak fixed in `retrieve.py` one level deeper.

When unblocked, build segment-level first: it keeps the query cache (N segments, N entries) where
user-level personalisation makes every query unique and destroys it. Personalisation must emit
`Boost` objects onto `ctx.plan` so it reaches **both** fusion branches — `retrieve.py` warns that
intent applied to one branch "would survive or vanish depending on which branch won fusion".

---

## 5. Build order

```
0  match_mode default fix        ← NOT part of this layer; see §8. Do it first anyway.
1  Cartridges typed + page model  no dependencies
2  Live preview                   needs 1
3  Event capture                  independent; unblocks 5 and 6
4  Wagtail integration            needs the content_id boundary from 1
5  Experimentation (GrowthBook)   needs 3
6  Personalisation, segment tier  needs 3 and real authentication
```

Quepid can be adopted at any time and needs no code: the judgements already exist.

---

## 6. Deliberately not built

- **brXM, in any form** — not forked, not integrated, not kept as a supported target. §2.1 records
  the evidence; D2 records the decision.
- **A `ContentAdapter` interface** — see D2a. One CMS, one implementation, no interface until a
  second one exists.
- **Our own A/B statistics engine.** GrowthBook is MIT and does this correctly. Sequential testing
  is easy to get wrong in a way that silently manufactures winners.
- **A second index for content.** Solr already holds the catalogue; the CMS holds content.
  Query-features design §8 open question 3 already rejected a second index for dimension search,
  and put the burden of proof on anyone proposing one.
- **RRE.** Stale since 2025-11 and Java. `tools/eval_configs.py` and `eval_recall.py` already run
  this in CI in Python.
- **Apache Unomi.** Apache-2.0 and healthy, but requires Elasticsearch 9.x — a second search
  engine in an air-gapped deployment, for signals alone.
- **LTR.** Unchanged from core design: it needs real click traffic, which §4.4 is the prerequisite
  for.

---

## 7. Risks

| Risk | Mitigation |
|---|---|
| Wagtail is a *page* CMS; we want a *commerce* content store | Use it for content and authoring only. Placement stays in `RuleEngine`. If page-tree semantics start leaking into placement, that is the signal we chose wrong. |
| The vendored `account_summary.html` breaks on upgrade | One template, 24 lines. Re-diff on upgrade; pin the Wagtail minor version. |
| GrowthBook's enterprise directories get pulled in accidentally | Exclude them in packaging and assert their absence in the build, the same way `test_layering.py` asserts module boundaries. |
| Preview drifts from production | D4 forbids a second pipeline. Preview must go through `PipelineRunner`. |
| Four subsystems get built as one | §5 is sequential and each phase ships independently. |

---

## 8. Open questions

1. 🔴 **What should the default `match_mode` be?** Recorded fully as open question 5 in
   query-features design §8. `all` returns zero documents for **133 of 191** real shopper queries.
   Not part of this layer, but it is the largest measured defect currently open, and a one-line
   change. It should land before any of this.
2. **Wagtail in-process or as a separate service?** Same Django project is simplest and shares the
   database; a separate service isolates the admin's blast radius from the query path. Undecided;
   affects deployment topology in core design §10.
3. **Does the first customer need a CMS at all?** If they arrive already running AEM, Sitecore or
   brXM, phase 4 changes shape: we would consume their content rather than author it, and D2a's
   deferred adapter interface becomes justified. That is the trigger to introduce it — an actual
   second CMS, not the prospect of one. A sales question that changes the build order, not an
   engineering one.
4. **Real authentication** — `X-Tenant-Id` must become a verified token claim before
   personalisation is credible. Owner and timeline unassigned.

---

## 9. What this document does not claim

Nothing here has been implemented. The evaluations in §2 are real and reproducible; the
architecture in §4 is a proposal.

The brXM spike has been deleted — §2.1 is now the only record of it, which is why that section
carries its evidence rather than a link. The Wagtail spike is kept at
`~/Documents/projects/wagtail-spike` as the working reference for the white-labelling in §2.2; it
is outside this repository and is not a dependency of anything here.
