#!/usr/bin/env python3
"""Gemini consult — the CAPABILITY FRAMEWORK design for Anvi (product + security review).

Convention (see memory gemini-consult-convention): max output tokens (65536), full
500% context prompt, log finishReason, runaway guard, model fallback chain.

Model order: 3.7-flash first (Ajay says it is latest, 2026-08-18), then the chain
that is known to work on our key. 3.6-flash is DELIBERATELY absent -- it returns
API_KEY_INVALID on this key.
"""
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

KEYS_JSON = os.path.expanduser("~/Documents/projects/shrutam-website/safety/keys.json")
MODELS = ["gemini-3.7-flash", "gemini-3.5-flash", "gemini-flash-latest", "gemini-2.5-flash"]
MAX_OUTPUT_TOKENS = 65536
RUNAWAY_CHARS = 250_000
OUT = (
    pathlib.Path(__file__).resolve().parents[1]
    / "docs" / "CONSULTS" / "2026-08-18_capability-framework-gemini.md"
)


def load_keys():
    """Keys come ONLY from keys.json or the environment. Never hardcode secrets."""
    keys = []
    env = os.environ.get("GOOGLE_AI_API_KEY")
    if env:
        keys.append(env)
    try:
        with open(KEYS_JSON) as f:
            d = json.load(f)
        for k in ("GOOGLE_AI_API_KEY", "GOOGLE_AI_API_KEY_2", "GEMINI_API_KEY"):
            v = d.get(k)
            if isinstance(v, str) and v:
                keys.append(v)
        pool = d.get("GOOGLE_AI_API_KEYS")
        if isinstance(pool, str):
            pool = [p.strip() for p in pool.split(",")]
        if isinstance(pool, list):
            keys.extend([p for p in pool if isinstance(p, str) and p])
    except Exception as e:
        print(f"[warn] keys.json unreadable: {e}", file=sys.stderr)
    seen, out = set(), []
    for k in keys:
        if k not in seen:
            seen.add(k)
            out.append(k)
    if not out:
        raise SystemExit("no API key found in env or keys.json")
    print(f"[info] loaded {len(out)} key(s)", file=sys.stderr)
    return out


