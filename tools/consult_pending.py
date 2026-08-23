#!/usr/bin/env python3
"""Consults on everything still OPEN in Anvi, 2026-08-23.

Four, grouped by what actually blocks what rather than by module:

  topology  multi-tenancy, per-tenant collections, availability split, pricing
  ingest    Spec 2 -- Stream + Push API, deletion semantics, full replace
  authoring workbench open questions + config revisions/rollback (R29-R32)
  strategy  Q1 -- do Endeca buyers want parity or the differentiator

Run:  uv run python tools/consult_pending.py [topology|ingest|authoring|strategy]
      (no argument = all four, in order)
"""

import pathlib
import sys

# The consult modules sit beside this file, not on the package path.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from consult_context import CONTEXT
from consult_gemini import consult

ROLE = (
    "You are a principal architect who has shipped commercial enterprise "
    "commerce search -- the indexing tier, the multi-tenant topology and the "
    "merchandiser tooling -- and has also seen those decisions go wrong at the "
    "second and tenth customer. Be opinionated, specific and prioritized. No "
    "generic fluff, and no 'it depends' without saying what it depends ON and "
    "which way you would call it.\n"
)

TAIL = r"""
================================================================================
CONSTRAINTS ON YOUR ANSWER
================================================================================

  * TDD against live Postgres and Solr, NO MOCKS. Every recommendation needs a
    test that could FAIL.
  * Postgres 17, Solr 10.0.0, ONNX Runtime, python. No managed cloud services.
    Nothing leaves the customer's infrastructure.
  * 4 cores, 15 GB RAM, no GPU, one uvicorn worker, Solr heap 2g.
  * Ranking changes must move nDCG@10 on 5,482 human judgements or they do not
    ship.
  * 🔴 State clearly which claims you KNOW and which you are INFERRING. A prior
    consult on this codebase got three of four claims about it wrong, and one of
    its proposed fixes would have emptied every catalogue. Another proposed a
    bare SHA-256 for the one table that maps to a human.
  * Where something is REVERSIBLE later, say so and say what it costs to
    reverse. This project has just learned that lesson expensively: partitioning
    `events` was one DDL statement while the table was empty and becomes a full
    rewrite under an ACCESS EXCLUSIVE lock the day a tenant has data.
  * Give phases and NUMBERED TASKS at the granularity of a day's work, with file
    paths in the existing layout and the test name for each.

Be exhaustive. Long is fine.
"""

