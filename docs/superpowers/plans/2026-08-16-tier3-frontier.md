# Tier 3 — Frontier Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Read `2026-08-16-roadmap-three-tiers.md` first** for the anti-silo contract
> and the testing standard.

**Goal:** Build the four things a competitor cannot copy by writing a cheque —
each one an extension of work already paid for, and each one aimed at the market
shift from search boxes to AI agents.

**Architecture:** All four rest on the same asset: this system already
*generates* provably-true statements about itself, and already *explains* its
decisions. The capability contract is the manifest, published for machines. The
agent-readiness score is `completeness_score` plus the registry, aimed at a
question the market is now asking loudly. Negotiable retrieval is the resolution
inspector's philosophy applied to constraints. The agent-query evaluation is the
existing harness pointed at a different query shape.

**Tech Stack:** Python 3.13 / uv · FastAPI · MCP · Solr 10 · Postgres 17 · pytest against live services, no mocks.

---

## Why these four

The category moved in 2026. Algolia was named a Leader in the Gartner Magic
Quadrant for Search and Product Discovery as the market shifted to agentic
discovery; Google launched UCP with Walmart, Target and Shopify; AWS shipped an
agentic shopping assistant. The metric retailers are now given is **"AI citations
rate"** — whether a shopping agent retrieves and recommends your inventory at
all — rather than click-through.

And the practical advice being given to retailers is this:

> *Agents cannot recommend products they cannot understand.* Prioritise
> catalogue completeness, feed hygiene and machine-readable product data over
> content marketing.

That is what the 2026-08-15/16 work built, for correctness reasons, before the
market asked for it. Tier 3 is the part that makes it legible from outside.

🔴 **Tier 3 does not substitute for Tier 1.** Being perfectly legible to agents
while lacking autocomplete and replication means an agent can clearly read what
we do not do. Sequence matters.

---

# PHASE 1 — The capability contract

### Task 1: `GET /capabilities`, generated from the same source as the manifest

🔴 **The one rule for this task.** The contract must be produced by the same
code that produces `docs/CAPABILITIES.md`. A second description of the system is
a second thing that drifts, and this entire tier's credibility rests on the
document being true by construction.

**Files:**
- Create: `src/csearch/capability/contract.py`
- Modify: `tools/gen_capability_manifest.py` (extract the shared builder)
- Test: `tests/capability/test_contract.py`, `tests/api/test_capabilities_api.py`

- [ ] **Step 1: Write the failing test**

Create `tests/capability/test_contract.py`:

```python
"""A machine-readable statement of what this deployment can actually do.

Nobody else has one that is true by construction. Every vendor's API
documentation is written by hand and drifts; ours is produced by executing the
mapper and asking the live schema what happened -- which is why an agent can
compose a correct query from it on the first attempt.
"""

import pytest

from csearch.capability.contract import build_contract

pytestmark = pytest.mark.live


def test_the_contract_lists_only_fields_that_exist(contract):
    """The claim. An agent that filters on a field we advertise and do not have
    gets a 400 and stops trying."""
    from csearch.index.solr import SolrAdapter
    live = SolrAdapter("http://localhost:8983/solr")
    concrete, dynamic, _ = live._field_flags("catalog_esci_v1")
    for f in contract.filterable:
        assert f in concrete or any(
            f.startswith(p[:-1]) for p in dynamic if p.endswith("*")
        ), f"the contract advertises {f!r}, which is not in the schema"


def test_a_field_the_contract_calls_FILTERABLE_can_actually_be_filtered(contract):
    """🔴 The discriminator, and the reason this is not a documentation task.
    `indexed=false` fields can be sorted and faceted but NOT filtered by an
    index lookup -- advertising one as filterable sends an agent down a linear
    scan or a 400."""
    from csearch.index.solr import SolrAdapter
    from csearch.model.plan import Filter, RetrievalPlan

    adapter = SolrAdapter("http://localhost:8983/solr")
    for field in contract.filterable[:10]:
        adapter.query(RetrievalPlan(
            filters=[Filter(field=field, values=["anything"])], rows=0),
            "catalog_esci_v1")  # must not raise


def test_a_field_the_contract_calls_FACETABLE_returns_facet_counts(contract):
    ...


def test_the_contract_does_NOT_advertise_an_unfilterable_field(contract):
    """price_grp_f_* is docValues-only. It is real, it is useful, and it is not
    an index lookup -- so it belongs in `sortable`, not `filterable`."""
    assert not any(f.startswith("price_grp_f_") for f in contract.filterable)


def test_the_contract_and_the_manifest_cannot_disagree(contract):
    """Both come from one builder. If this ever fails, someone has written a
    second description of the system."""
    from tools.gen_capability_manifest import emitted_field_flags
    assert set(contract.all_fields) == set(emitted_field_flags())


def test_the_contract_names_the_query_capabilities_not_just_fields(contract):
    """An agent needs to know it can ask for semantic search and reranking, not
    only which fields exist."""
    assert "semantic" in contract.query_modes
    assert "rerank" in contract.query_modes
    assert contract.match_modes


def test_the_contract_states_what_is_NOT_supported(contract):
    """🔴 The most useful half. An agent that knows we have no recommendations
    endpoint asks somewhere else instead of retrying; one that discovers it by
    404 has already wasted the shopper's turn."""
    assert contract.unsupported
    assert "recommendations" in contract.unsupported
```

