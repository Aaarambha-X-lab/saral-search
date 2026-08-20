#!/usr/bin/env python3
"""Consults 2-5 — one per blocked feature, for detailed tasks and planning.

Each carries the SHARED CONTEXT plus the DECISIONS ALREADY TAKEN in consult 1,
so they extend that plan instead of re-litigating it. Four independent consults
that each re-choose the sequencing produce four plans that cannot be merged.

Run:  uv run python tools/consult_behavioural_each.py [analytics|recs|ltr|personalization]
      (no argument = all four, in order)
"""
import pathlib
import sys

# The consult modules sit beside this file, not on the package path.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from consult_context import CONTEXT
from consult_gemini import consult

# ── what consult 1 settled, and what WE corrected in it ───────────────────────
DECIDED = r"""
================================================================================
DECISIONS ALREADY TAKEN (consult 1, plus our verification against the code)
================================================================================

Do NOT re-argue these. Build on them.

1. **Sequencing is fixed:** Revenue Analytics -> Recommendations -> LTR.
   Personalization (1:1) is under review in its own consult.
2. **Capture turns on when the first design-partner contract is signed**, not
   before. Today it would collect synthetic dev traffic while incurring the DPIA,
   consent-surface and key-management liabilities permanently.
3. **Crypto-shredding via UUID indirection.** `subject_key_ledger` maps an
   identifier to a random `subject_uuid`; `event_records` carries ONLY the uuid.
   Erasure deletes one ledger row and the history becomes permanently unlinkable.
   🔴 CORRECTION WE MADE: the ledger lookup key is **HMAC(pepper, tenant ‖ raw)**,
   NOT SHA-256. A bare hash of an email or phone number is brute-forceable from a
   database dump, and the ledger is the one table that maps to a real human. HMAC
   defeats enumeration; the uuid defeats the rotation-orphan trap. Both are needed.
4. **Retention:** raw events 90 days in monthly range partitions dropped with
   `DROP TABLE`; de-identified aggregate statistics retained 365 days for
   seasonal training.
5. **Write-time impression capture is mandatory.** The rendered doc_id array, the
   per-document feature vector (bm25, vector score, rerank score, rule modifier),
   the applied rule ids and the model version must be written AT QUERY TIME. They
   cannot be reconstructed later: the catalogue, prices and rules move, and
   re-embedding history is arithmetically out of reach at 29.4 docs/s.
6. **Impressions are NOT telemetry.** `query_log` is deliberately best-effort so
   telemetry can never fail a shopper's search. The impression record that LTR
   trains on must NOT inherit that property — a dropped impression silently
   corrupts a training pair. They are different things with different durability.
7. **Inference budget:** the cross-encoder already costs 112ms -> 266ms. Any new
   runtime model must be tabular and single-digit-millisecond, deployed as ONNX.
   Training is a nightly CPU job, never online.
8. **A phase whose success criterion cannot fail is not a phase.** Every
   deliverable needs a test that would go RED if the thing were broken. This
   project's entire history is green tests over broken systems.

CURRENT STATE OF THE EVENTS CODE (verified by reading it, 2026-08-20):
  * `events` table columns are exactly:
      id, tenant_id, site_id, subject_id, event_type, at, query, doc_id, position
  * There is **NO `query_id` anywhere in the codebase** — a click cannot be
    joined to the impression that produced it.
  * There is no session_id, no rendered set, no logged features, no price.
  * There is NO PII redaction on free-text queries anywhere in `src/`.
  * `pseudonymise()` = HMAC-SHA256(pepper, tenant ‖ raw), refuses an empty pepper.
  * Events never reach Solr, and a test enforces it.
"""