PROMPTS = {
    # ── A ─────────────────────────────────────────────────────────────────────
    "topology": ROLE + CONTEXT + r"""
================================================================================
YOUR SUBJECT — MULTI-TENANCY, SOLR TOPOLOGY AND THE INDEXING DECISIONS
================================================================================

Three things are open, and the first is the one that worries us because it is
the only architectural recommendation two independent consults AGREED on and it
appears NOWHERE in our design.

**1 · PER-TENANT COLLECTIONS.**
Today every tenant shares ONE Solr collection, `catalog_live` (an alias). Doc ids
are namespaced `tenant!site!sku` and every query carries a tenant filter --
`tests/api/test_isolation_boundary.py` proves isolation ROUTE BY ROUTE, and
`tests/test_tenant_scoping.py` proves it store-method by store-method.

Both prior consults independently recommended collection-per-tenant or
core-per-tenant at ~1M SKUs. Their objection was NOT security. It was:
noisy-neighbour segment merges, a shared `filterCache`/`documentCache`, and
rebuild isolation (one tenant's reindex disturbing another's latency).

  (a) Are they right, and at what scale does it actually start to matter? Give
      the number -- documents, tenants, QPS -- at which a shared collection stops
      being the right answer. We currently have 4,998 products and 1 tenant.
  (b) What does it COST to move later? Be concrete about whether this is a
      reversible decision. If it is genuinely cheap to defer, say so plainly and
      we will defer it.
  (c) If we do it, what happens to: the `catalog_live` ALIAS and the blue/green
      reindex built on it; `admin/reindex`; the tenant filter (does it stay as
      defence in depth?); `test_isolation_boundary.py`, which proves isolation by
      route rather than by structure; and a deployment with 200 small tenants,
      where 200 collections may be worse than one.
  (d) Is there a middle option we are missing -- routing/composite ids, implicit
      routing by tenant, per-tenant SHARDS within one collection? Compare them.

**2 · THE AVAILABILITY SPLIT WAS KEPT ON A FALSE PREMISE.**
We split availability into a separate fast-lane field. The argument for it was
that `inv_total_i` is `indexed=false` and therefore "cannot be filterable".
**That is wrong** -- a docValues-only field can be filtered, sorted and faceted,
and the other consult said so explicitly. The split may still be correct, but the
real trade is STALENESS versus SCAN COST, not capability.

  (a) Which is right, at 400k and at 1M documents?
  (b) `fq={!frange l=1}inv_total_i` on a docValues-only field -- what does that
      actually cost per query at those scales? Is it a full scan of the filter
      domain, or does Solr bound it?
  (c) How would you MEASURE this rather than argue it? Give the experiment.

**3 · PER-CONTRACT PRICING.**
B2B customers price per contract, and there can be hundreds of contracts. A field
per contract is obviously wrong. Tiers plus post-retrieval hydration? A separate
price service? Something else? What breaks first, and at what number of
contracts? Note that price must be FILTERABLE and SORTABLE, not merely
displayable -- "under $50" is a facet.

**4 · SCALE, HONESTLY.**
We have measured 4,998 products. The target is 400,000 and eventually 1M. The
embedder runs at a measured 29.4 docs/s, so 400k is ~3.8 hours of embedding.
What ELSE breaks between 5k and 400k that we have not thought about? Be specific
about Solr 10 on a 2g heap with 4 cores.

Also: scalar quantization is BLOCKED -- Solr 10.0.0's `DenseVectorField`
references no ScalarQuantized format. 384-dim float32 vectors at 400k is ~600MB
of vector data. Does that fit the constraint above, and what is the fallback?
""" + TAIL,

    # ── B ─────────────────────────────────────────────────────────────────────
    "ingest": ROLE + CONTEXT + r"""
================================================================================
YOUR SUBJECT — INGESTION, SPEC 2. This spec was never written; write it with me.
================================================================================

What exists today: `POST /feed/{domain}` takes a batch of claims. Postgres is the
source of truth, Solr is a disposable projection. There is a monotonic guard, an
orphan replay for fragments that arrive before their parent, and a blue/green
reindex that verifies a count before swapping the alias.

What is MISSING and needs designing:

**1 · TWO APIS, PUSH AND STREAM.**
We want both: a PUSH API (the customer sends batches) and a STREAM API (a
continuous feed). What is the real difference in contract, not just transport?
Which one owns ordering, which owns retries, and what does a customer with a
nightly full export do differently from one with a live ERP change stream?

**2 · 🔴 DELETION SEMANTICS. This is the gap that worries me most.**
There is no tombstone today. Concretely:
  (a) How does a customer say "this SKU is gone"? An explicit delete, an absence
      from a full feed, or an `active=false` flag? Each has a failure mode --
      name them.
  (b) A FULL-CATALOGUE REPLACE means "anything not in this feed is deleted".
      That is the single most dangerous operation in the product: a truncated
      export deletes the catalogue and reports success. How do you make that
      safe? Thresholds, a dry run, a two-phase commit, a floor on the delete
      ratio?
  (c) Deletion must reach Solr AND Postgres, and must survive a reindex. Where
      does the tombstone live, and how long?
  (d) How does deletion interact with the behavioural data we now keep --
      impressions that reference a doc_id that no longer exists?

**3 · IDEMPOTENCY AND ORDERING.**
The customer WILL retry, WILL send out of order, and WILL replay yesterday's
file by accident. The monotonic guard exists -- is it sufficient? What is the
version/sequence contract, and what happens when a customer has no reliable
version field at all (which is common)?

**4 · PARTIAL UPDATES.**
A price change should not require the whole document. Solr atomic updates
interact badly with several things -- say which, and whether we should expose
partial updates at all given Postgres is the source of truth.

**5 · RESOURCE BOUNDS AT 400k.**
Measured: the embedder does 29.4 docs/s, so a full 400k embed is ~3.8 hours on
this box. What does that mean for the ingestion contract? Can a customer push
400k in one call? What is the backpressure story, the progress/status contract,
and what does `GET /feed/status/{batch_id}` need to report that it does not?

**6 · WHAT THE CUSTOMER ACTUALLY BUILDS.**
Write the integration guide's table of contents. What do we hand a retailer's
integrator on day one, and what mistake will they make anyway?
""" + TAIL,

    # ── C ─────────────────────────────────────────────────────────────────────
    "authoring": ROLE + CONTEXT + r"""
================================================================================
YOUR SUBJECT — THE AUTHORING SURFACE: unresolved questions and config safety
================================================================================

The merchandiser workbench is Django + Wagtail mounted INSIDE the FastAPI app at
`/workbench`. Screens shipped: inspector (why a page resolves), tree (nav_state
hierarchy), a Lego page editor, preview, timeline, synonyms, query health,
facets. Pages and widgets are pydantic in `experience/`; the widget forms are
GENERATED from `model_json_schema()` so screens and API cannot drift.

**FOUR QUESTIONS ARE OPEN and one of them is blocking a field list.**

1 · 🔴 **The `content_id` question -- blocks the editor's final field list.**
Does a `banner` widget hold its copy INLINE in the widget payload, or reference a
Wagtail page by id? Inline is simple and makes the page self-contained; a
reference gets Wagtail's editing, versioning and localisation for free but means
a page can render with a dangling id. Which, and why? Same question for
`rich_text`. Consider that Anvi is sold to retailers who ALREADY have a CMS.

2 · **S1 cannot distinguish "no page exists" from "a page exists but is not
live".** Those are completely different problems for a merchandiser -- one means
"go create it", the other means "check your dates". It needs an API change.
Specify it.

3 · **The product picker searches the LIVE index**, so a draft page can pin a
product that is later deindexed. Validate at publish time, or warn at render
time? Note that publish-time validation is a lie the moment the catalogue
changes afterwards.

4 · **Segment list.** `profile` (a shopper segment) is supplied by the storefront
per request. The context bar needs a dropdown of valid segments. Hold a local
list synced from the commerce platform, or free text until a sync exists? What
does the sync contract look like if we build it?

**AND THE CONFIG-SAFETY REQUIREMENTS WE DEFERRED (R29-R32).**
These were specced as P2 and skipped. They are about the same thing: a
merchandiser making a change they cannot undo.

  R29 append-only config revisions
  R30 pointer activation + ONE-CALL ROLLBACK
  R31 `?preview_revision=` so a merchandiser sees a revision before activating
  R32 config export/import bundle (move merchandising between environments)

  (a) Are these actually P2, or is rollback the thing that stops the first
      customer from being frightened of the tool? Argue it either way and then
      choose.
  (b) What is the minimum version of R29+R30 that is genuinely useful? We
      already have an append-only `audit_log` written in the same transaction as
      every change -- is that enough substrate, or is it the wrong shape?
  (c) R32 export/import: what makes a merchandising bundle portable between
      environments when it references doc_ids, categories and segments that may
      not exist in the target?
  (d) What does a merchandiser need to see BEFORE activating a revision, given
      the resolution walk (`workbench/resolution.py`) is already shared by the
      inspector and the preview?
""" + TAIL,

    # ── D ─────────────────────────────────────────────────────────────────────
    "strategy": ROLE + CONTEXT + r"""
================================================================================
YOUR SUBJECT — THE PRODUCT QUESTION WE CANNOT ANSWER FROM THE CODE
================================================================================

You are now advising on POSITIONING and SEQUENCING, not architecture. Answer as
someone who has sold and delivered enterprise search replacements.

**THE QUESTION, open since 2026-08-12 and unresolved:**

Do Oracle Endeca buyers want the DIFFERENTIATOR track (cross-lingual semantic
retrieval), or do they want "exactly what we had, but supported"?

Nothing in the repository can answer this. It decides what gets built next.

🔴 **And we must argue it honestly, because our headline number was RETRACTED.**
We claimed vector search beat lexical by +0.206 nDCG@10. That was measured
against a judged set we wrote ourselves, full of deliberate vocabulary
mismatches -- an exam written around the candidate. On 5,482 HUMAN judgements,
vector LOSES to lexical by 0.035.

What actually survives:
  * fusion RRF beats lexical alone by **+0.010** nDCG@10
  * cross-encoder reranking adds **+0.035**, three times what fusion earned
  * the vector branch's real contribution is **COVERAGE**: 0 zero-result queries
    against lexical's 5
  * cross-lingual genuinely works: "ventilador de techo" finds English ceiling
    fans where `title_en:ventilador` matches 0 documents

So the differentiator's measured value today is coverage and cross-lingual
retrieval -- not better ranking on ordinary queries.

Answer these:

1 · **Who actually buys an Endeca replacement, and what do they optimise for?**
Be specific about the buyer's role, their risk posture, and what gets a project
killed. Is "supported parity" a sufficient product, commercially?

2 · **Is cross-lingual a real wedge or a demo?** Which retail segments genuinely
have a multilingual catalogue-vs-query mismatch big enough to pay for? Where is
it irrelevant?

3 · **How do we sell +0.010 honestly?** A 1% nDCG gain is not a headline. Is the
zero-result coverage story stronger? What is the RIGHT claim to make, and what
demo makes it undeniable in a room?

4 · **What would you build NEXT** given the state described above -- more parity
depth, or more differentiator? Name the specific feature.

5 · **What is the fastest way to ANSWER question 1 empirically** rather than
guess? We have no customers. What experiment, conversation or artefact would
settle it in two weeks?

6 · **What kills this product?** Name the three most likely reasons Anvi never
gets a second customer, and the cheapest guard against each.
""" + TAIL,
}

if __name__ == "__main__":
    which = sys.argv[1:] or list(PROMPTS)
    rc = 0
    for name in which:
        if name not in PROMPTS:
            raise SystemExit(f"unknown consult {name!r}; pick from {list(PROMPTS)}")
        print(f"\n=== consult: {name} ===", file=sys.stderr)
        rc |= consult(
            topic=f"pending-{name}-gemini", prompt=PROMPTS[name], date="2026-08-23"
        )
    raise SystemExit(rc)