- [ ] **Step 2: Extract the shared builder**

Move the field-flag computation out of `tools/gen_capability_manifest.py` into
`src/csearch/capability/contract.py` as `emitted_field_flags()`, and have the
tool import it. The tool keeps its fixture and its markdown rendering; the
*truth* moves into `src/` where the API can reach it.

⚠️ Check `tests/test_layering.py` before choosing where `capability/` sits — it
must read the live schema, so it will need `httpx` or a port, and the boundary
has to be declared either way.

- [ ] **Step 3: Add the route**

`GET /capabilities`, requiring `search`. Classify it in `NO_TENANT_DATA` with a
reason **only if** the contract is genuinely tenant-independent. It is not, once
the registry governs facets — a tenant's facet set is theirs. So it belongs in
`ISOLATION_TESTED` with a test proving two tenants get different facet lists.

- [ ] **Step 4: Verify and commit**

---

### Task 2: An MCP server, so an agent can use it without an integration

**Files:**
- Create: `src/csearch/capability/mcp.py`, `ops/bin/run-mcp.sh`
- Test: `tests/capability/test_mcp.py`

- [ ] **Step 1: Write the failing test**

```python
"""The MCP surface. Tools, not endpoints: an agent picks a tool by its
description, so the description IS the interface.
"""

def test_the_search_tool_declares_its_parameters_from_the_contract(mcp):
    """Hand-written tool schemas drift from the engine. This one is generated,
    so a field added to the index is filterable through MCP the same day."""
    tool = mcp.tool("search_products")
    assert set(tool.parameters["properties"]) >= {"query", "filters", "limit"}


def test_the_search_tool_returns_products_an_agent_can_cite(mcp,
                                                            seeded_catalogue):
    """Not a 200. The response must carry what a shopping agent needs to
    RECOMMEND: a title, a price, availability, and a URL. A result an agent
    cannot cite is a result that does not exist."""
    out = mcp.call("search_products", {"query": "ceiling fan", "limit": 5})
    assert out["products"]
    first = out["products"][0]
    for field in ("title", "doc_id", "availability"):
        assert first.get(field), f"{field} missing; an agent cannot cite this"


def test_the_tenant_comes_from_the_credential_not_the_tool_arguments(mcp):
    """🔴 An MCP tool that accepts tenant_id is a door into every catalogue.
    The rule is the same as for /search and the feed."""
    tool = mcp.tool("search_products")
    assert "tenant_id" not in tool.parameters["properties"]


def test_an_excluded_product_is_not_returned_through_MCP(mcp,
                                                         excluded_product):
    """The fourth door. Search, autocomplete, recommendations and now MCP all
    honour the same merchandiser exclusion."""
    out = mcp.call("search_products", {"query": excluded_product.title})
    assert excluded_product.doc_id not in [p["doc_id"] for p in out["products"]]
```

- [ ] **Step 2: Implement over the SAME pipeline** — the MCP tool calls the
      query pipeline, not Solr. A second retrieval path is a second set of bugs
      and a fourth place the exclusion can leak.