PROMPT = r"""
You are a principal product architect who has shipped commercial enterprise
search platforms (Coveo, Algolia, Bloomreach, Lucidworks class) AND a security
architect who has taken such platforms through enterprise procurement, SOC 2 and
customer pen-tests. You are reviewing a real design before it is built.

Be opinionated, specific and prioritized. No "it depends" without immediately
giving your default choice. No generic fluff. If something we plan is wrong, say
it is wrong and say what to do instead.

================================================================================
1. THE PRODUCT
================================================================================
Name: **Anvi**. A commerce search platform on Apache Solr 10, Python package
`csearch`. It runs ENTIRELY INSIDE THE CUSTOMER'S OWN INFRASTRUCTURE (self-hosted,
single-tenant deployments, but the code is multi-tenant capable).

Positioning: an **Oracle Endeca migration instrument** with a differentiator.
Oracle Endeca is end-of-life; thousands of large retailers still run revenue
through it. Those migrations stall for two reasons that are not about the engine:
  (a) nobody can PROVE the replacement is as good -- decisions get made on
      demos, not measurements, so the decision keeps getting deferred;
  (b) years of merchandising configuration would have to be rebuilt in a new
      vendor's model, and the merchandisers who own it see risk with no upside.

So Anvi deliberately preserves the Endeca conceptual model (pages, triggers,
cartridges, boosts, pins, match modes, guided navigation) so merchandisers do not
retrain, explains every ranking decision so disagreements are settled by
evidence, and ships the evaluation harness so a customer can measure on THEIR
catalogue with THEIR judgements before switching.

Differentiator: cross-lingual semantic retrieval (a Spanish query finds an
English product). Verified working.

**TEAM REALITY -- the single most important constraint.** This is effectively a
solo technical founder working with AI coding agents. Anything needing a
dedicated ML team, an SRE team, or 6 months of infra is out of scope. Optimize
for "smallest thing that is genuinely good and auditable", not "correct at
Google scale".

Infrastructure reality: two/three Hostinger KVM VPS boxes. Production for this
product is VPS3 (4 cores, NO GPU). No Kubernetes. No Docker on the dev machine.

================================================================================
2. CURRENT ARCHITECTURE (concrete, this is what exists TODAY)
================================================================================
Python package `csearch`, 19 modules, ~12,000 LOC, 798 tests, TDD against LIVE
Postgres and Solr with NO MOCKS.

  model/       502 LOC  pure data, engine-agnostic plans/contexts, imports nothing
  fragments/   334 LOC  owns Postgres. SOURCE OF TRUTH; Solr is a disposable projection
  enrich/      715 LOC  enrichment DAG. e5-small under ONNX Runtime, hash-gated.
                        Also holds the cross-encoder reranker (ms-marco-MiniLM-L6)
  index/       989 LOC  owns Solr. THE ONLY module that knows Solr syntax exists
  feed/        637 LOC  ingestion. Claims in, canonical documents out. Monotonic
                        guard, orphan replay, blue/green reindex with
                        verify-before-swap. THREE LANES: fast_lane.py (12-step
                        full lane), relations.py, bundles.py + watermark.py
  query/      1318 LOC  the pipeline, 10 stages
  rules/       508 LOC  merchandiser rules + synonyms, engine-agnostic
  nav/          89 LOC  guided navigation, pure computation over facet counts
  registry/    683 LOC  attribute registry: facetable/searchable/is_variant_axis
  experience/ 1021 LOC  pages/widgets as pydantic models (the CMS data model)
  workbench/  1883 LOC  merchandiser workbench. Django + Wagtail MOUNTED INSIDE
                        the FastAPI app at /workbench. 9 screens
  auth/        510 LOC  API keys -> Principal
  audit/       286 LOC  append-only trail, written INSIDE the changing txn
  events/      398 LOC  behavioural capture. CURRENTLY OFF
  recommend/   112 LOC  structural recommendations only (no behaviour to learn from)
  capability/  401 LOC  GET /capabilities, GET /mcp/tools, GET /readiness
  observe/     390 LOC  query log + rate limiting
  migrate/     166 LOC  Endeca configuration importer (~80% coverage on fixtures)
  api/        1515 LOC  the composition root. FastAPI. The ONE module allowed to
                        know about Postgres, Solr, rules and the pipeline at once

**The query pipeline, in order (order IS the design):**
  parse -> synonyms -> page -> rules -> retrieve -> rerank -> navigate
        -> attributes -> spell -> constraints -> present

Two of those orderings were bought with real defects:
  * synonyms BEFORE rules -- reversed, a rule matches the raw query while
    retrieval uses the expanded one, so a merchandiser's rule silently stops
    applying to the searches it was written for.
  * page BEFORE rules -- the page is the baseline layout and rules layer on top.
    Reversed, a merchandiser's override renders BELOW the thing it overrides.
  * attributes BEFORE spell -- "blackish" is a variant of a catalogue colour, not
    a typo; the speller would suggest "blackest" (2 edits) over "black" (3).

**Boundaries are ENFORCED BY TESTS, not by convention:**
  * tests/test_layering.py    -- FORBIDDEN import map; a new module fails the
                                 build until its boundary is declared. EXEMPT
                                 holds (module, import) pairs, deliberately tiny:
                                 rules/store.py and rules/schema.py may import
                                 sqlalchemy and nothing else in rules/ may.
  * tests/test_single_write_path.py -- scans src/ and fails if anything except
                                 PageService.save calls pages.put
  * tests/audit/test_append_only.py -- scans src/ and fails on any
                                 audit_log.update/delete
  * tests/api/test_isolation_boundary.py -- driven by the app's own route table;
                                 EVERY route must be classified NO_TENANT_DATA or
                                 ISOLATION_TESTED (naming its proof), so a new
                                 endpoint fails the build until someone decides
  * tests/test_tenant_scoping.py -- one layer down, over every store method
                                 taking a tenant_id

That two-layer tenancy check was demonstrated, not assumed: removing the tenant
filter from PostgresPageStore.list_all left all 17 route tests GREEN, because
list_all is reachable only from the workbench, whose tenancy tests use an
in-memory repo and cannot see a broken SQL filter.

**Endpoints:** GET /health, POST /search, GET /suggest, PUT|GET|DELETE /rules/{id},
PUT|GET /synonyms/{id}, POST /feed/{domain}, POST /price/{domain}, POST /relations,
GET /feed/status/{batch_id}, GET /feed/orphans, POST /admin/reindex,
GET /capabilities, GET /mcp/tools, GET /readiness.

================================================================================
3. SECURITY POSTURE TODAY (be harsh about this)
================================================================================
WHAT EXISTS:
  * API auth is a bearer key: `Bearer sk_live_<key_id>_<secret>`. The TENANT
    COMES FROM THE KEY and there is no input that can change it. An `X-Tenant-Id`
    header is DELETED before routing -- a request carrying it gets 401.
  * Scopes are `search` and `admin`, and admin does NOT imply search. A key may
    name `sites`; a request for a site it does not list is 403, NEVER an empty
    result (an empty result would leak that the site exists but is empty).
  * 401 never says which part was wrong -- missing / unknown / wrong secret /
    expired / revoked are indistinguishable, because differing responses let an
    attacker enumerate valid key ids.
  * Audit trail is append-only and written in the SAME TRANSACTION as the change.
    Audited: pages, rules, synonyms, and API key issue/revoke. Issuing a key
    GRANTS ACCESS so it matters more than any page edit. The trail never records
    key_hash. NOTE: this is an APPLICATION guarantee, not a database one.
  * The workbench (humans, session cookie) and the API (machines, bearer key)
    authenticate DIFFERENTLY on purpose. A Django login is not an API credential.
    A workbench login needs a WorkbenchProfile binding it to ONE tenant or it is
    403; the tenant comes from the session and `?tenant=` in the URL is ignored.
  * Behavioural capture: consent is an INPUT with NO DEFAULT (unknown = denied).
    subject_id = HMAC(pepper, tenant||raw) so the raw identifier is never stored.
    DSAR export/erase take the identifier in the BODY (a URL path would log it).
    Events NEVER reach Solr -- a rebuild would undo an erasure -- and a test
    enforces that.
  * query_log is BEST EFFORT, audit_log is ATOMIC -- deliberate. Telemetry must
    never fail a shopper's search; evidence must never be lost. query_log has no
    user/session/IP column and a test enforces that.

KNOWN GAPS (all of these are real, none are fixed):
  * NO SSO / OIDC. Designed, not built. Offboarding requires disabling the
    account here too.
  * NO approval workflow. The audit trail records; it does not GATE.
  * Rate limiting is IN-PROCESS -- N uvicorn workers permit N x the rate. VPS3
    runs 1 worker and NOTHING WARNS YOU IF THAT CHANGES. Unauthenticated floods
    are not limited at all (auth runs first); that belongs at the proxy.
  * Solr auth is SUPPORTED but OFF BY DEFAULT.
  * NO encryption at rest. NO DPIA. NO WCAG audit. NO pen-test yet.
  * Solr and the JVM are NOT covered by our CVE scanning -- they are the largest
    attack surface in the deployment.
  * On GitHub: secret scanning, push protection and Dependabot security updates
    are ALL DISABLED.
  * Behavioural capture is OFF (pepper deliberately unset) and it BLOCKS four
    features: learning-to-rank, personalization beyond segments, behavioural
    recommendations, and revenue attribution.
  * effective_from / effective_to are POPULATED ON PRODUCTS AND ENFORCED BY
    NOTHING -- an expired product is still returned.

================================================================================
4. WHAT IS MEASURED (real numbers, including retractions)
================================================================================
Corpus: 4,998 real Amazon products, 5,482 HUMAN relevance judgements (ESCI,
Apache-2.0). A 400k-product corpus (ESCI-S join: price, ratings, attributes,
taxonomy) has been built and loaded LOCALLY but is NOT yet on production.

nDCG@10:   lexical 0.527 | vector 0.492 | fusion RRF 0.537 | fusion weighted 0.535
Recall@50 (grade>=2): lexical `all` 0.133 | `all_partial` 0.494 | `any` 0.613 |
                      vector 0.575 | fusion RRF 0.645

  * RETRACTED: an earlier "vector beats lexical by +0.206" was measured against a
    judged set WE wrote, full of deliberate vocabulary mismatches -- an exam
    written around the candidate. On human judgements vector LOSES by 0.035.
  * Cross-encoder reranking: nDCG@10 0.533 -> 0.569 (+0.035), 3x the gain fusion
    earned. Cost on VPS3 (4 cores, no GPU): 112ms -> 266ms. Opt-in per request.
  * A nonsense query returns 207 results with fell_back=yes. The strict pass
    finds nothing and the pipeline loosens, so ZERO-RESULT QUERIES ARE RARE
    BECAUSE THE FALLBACK HIDES THEM.
  * Production traffic to date: 34 queries all time, ZERO events. There is no
    behavioural data and no design partner yet.
  * The corpus IS the judged set (4,998 products = 4,998 judged docs), so
    production recall will be lower. This ranks configurations; it is not a
    production recall claim.

================================================================================
5. THE COMPETITOR WE ARE BEING MEASURED AGAINST (Coveo)
================================================================================
Researched from Coveo's own documentation:
  * Ingestion: connectors + Crawling Module + Push/Stream API; an indexing
    pipeline with stages crawling -> push -> PRE-conversion extension ->
    processing/conversion + language detection + OCR -> mapping -> POST-conversion
    extension -> index. Extensions ("IPEs") are Python 3 scripts injected by a
    Document Processing Manager, gated by per-item conditions. Permissions and
    security identities are replicated into the index (early binding).
  * Query pipelines: MANY per organization, CONDITION-ROUTED, each a set of
    statements (stop words, thesaurus, filters, ranking expressions, featured
    results, triggers, query param overrides) plus ML model associations,
    authored in an admin console and in a "QPL" language. A/B testing built in.
  * Ranking: index base score + QRE (static modifier on a syntax match) + QRF
    (dynamic math over field data) + ML boosts + merchandising Boost/Bury.
  * ML: ART (automatic relevance tuning from click data), QS/PQS, DNE (facet
    ordering), CR, PR, Smart Snippets, RGA (generative answers), SE, CPR, and
    commerce models IAPR (intent-aware product ranking using product+session
    VECTORS), LPO, CSE, Conversational Product Discovery.
  * The whole thing is a FEEDBACK LOOP: search/click/custom events train the
    models. Their docs are blunt that no data means no output.

Our honest read: we match or beat Coveo on ingestion robustness, query pipeline
transparency, merchandiser tooling (we have a resolution inspector explaining WHY
a page won -- we have found no equivalent), cross-lingual, and a customer-runnable
evaluation harness. We are FAR BEHIND on: behavioural ML (ART/IAPR equivalents),
the analytics feedback loop, recommendations, personalization, per-tenant
condition-routed pipelines, and platform connectors (we have none; only an Endeca
CONFIG importer).

================================================================================
6. THE DESIGN WE ARE ABOUT TO BUILD -- REVIEW THIS
================================================================================
PROBLEM STATEMENT. Everything above exists but is composed as CODE, not as
product. Specifically:
  * query/runner.py defines `Stage(Protocol)` and its docstring claims "that is
    what makes the pipeline configuration rather than code" -- but the actual
    stage list is a HARDCODED PYTHON LIST in api/deps.py, with the ordering
    rationale written as a docstring comment.
  * enrich/ has an `Enricher(Protocol)` but the DAG is hardcoded.
  * index/ has an `IndexAdapter(Protocol)` (settings-driven, this one is fine).
  * feed/ has NO protocol at all -- the "three lanes" are three separate concrete
    modules that are related only by name.
  * So: seams exist at the UNIT level, and nothing exists at the COMPOSITION
    level. Nobody outside the team can SEE what the product does without reading
    deps.py. Adding or reordering a stage means editing the composition root and
    redeploying, so a customer would have to fork. Per-tenant pipelines are
    impossible.
  * tests/test_layering.py enforces imports but has NO CONCEPT of "this module
    may be absent", so core currently depends on rules/ and experience/.

DECIDED (do not re-litigate, but DO tell us if we are wrong):
  * Mechanism is IN-PROCESS, CONFIG-GATED. All code ships in one package; a
    capability is on/off per deployment AND per tenant. NOT separate services
    (the team is one person and their existing systems already fail silently on
    deploy). NOT separate pip packages yet, but the boundaries must be drawn so
    that becomes a packaging change later.
  * First spec covers the FRAMEWORK + THE QUERY PIPELINE only. Ingestion lanes
    get a second spec, deliberately AFTER the 400k corpus is live on production,
    because feed/ is the module that will run that load and refactoring it at the
    same time is how you break your own demo.

PROPOSED SECTION 1 -- CAPABILITY MODEL

A capability is a declaration, not code:

    @dataclass(frozen=True)
    class Capability:
        name: str                        # "cms", "rules", "rerank", ...
        slots: dict[str, Stage]          # which pipeline SLOT it fills
        endpoints: tuple[str, ...]       # routes it owns -> 501 when off
        requires: tuple[str, ...]        # other capabilities
        needs_runtime: tuple[str, ...]   # model file, pepper, etc.

Core is NOT a capability. Core is always present. The capability set is only the
optional tier:

    cms          experience/ + workbench/   slot: page          /workbench/*
    rules        rules/                     slot: rules         /rules/* /synonyms/*
    semantic     enrich/embedder            retrieve branch     (needs model)
    rerank       enrich/reranker            slot: rerank        (needs model)
    signals      events/                    --                  /events /dsar/*  (needs pepper)
    recommend    recommend/                 slot: recommend     /recommend       (requires signals)
    personalize  (new)                      slot: personalize   --               (requires signals)
    migrate      migrate/                   --                  /migrate/endeca

ORDERING DECISION: core owns the pipeline SKELETON with named slots; capabilities
FILL slots. Order is a property of CORE, not of the capability. A capability
cannot say "run me before rules". An empty slot is skipped.

    parse -> [synonyms] -> [page] -> [rules] -> retrieve -> [rerank] -> navigate
          -> attributes -> spell -> constraints -> [personalize] -> present

Rationale: the ordering knowledge was bought with real defects and must not be
scattered across capability declarations where someone will eventually plug one
into the wrong place.

PROPOSED SECTION 2 -- CONFIG AND RESOLUTION

Three gates:  effective = deployment  INTERSECT  tenant  INTERSECT  runtime_satisfied

    deployment  env CSEARCH_CAPABILITIES (absent = all)  "what may this install run"  restart
    tenant      Postgres tenant_capability (NEW TABLE)   "what did this tenant get"   live
    runtime     probe: model file present? pepper set?   "can it actually run"        automatic

The runtime gate is the point. TODAY, a missing reranker model means the stage
silently does nothing -- a customer can send rerank:true forever, get HTTP 200,
and never be reranked. Same for signals: pepper unset = capture off, silently.
That is exactly the class of bug this repo's "traps" document is full of. The
framework turns silence into a stated fact:

    GET /capabilities
    {
      "effective": ["cms", "rules", "semantic"],
      "unavailable": [
        {"name": "rerank",      "reason": "runtime",  "detail": "model not found at ..."},
        {"name": "recommend",   "reason": "requires", "detail": "signals is off"},
        {"name": "personalize", "reason": "tenant",   "detail": "not enabled for tenant acme"}
      ]
    }

Two things this forces into existence that do not exist today:
  (a) There is NO TENANT TABLE. Tenant identity comes only from an api_keys
      column. tenant_capability makes "tenant" first-class for the first time.
  (b) capability/contract.py currently hand-writes QUERY_MODES and UNSUPPORTED,
      while its own docstring claims "nothing here is hand-written, which is the
      entire claim". After the framework, both derive from the resolved set, and
      that claim becomes true.

STILL TO DESIGN (sections 3-6, not yet written -- your input shapes them):
  3. Composition: how the pipeline is built from the resolved set.
  4. Degradation contract: 501 vs 404, /capabilities, a new /architecture view.
  5. Enforcement: extending test_layering.py so CORE MUST NOT IMPORT OPTIONAL --
     build fails otherwise.
  6. Test strategy and evidence capture. The founder's explicit requirement:
     "TDD with FUNCTIONAL testing, not endpoint-200 tests, and CAPTURE what has
     been tested and the results."

================================================================================
7. YOUR QUESTIONS -- answer ALL of them, numbered, in order
================================================================================
PRODUCT ARCHITECTURE
 1. Is the capability list right? What capability is MISSING that a commercial
    search platform must have as a separable unit? Name them concretely.
 2. Is "core owns the skeleton, capabilities fill named slots" correct, or is it
    too rigid? Coveo lets an admin author pipelines with arbitrary statement
    order. Where exactly does our rigidity cost us a real customer requirement,
    and what is the minimum relaxation that buys it back?
 3. Is per-TENANT the right granularity? Coveo routes per QUERY PIPELINE by
    CONDITION (search interface, context, A/B bucket) -- strictly finer than
    per-tenant. Should we go straight to per-pipeline? What breaks if we do
    per-tenant now and per-pipeline later -- is that a migration we can survive?
 4. Three gates (deployment/tenant/runtime): right model? What is the fourth gate
    we have not thought of? How should gate CONFLICTS be reported and logged?
 5. What must be VERSIONED and ROLLBACK-ABLE? A capability config change can
    change every shopper's results instantly. Coveo has A/B testing built into
    pipelines. What is the minimum safe change-management design here, for a
    ONE-PERSON team?
 6. What PRODUCT surfaces are missing entirely from this design? Consider:
    metering/billing, per-capability usage limits, onboarding/first-run,
    trial/expiry, license enforcement, multi-environment (dev/staging/prod
    config promotion), config export/import, upgrade migration of config.
 7. We claim `GET /architecture` will let an auditor SEE the product without
    reading code. Is that a real product surface or a vanity feature? If real,
    what must it contain to be useful in an enterprise procurement or an audit?

SECURITY -- be adversarial, assume a hostile reviewer
 8. What does capability-gating OPEN UP as attack surface that did not exist
    before? Be specific and concrete.
 9. Is 501 the right response for a disabled capability? Does 501 vs 404 vs 403
    leak which capabilities a deployment or a tenant has? Does that matter? What
    should GET /capabilities reveal to an UNAUTHENTICATED caller vs an
    authenticated one vs an admin?
10. tenant_capability is a new privilege surface. Who may write it? What is the
    escalation path if it is writable through the API or the workbench, and how
    should it be audited? Should it be writable at runtime AT ALL?
11. The `requires` graph (recommend requires signals) is a policy chain. How do
    we prevent a config that enables `recommend` from IMPLICITLY enabling
    behavioural capture -- which is a PRIVACY decision requiring a DPIA and
    consent surface, not a config toggle? This is the failure mode we most fear.
12. Rank our KNOWN SECURITY GAPS (section 3) by what will actually block an
    enterprise deal, versus what merely looks bad in a questionnaire. We cannot
    do them all. Give a prioritized order with reasoning.
13. What security work does the capability framework make CHEAPER to do later,
    and should therefore be sequenced immediately after it?

TESTING AND EVIDENCE
14. The founder wants "functional testing, not endpoint-200 tests, and capture
    what was tested and the results." Design that concretely for this framework.
    What is the artifact? Who reads it? How is it generated so it cannot drift?
15. Give us the specific FUNCTIONAL test cases that would catch a capability
    framework being subtly broken -- the ones that a naive test suite passes.
    This repo's history is full of green tests over broken systems (a 2-element
    vector fixture that hid a 414 on every semantic query; mm tests whose terms
    did not overlap; a tenant filter removal that left 17 route tests green).
    Assume we will make that class of mistake again. Where, exactly?

SEQUENCING
16. Critique the sequence: framework+query FIRST, then deploy 400k to production,
    then ingestion lanes. Is that right? What would you do differently and why?
17. Given ZERO production traffic, ZERO behavioural events and NO design partner,
    is building this framework the right use of the next block of effort AT ALL --
    or is there something with a higher expected value we are avoiding? Answer
    honestly even if the answer is "you are building the wrong thing".

Be opinionated, specific, numeric and prioritized. Where you disagree with a
decision marked DECIDED, say so plainly and give the cost of changing it now
versus later.
"""


