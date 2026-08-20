#!/usr/bin/env python3
"""Consult 1 of 5 — the WHOLE picture.

Ajay's sequence: one consult on all four blocked features together, so the
SEQUENCING and the shared substrate get decided first, then one consult per
feature for detailed tasks. Doing the per-feature ones first would produce four
plans that each assume they go first.
"""
import pathlib
import sys

# The consult modules sit beside this file, not on the package path.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from consult_context import CONTEXT
from consult_gemini import consult

PROMPT = r"""
You are a principal architect who has personally shipped the behavioural /
learning tier of a commercial enterprise commerce search product -- the ranking
models, the event pipeline, the privacy design and the merchandiser-facing
explanation of all three. You have also seen these projects fail, and you know
the specific ways they fail.

You are advising a real product that is about to make an expensive, hard-to-
reverse decision. Be opinionated, specific and prioritized. No generic fluff, no
"it depends" without saying what it depends ON and which way you would call it.

""" + CONTEXT + r"""

================================================================================
THE DECISION IN FRONT OF US
================================================================================

Four features are blocked on behavioural capture (PART F). We must decide whether
to turn capture on, for whom, and in what order to build what follows.

Turning it on is HARD TO REVERSE in a specific way: once shoppers' events are
being collected, the DPIA, the consent surface, the retention policy and the
pepper-rotation policy are all live commitments, and getting the pepper policy
wrong breaks GDPR/DPDP erasure IRREVERSIBLY for every row written before the fix.

We are pre-first-customer. No shopper has ever used this system.

================================================================================
YOUR TASK — ANSWER ALL OF THESE, IN THIS ORDER, WITH HEADINGS
================================================================================

**SECTION 1 — SEQUENCING.**
Given no traffic today and a design partner at best a few months away, what is
the correct ORDER to attack the four blocked features, and why? Include what
should be built BEFORE any event is captured, what needs a trickle of traffic,
and what genuinely needs months of volume. If you think one of the four should
be abandoned or deferred indefinitely, say so and say why.

**SECTION 2 — THE COLD-START PROBLEM, HONESTLY.**
For each of the four features, what is the strongest version that can be built
with ZERO behavioural data? We already have: a 4,998-product catalogue with rich
attributes and taxonomy, merchandiser rules, synonyms, a cross-encoder reranker,
5,482 human relevance judgements, and structural catalogue relations. Be concrete
about what each cold-start version can and cannot claim. We would rather ship a
weaker thing labelled honestly than a "behavioural" thing that is actually a
category lookup.

**SECTION 3 — VOLUME THRESHOLDS, WITH NUMBERS.**
How much traffic does each feature actually need before it beats its cold-start
baseline? Give real numbers -- queries/day, clicks/query, distinct queries,
conversions/day, and calendar time at a plausible mid-size retailer. State the
threshold below which each feature is WORSE than the non-behavioural baseline,
because that is the number that stops us shipping something harmful. Explain
position bias and how it makes naive click-count ranking actively worse than no
model at all.

**SECTION 4 — THE EVENT SCHEMA.**
Specify the event model you would build. What event types, what fields, what
identifiers, what is required vs optional, what is the session model? Be precise
about what MUST be captured at write time because it cannot be reconstructed
later (this is the expensive mistake -- an event you forgot to log is a year of
data you do not have). Include how a search result impression set is recorded,
since without impressions there is no way to compute a click-through rate or
correct for position.

**SECTION 5 — THE PRIVACY DESIGN, REVIEWED.**
Critique what we built (PART D). Specifically:
  (a) Is HMAC-with-a-pepper the right pseudonymisation primitive here, or is
      there something better for a system that must support erasure?
  (b) What is the correct pepper ROTATION policy given that rotation orphans
      existing rows and breaks their erasure? Is there a design that permits
      rotation without that consequence -- e.g. a per-subject key table, a
      versioned pepper, or a lookup that is itself erasable?
  (c) What retention period would you set, and how does that trade against the
      training window LTR needs?
  (d) What does the consent surface need to say and record, concretely?
  (e) What did we get WRONG or leave out?

**SECTION 6 — THE ARCHITECTURE.**
Where do events go, given the constraints: Postgres is the source of truth, Solr
is a disposable projection, events must NEVER reach Solr, the box is 4 cores with
no GPU, and there is no central Anvi-operated service. Cover ingestion path,
storage and partitioning, aggregation, the training loop, and how a trained model
is deployed into an 11-stage query pipeline that must stay fast. Where does the
inference actually run, and what is the latency budget given reranking already
costs 112ms -> 266ms?

**SECTION 7 — COMPETING WITH COVEO WITHOUT THEIR ARCHITECTURE.**
Coveo pools usage data centrally across customers; we cannot and will not. Which
of their ML capabilities are genuinely harder for us, which are actually EASIER,
and where is single-tenant an advantage we should be selling rather than
apologising for? Be specific about the cold-start advantage a pooled vendor has
and what our honest answer to it is in a sales conversation.

**SECTION 8 — WHAT NOT TO BUILD.**
What will we be tempted to build that we should not? Name the things that look
valuable, demo well, and do not survive contact with real traffic or a real
security review.

**SECTION 9 — THE DECISION, CALLED.**
Make the call. Do we turn capture on now, at design-partner signing, or later?
State the single most likely way this goes wrong and the cheapest guard against
it. Then give a phased plan -- phases, what each delivers, and what proves each
phase worked. The proof matters more than the plan: this project's history is
green tests and success responses over broken systems, and a phase whose success
criterion cannot fail is not a phase.

================================================================================
CONSTRAINTS ON YOUR ANSWER
================================================================================

  * We use TDD against live services with no mocks. Anything you propose must be
    testable that way -- say HOW you would prove it works.
  * Every ranking change must move nDCG@10 on the human judgements or it is not
    a change worth making.
  * Do not propose anything that sends data outside the customer's
    infrastructure.
  * Do not propose a managed cloud service (no BigQuery, no Snowflake, no
    SageMaker, no vendor feature store). Postgres, Solr, ONNX Runtime and python
    are what exist.
  * Assume the reader knows commerce search well. Skip the introductions.
  * If you think a premise in the context above is WRONG, say so explicitly and
    early. The last consult on this codebase got three of four claims wrong and
    one of its proposed fixes would have emptied every catalogue -- so state
    clearly which of your claims are things you KNOW versus things you are
    INFERRING from what we told you.

Be exhaustive. Long is fine. This is the input to a real implementation plan.
"""

if __name__ == "__main__":
    raise SystemExit(consult(topic="behavioural-whole-gemini", prompt=PROMPT))