- [ ] **Step 3: Verify and commit**

---

# PHASE 2 — Agent-readiness score

### Task 3: Name the attribute that blocks the citation

`completeness_score` already exists as merchandiser triage. The market now asks
a sharper question, and a number between 0 and 1 does not answer it.

**Files:**
- Create: `src/csearch/registry/readiness.py`
- Test: `tests/registry/test_readiness.py`

- [ ] **Step 1: Write the failing test**

```python
"""Agent-readiness: WHICH attribute is missing, not how complete the product is.

'0.62' tells a merchandiser nothing they can act on. 'This SKU cannot be
recommended for "waterproof size 10" because `waterproof` and `size` are absent'
is a work item.
"""

def test_a_complete_product_is_ready(readiness, registry):
    ...


def test_an_incomplete_product_NAMES_the_missing_attributes(readiness, registry):
    """🔴 The whole feature. A score without the names is the score we already
    had."""
    report = readiness.for_doc(product_missing=["waterproof", "size"])
    assert set(report.missing) == {"waterproof", "size"}


def test_only_attributes_the_REGISTRY_requires_are_counted(readiness, registry):
    """A books tenant is not penalised for missing `waterproof`. Applicability
    comes from the registry, which is why this could not be built before it."""
    ...


def test_a_missing_attribute_that_is_not_facetable_or_filterable_is_not_counted(
        readiness, registry):
    """An agent filters and facets. A display-only attribute being absent does
    not block a citation, and counting it produces busywork that trains
    merchandisers to ignore the score."""
    ...


def test_the_report_ranks_products_by_how_much_traffic_they_would_unblock(
        readiness, registry, signals):
    """A merchandiser has finite time. Fixing the top seller beats fixing an
    alphabetically-first product, and without ranking the list is unusable at
    catalogue scale."""
    ...
```

- [ ] **Step 2: Implement over the registry, not over a hardcoded list**
- [ ] **Step 3: 🔴 Put it on a workbench screen** — a score reachable only by API
      is a silo. It belongs next to the product editor, ranked, with the missing
      attributes as links to where they get filled in.
- [ ] **Step 4: Verify and commit**

---

# PHASE 3 — Negotiable retrieval

### Task 4: Constraints that explain their own failure

The most novel thing on this roadmap. Agent queries are constraint-heavy —
*"waterproof hiking boots under £150, size 10, ships by Friday"* — and every
platform returns zero results for the ones that cannot all be satisfied. An
agent then either gives up or retries blindly.

**Files:**
- Create: `src/csearch/query/stages/constraints.py`
- Test: `tests/query/test_negotiable.py`

- [ ] **Step 1: Write the failing test**

```python
"""When a query returns nothing, say WHICH constraint emptied it.

The resolution inspector answers "why is this page showing?" for merchandisers.
This answers "why is nothing showing?" for agents -- and it is the difference
between an agent abandoning us and completing a sale at a slightly different
size.
"""

def test_a_satisfiable_query_returns_products_and_no_diagnosis(pipeline):
    ...


def test_an_unsatisfiable_query_names_the_binding_constraint(pipeline, boots):
    """Not 'no results'. WHICH one, and how many it removed."""
    out = pipeline.search("hiking boots", filters={
        "attr_s_waterproof": "true", "attr_i_size": "10",
        "price_flt_f_default": "<150"})
    assert out.hits == []
    assert out.constraints.binding == "attr_i_size"
    assert out.constraints.eliminated["attr_i_size"] > 0


def test_it_reports_what_relaxing_each_constraint_would_return(pipeline, boots):
    """🔴 The negotiation. An agent can then choose: size 10.5 in stock now, or
    size 10 shipping Tuesday. Without the counts it is guessing."""
    out = pipeline.search("hiking boots", filters={
        "attr_s_waterproof": "true", "attr_i_size": "10"})
    assert out.constraints.relaxations["attr_i_size"].would_return > 0


def test_the_relaxation_counts_are_REAL_not_estimated(pipeline, boots):
    """The discriminator. An estimate that is wrong sends the agent to a dead
    end and it does not come back. Each count must be a real query."""
    out = pipeline.search("hiking boots", filters={
        "attr_s_waterproof": "true", "attr_i_size": "10"})
    predicted = out.constraints.relaxations["attr_i_size"].would_return
    actual = pipeline.search("hiking boots", filters={
        "attr_s_waterproof": "true"}).total
    assert predicted == actual


def test_HARD_constraints_are_never_offered_for_relaxation(pipeline):
    """🔴 Prescription, age, hazmat, region and entitlements are non-overridable.
    Offering to relax one is offering to break the law, and an agent would take
    the offer."""
    out = pipeline.search("medicine", filters={"prescription_required": "false"})
    assert "prescription_required" not in out.constraints.relaxations
    assert "entitlement_tokens" not in out.constraints.relaxations


def test_the_diagnosis_costs_nothing_when_the_query_succeeds(pipeline, boots):
    """It must run ONLY on zero results. Paying N extra queries on every
    successful search to explain a failure that did not happen is how a good
    idea becomes a latency regression."""
    ...
```