def ask(model: str, key: str) -> tuple[str, str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    body = json.dumps({
        "contents": [{"parts": [{"text": PROMPT}]}],
        "generationConfig": {"maxOutputTokens": MAX_OUTPUT_TOKENS, "temperature": 0.6},
    }).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.loads(r.read())
    cand = (d.get("candidates") or [{}])[0]
    finish = cand.get("finishReason", "?")
    txt = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
    return txt, finish


def main() -> int:
    keys = load_keys()
    print(f"[info] prompt is {len(PROMPT):,} chars", file=sys.stderr)
    for model in MODELS:
        for i, key in enumerate(keys):
            try:
                txt, finish = ask(model, key)
            except urllib.error.HTTPError as e:
                detail = e.read().decode()[:200]
                print(f"[warn] {model} key#{i}: HTTP {e.code} {detail}", file=sys.stderr)
                continue
            except Exception as e:
                print(f"[warn] {model} key#{i}: {e}", file=sys.stderr)
                continue
            # Runaway guard -- 2.5-flash has produced 1.68MB of repetition.
            if not txt or len(txt) > RUNAWAY_CHARS:
                print(
                    f"[warn] {model}: len={len(txt)} finish={finish} -> next model",
                    file=sys.stderr,
                )
                break
            print(
                f"[ok] {model} key#{i}: {len(txt):,} chars, finishReason={finish}",
                file=sys.stderr,
            )
            if finish == "MAX_TOKENS":
                print("[warn] TRUNCATED -- answer was cut off", file=sys.stderr)
            OUT.parent.mkdir(parents=True, exist_ok=True)
            OUT.write_text(
                f"# Capability framework — Gemini consult\n\n"
                f"**Model:** `{model}` · **finishReason:** `{finish}` · "
                f"**{len(txt):,} chars** · 2026-08-18\n\n---\n\n{txt}\n"
            )
            print(f"[ok] wrote {OUT}", file=sys.stderr)
            return 0
    print("[fail] every model/key combination failed", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