TAIL = r"""
================================================================================
CONSTRAINTS ON YOUR ANSWER
================================================================================

  * TDD against live Postgres and Solr, NO MOCKS. For every deliverable, give the
    test that proves it — and the test must be one that can FAIL.
  * No managed cloud services. Postgres 17, Solr 10, ONNX Runtime, python. No
    BigQuery/Snowflake/SageMaker/feature-store vendors. Nothing leaves the
    customer's infrastructure.
  * 4 cores, 15 GB RAM, no GPU, one uvicorn worker.
  * Ranking changes must move nDCG@10 on 5,482 human judgements or they do not ship.
  * State clearly which claims you KNOW and which you are INFERRING. The last
    consult on this codebase got three of four claims wrong and one of its fixes
    would have emptied every catalogue.
  * Give me phases and NUMBERED TASKS at the granularity of a day's work, with
    exact file paths in the existing module layout, the schema DDL, and the test
    name for each. This output goes straight into an implementation plan.

Be exhaustive. Long is fine.
"""

ROLE = (
    "You are a principal architect who has personally shipped this exact "
    "subsystem inside a commercial enterprise commerce search product, and has "
    "also seen it fail. Be opinionated, specific and prioritized. No generic "
    "fluff.\n"
)

PROMPTS = {
    "analytics": ROLE + CONTEXT + DECIDED + r"""
================================================================================
YOUR SUBJECT — CONSULT 2 of 5: REVENUE ANALYTICS AND SEARCH ATTRIBUTION
================================================================================

This is PHASE 1 — the first thing built after capture turns on, chosen because it
carries zero ranking-regression risk and proves the telemetry is trustworthy
before any model consumes it.

Answer all of these with headings:

1. **THE ATTRIBUTION MODEL.** What does "this search produced this revenue"
   actually mean? Define the attribution window, the touch model (last-touch
   within session? multi-touch?), and how you handle: a shopper who searches,
   leaves, returns via email and buys; a search that leads to a category browse
   that leads to a purchase; a purchase of an item that appeared in an impression
   but was never clicked. Give the rule for each and say which are ARGUABLE and
   must therefore be CONFIGURABLE rather than hardcoded.

2. **THE JOIN.** Concretely: how does an `order` event get linked back to a
   `search_impression`? What identifier chain, what happens when the storefront's
   order id arrives hours later from a different system, and what happens when
   the session has expired. Include the failure mode where an integrator wires
   this wrong and the numbers look plausible but are false.

3. **WHAT THE MERCHANDISER SCREEN SHOWS.** We have a Query Health screen (S7)
   that leads with FALLBACK RATE (because a nonsense query returns 207 results
   with `fell_back=yes`, so zero-result rate hides failure). What does the
   revenue view show, in priority order, and what question does each number
   answer? What must it NOT show because the number would be misleading at low
   volume?

4. **RECONCILIATION.** The merchandiser will compare our number to their ERP and
   they WILL disagree. Why do they legitimately disagree (returns, cancellations,
   tax, shipping, partial fulfilment, currency)? What do we report so the
   difference is explainable rather than a credibility loss on day one?

5. **SCHEMA AND DDL.** Exact Postgres DDL for the event tables, the aggregate
   rollup tables and the indexes, given monthly range partitioning and the
   `subject_key_ledger` design. Show the rollup query.

6. **THE INGESTION API.** Exact endpoint shape for `POST /events`, request/
   response, batching, idempotency (the storefront WILL retry), ordering (a click
   can arrive before its impression), and back-pressure. What is the durability
   policy for each event type, given decision 6 above?

7. **PII.** We have NO redaction on free-text queries today. Specify the redaction
   pipeline: what patterns, applied where in the write path, and how you test it
   without putting real PII in a fixture.

8. **PHASES AND NUMBERED TASKS**, each with its test name and the assertion that
   would fail if it were broken.
""" + TAIL,

    "recs": ROLE + CONTEXT + DECIDED + r"""
================================================================================
YOUR SUBJECT — CONSULT 3 of 5: RECOMMENDATIONS
================================================================================

PHASE 2. Today `recommend` is a declared capability whose implementation is
STRUCTURAL only — same category, shared attributes, variant siblings, bundle
components — and it must be labelled as structural in the workbench rather than
presented as behavioural.

Answer all of these with headings:

1. **THE COLD-START ENGINE, PROPERLY.** Make the structural recommender as strong
   as it can be with zero behaviour. We have: a full attribute registry with
   typed attributes, category taxonomy, variant/parent relations, bundle
   dependencies, price, brand, ratings, and a 384-dim e5-small text vector per
   product. Specify the scoring function, how you combine signals, and how you
   stop it returning an accessory when a substitute is wanted. Cover the distinct
   RECOMMENDATION SLOTS — similar/substitute, complementary/accessory, variant
   siblings, "complete the set" — because they need different logic and
   merchandisers think of them as different products.

2. **THE HANDOVER TO BEHAVIOUR.** Once co-occurrence data exists, how do the two
   blend? Specify the confidence floor, how you avoid a cliff when a pair crosses
   the threshold, and how a merchandiser SEES which source produced a given
   recommendation. Being able to explain a recommendation is a sales requirement,
   not a nicety.

3. **CO-OCCURRENCE, COMPUTED HONESTLY.** Which co-occurrence — co-view, co-cart,
   co-purchase — and why. How do you normalise for popularity so that batteries
   and gift cards do not become "related to" everything? Name the association
   measure you would use and why over the alternatives.

4. **THE COMPUTE.** Nightly batch on 4 cores over a 400,000-product catalogue.
   What is the algorithm, what does it cost, where is it stored, and how is it
   served at request time within the latency budget? Does it go in Postgres or
   Solr, given that Solr is a DISPOSABLE PROJECTION and events must never reach it?

5. **EVALUATION.** How do you know the recommender is any good BEFORE you have
   traffic? We have 5,482 human relevance judgements for SEARCH, which do not
   directly transfer. Propose an offline evaluation that can actually fail, and
   say honestly what it does and does not prove.

6. **COLD PRODUCTS.** A new SKU has no behaviour and possibly thin attributes.
   What happens? This matters because new products are exactly what a retailer
   most wants to sell.

7. **SCHEMA, DDL, API SHAPE** and where each piece lives in the existing module
   layout (`recommend/`? `nav/`? a new module?), respecting the enforced layering:
   `model/` imports nothing, `index/` is the only module that knows Solr, events
   never reach Solr.

8. **PHASES AND NUMBERED TASKS**, each with its test name and the assertion that
   would fail if it were broken.
""" + TAIL,

    "ltr": ROLE + CONTEXT + DECIDED + r"""
================================================================================
YOUR SUBJECT — CONSULT 4 of 5: LEARNING TO RANK
================================================================================

PHASE 3, and the one this project has most deliberately refused to fake. The
standing position is: "a model trained on synthetic clicks is a model of
nothing." Anything you propose must respect that.

Answer all of these with headings:

1. **THE FEATURE VECTOR.** Exactly which features, logged at query time, and why
   each earns its place. Distinguish query-document features, document features,
   query features and (if any) context features. Say which are cheap and which
   are expensive at 4 cores. Flag any feature that would leak the label or the
   current ranking and thereby train the model to reproduce itself.

2. **POSITION BIAS, CONCRETELY.** Specify the debiasing method you would actually
   implement — inverse propensity scoring with what propensity estimator? How do
   you estimate examination probability WITHOUT running result randomisation on a
   live storefront, which a retailer will not permit? If some intervention is
   unavoidable, specify the least invasive one and how you would justify it to a
   merchandiser.

3. **THE TRAINING PIPELINE.** Data extraction, label construction (clicks? cart
   adds? purchases? a graded combination?), train/test split for RANKING data
   (a random row split is wrong — say why), the model, hyperparameters, and the
   nightly job. Include how you detect that today's model is WORSE than
   yesterday's and refuse to ship it.

4. **SERVING.** Where in the 11-stage pipeline does the LTR score enter, and how
   does it interact with (a) the cross-encoder, (b) merchandiser rules, and
   (c) PINNED documents, which today are not reranked and not even scored because
   a model reordering a pin would silently overrule a merchandiser? Specify the
   precedence and defend it. Include the ONNX export path and the measured
   latency you expect.

5. **THE EVALUATION TRAP.** This project retracted a headline result — "vector
   beats lexical by +0.206" — because it was measured against a judged set we
   wrote ourselves, full of vocabulary mismatches: an exam written around the
   candidate. On human judgements vector LOSES. Given that history, design the
   LTR evaluation so it cannot flatter itself. What is the held-out set, what is
   the baseline, what is the guard against overfitting to head queries, and what
   result would make you say "this does not work, do not ship it"?

6. **THE ONLINE TEST.** Eventually it must be tested on real traffic. Specify the
   interleaving or A/B design, the metric, the sample size needed to detect a
   realistic effect, and the kill switch. Note that the capability framework
   already gives per-tenant on/off with a 404/503 contract — use it.

7. **WHAT LTR WILL NOT FIX.** Be blunt. Which relevance failures will still be
   there afterwards, so nobody sells LTR as the answer to them?

8. **PHASES AND NUMBERED TASKS**, each with its test name and the assertion that
   would fail if it were broken.
""" + TAIL,

    "personalization": ROLE + CONTEXT + DECIDED + r"""
================================================================================
YOUR SUBJECT — CONSULT 5 of 5: PERSONALIZATION — CHALLENGE THE VERDICT
================================================================================

Consult 1 said: **abandon 1:1 in-session search personalization indefinitely.**
Its reasons: over 95% of ranking variance is explained by query string, intent
and catalogue popularity; user history is noisy; the gift-purchase case actively
harms; it adds stateful latency; and it carries the heaviest consent burden.

We have NOT accepted that yet. Your job is to STRESS-TEST it, not to agree with
it. Argue the strongest case FOR personalization first, then decide.

Answer all of these with headings:

1. **THE STRONGEST CASE FOR.** Where does personalization measurably win in
   commerce search? Name the categories, the query types and the shopper states
   where it beats a non-personalized ranking, with the mechanism. If the honest
   answer is "narrower than vendors claim", say exactly how narrow.

2. **THE EVIDENCE.** What does the published literature and industry experience
   actually show about personalization gains in SEARCH (as opposed to browse,
   home page, or email)? Separate what is measured from what is marketed. Be
   explicit about which of your claims are KNOWN and which are INFERRED.

3. **THE GIFT PROBLEM AND THE FILTER BUBBLE.** Are these solvable or fundamental?
   If solvable, how, concretely?

4. **THE SEGMENT ALTERNATIVE.** We already have a `profile` field: a shopper
   SEGMENT supplied by the storefront, driving merchandiser boost rules. How much
   of the available gain does segment-level capture, at what fraction of the
   privacy cost? Where does segment-level stop being enough?

5. **SESSION-LEVEL, NOT IDENTITY-LEVEL.** There is a middle ground: use only the
   current session (this shopper just filtered to size 11 and viewed three running
   shoes) with NO persistent profile and NO identity. Assess it specifically —
   including whether it escapes the consent burden, since a within-session signal
   may not require a persistent identifier at all. Is this the actual answer?

6. **IF WE BUILD IT — THE DESIGN.** Assume we proceed. Signals, decay, where it
   enters the pipeline, latency, cold start, and the merchandiser's control and
   visibility. Include how a merchandiser OVERRIDES it, because they will demand
   to.

7. **THE PRIVACY CALCULUS.** Personalization is what makes this genuinely
   privacy-heavy. What exactly changes in the DPIA, the consent surface and the
   retention argument between "aggregate analytics" and "1:1 profiling"? Is there
   a design where personalization degrades gracefully to segment behaviour when
   consent is withheld, rather than being all-or-nothing?

8. **YOUR VERDICT.** Build, defer, or abandon — and if defer, what specific
   evidence would change your mind. If you now DISAGREE with consult 1, say so
   plainly and say where its reasoning was wrong.

9. **PHASES AND NUMBERED TASKS** if the verdict is build or defer-with-preparation.
""" + TAIL,
}

if __name__ == "__main__":
    which = sys.argv[1:] or list(PROMPTS)
    rc = 0
    for name in which:
        if name not in PROMPTS:
            raise SystemExit(f"unknown consult {name!r}; pick from {list(PROMPTS)}")
        print(f"\n=== consult: {name} ===", file=sys.stderr)
        rc |= consult(topic=f"behavioural-{name}-gemini", prompt=PROMPTS[name])
    raise SystemExit(rc)