- [ ] **Step 2: Implement as a stage that runs only on zero results**

Mirrors how `spell` already triggers on zero results — same pattern, same
placement in the pipeline, and the same reason.

- [ ] **Step 3: Measure the added latency on the failure path and record it**
- [ ] **Step 4: Verify and commit**

---

# PHASE 4 — Measure ourselves on agent traffic

### Task 5: An agent-query judged set

Our nDCG comes from ESCI: **human** queries averaging 6.2 words. Agent queries
are longer, natural-language and multi-constraint. We do not know how we perform
on them, and neither does any competitor — which is the opportunity.

**Files:**
- Create: `tools/build_agent_queries.py`, `tools/judged_set_agent.json`, `tools/eval_agent_queries.py`

- [ ] **Step 1: Generate agent-shaped queries from the existing corpus**

Take ESCI products and produce the queries an agent would send for them —
constraint-bearing, natural-language. **Judge them against the ESCI relevance
labels we already have**, so the judgements stay human even though the query
phrasing is synthetic.

🔴 **State that limitation prominently.** The repo has already retracted one
claim measured against a judged set it wrote itself — *"an exam written around
the candidate"*. Synthetic **queries** over human **labels** is a weaker claim
than ESCI and a much stronger one than authoring both, and the difference must
be written down, not implied.

- [ ] **Step 2: Measure the current pipeline on it, and publish the number**

Expected shape:

```
agent-shaped queries : 191
mean length          : ~18 words (ESCI: 6.2)
nDCG@10 lexical      : 0.xxx
nDCG@10 fusion       : 0.xxx
nDCG@10 fusion+rerank: 0.xxx
```

- [ ] **Step 3: Whatever it says, record it**

If we are bad at agent queries, that is the most valuable thing this tier
produces — it says which of the four phases to fund. A number that only gets
published when flattering is marketing, not measurement.

---

## Definition of done for Tier 3

```
- [ ] GET /capabilities generated by the SAME builder as CAPABILITIES.md, with a
      test that fails if a second description appears
- [ ] The contract states what is NOT supported, not only what is
- [ ] MCP tools run through the query pipeline, take no tenant_id, and honour
      exclude_from_search_b
- [ ] Agent-readiness names the missing attributes and ranks by traffic, on a
      workbench screen
- [ ] Negotiable retrieval reports REAL relaxation counts, never relaxes a HARD
      constraint, and costs nothing on the success path
- [ ] The agent-query number is published whatever it says
- [ ] Full suite green, ruff clean, dev environment restored
```

## Deliberately not in Tier 3

- **Implementing ACP or UCP wire protocols.** Both are moving — OpenAI
  deprecated Instant Checkout in March 2026 and moved to discovery-plus-redirect.
  MCP plus a capability contract covers discovery, which is the half that
  touches search. Checkout is not our layer.
- **A generative answer layer.** It needs an LLM in the request path, a cost
  model and a hallucination policy. The capability contract makes us *usable by*
  someone else's LLM, which is the cheaper half of the same value.
- **Anything that requires shipping data off the customer's infrastructure.**
  Running entirely on customer infra is why we are not a processor under GDPR or
  DPDP, and that argument gets stronger as agents carry more personal context,
  not weaker.
