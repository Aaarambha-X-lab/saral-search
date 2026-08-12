# Phase 1b — Match Modes and the Configurable Ranking Stack

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the parity half of Phase 1 — Endeca match modes expressed as Solr `mm`, the two-pass MatchAllPartial fallback, and a configurable sort-clause stack — then measure nDCG@10 against a judged set so ranking changes are proven rather than argued.

**Architecture:** `RetrievalPlan` gains `match_mode` and `sort_stack`; both are engine-agnostic intent, and `SolrAdapter` remains the only module that knows they become `mm` and a comma-joined `sort`. The two-pass fallback lives in the query pipeline, not the adapter, because "retry with a looser rule" is a policy decision the engine must not own.

**Tech Stack:** Python 3.12, pydantic v2, Solr 10 (edismax `mm`), pytest against live Postgres + Solr.

---

## 🔴 The hazard this plan must not walk into

Spec §3.5 measured it: **`rq={!rerank}` and an explicit `sort` are mutually exclusive — the rerank
wins and the sort is silently discarded.** `SolrAdapter.query` sends `rq` whenever a
`VectorStrategy` carries a vector. The moment Task 3 lets a plan carry a sort stack, any plan
carrying *both* produces a result set where one of them did nothing, with **no error**.

This plan therefore does not "handle" the conflict — it **refuses** it (Task 4). Application-layer
fusion is the real answer and belongs to Phase 2; until it exists, asking for both is a bug in the
caller and must say so out loud.

---

## Scope

**In:** `match_mode` on the plan and its `mm` mapping, MatchAllPartial two-pass fallback,
`SortClause` + sort-stack mapping, the sort/rerank refusal, and an nDCG@10 harness over a judged set.

**Out, deliberately:** rule store, pins/buries, redirects, synonyms, app-layer fusion (all Phase 2);
implicit selection and precedence (Phase 3). Merchandising fields stay unindexed until Phase 2 —
Task 6 only records that they are dead data.

---

## File Structure

```
src/csearch/model/plan.py            # + MatchMode, SortClause; RetrievalPlan gains match_mode, sort_stack
src/csearch/index/solr.py            # + _mm_for(), sort-stack mapping, sort/rerank refusal
src/csearch/query/stages/retrieve.py # + two-pass MatchAllPartial fallback
tools/eval_ndcg.py                   # judged-set nDCG@10 harness
tests/model/test_plan.py             # match_mode + sort_stack contract
tests/index/test_solr_adapter.py     # mm behaviour, sort ordering, the refusal
tests/query/test_stages.py           # fallback fires only when the strict pass is empty
tests/test_ndcg_harness.py           # the metric itself is tested before it is trusted
```

**Boundary rule:** `model/` must not learn Solr syntax. `mm` and `sort` strings appear **only** in
`src/csearch/index/solr.py`. `tests/test_layering.py` already enforces this; do not weaken it.

---

## Task 1: Match modes on the contract

**Files:** Modify `src/csearch/model/plan.py`; Test: `tests/model/test_plan.py`

Endeca's MatchAll / MatchAny / MatchPartial map onto edismax `mm`. Keeping the enum in `model/`
means a future engine swap rewrites one adapter, not every caller.

- [ ] **Step 1: Write the failing test**

Append to `tests/model/test_plan.py`:

```python
def test_plan_defaults_to_match_all():
    from csearch.model.plan import RetrievalPlan

    assert RetrievalPlan().match_mode == "all"


def test_plan_accepts_every_endeca_match_mode():
    from csearch.model.plan import RetrievalPlan

    for mode in ("all", "any", "partial", "all_partial"):
        assert RetrievalPlan(match_mode=mode).match_mode == mode


def test_plan_rejects_an_unknown_match_mode():
    import pytest
    from pydantic import ValidationError

    from csearch.model.plan import RetrievalPlan

    with pytest.raises(ValidationError):
        RetrievalPlan(match_mode="fuzzy")
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/model/test_plan.py -v
```
Expected: FAIL — `RetrievalPlan` has no field `match_mode` (pydantic ignores it, so the first
assertion raises `AttributeError`).

- [ ] **Step 3: Implement**

In `src/csearch/model/plan.py`, add the alias above `RetrievalPlan`:

```python
MatchMode = Literal["all", "any", "partial", "all_partial"]
```

and add the field to `RetrievalPlan`, directly after `rerank`:

```python
    match_mode: MatchMode = "all"
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/model/test_plan.py -v
```
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/csearch/model/plan.py tests/model/test_plan.py
git commit -m "feat(model): match_mode on RetrievalPlan"
```

---

## Task 2: `mm` mapping in the adapter

**Files:** Modify `src/csearch/index/solr.py`; Test: `tests/index/test_solr_adapter.py`

`mm` only means anything under edismax, so it is set only when a `LexicalStrategy` is present.
`all_partial` is deliberately mapped to `100%` here: its *fallback* is a pipeline concern (Task 5),
and the first pass of a two-pass fallback is exactly MatchAll.

- [ ] **Step 1: Write the failing test**

Append to `tests/index/test_solr_adapter.py`:

```python
def test_match_all_requires_every_term(adapter):
    """MatchAll: a document missing one term must not come back."""
    adapter.upsert([_doc("S1", "Running Shoe"), _doc("S2", "Trail Sandal")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="running shoe")],
        match_mode="all",
    )
    rs = adapter.query(plan, COLLECTION)
    assert [h.doc_id for h in rs.hits] == ["acme!US!S1"]


def test_match_any_returns_partial_matches(adapter):
    """MatchAny: one term is enough."""
    adapter.upsert([_doc("S1", "Running Shoe"), _doc("S2", "Trail Sandal")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="running sandal")],
        match_mode="any",
    )
    assert adapter.query(plan, COLLECTION).total == 2


def test_match_mode_is_not_sent_without_a_lexical_strategy(adapter):
    """mm is an edismax parameter. Sending it on a pure *:* query is noise."""
    plan = RetrievalPlan(match_mode="any")
    assert adapter._params_for(plan).get("mm") is None
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/index/test_solr_adapter.py -v -k "match"
```
Expected: FAIL — `AttributeError: 'SolrAdapter' object has no attribute '_params_for'`.

- [ ] **Step 3: Extract the parameter builder**

The adapter currently builds params inline inside `query()`. Split the building from the sending so
tests can assert on parameters without a round trip. In `src/csearch/index/solr.py`, change the
signature of `query` and move the body:

```python
    _MM = {"all": "100%", "any": "1", "partial": "2<-1", "all_partial": "100%"}

    def _params_for(self, plan: RetrievalPlan) -> dict[str, Any]:
        params: dict[str, Any] = {
            "wt": "json",
            "start": plan.start,
            "rows": plan.rows,
            "fl": "id,score,display_min_s,sku,brand_exact",
        }

        lexical = next(
            (s for s in plan.strategies if isinstance(s, LexicalStrategy)), None
        )
        if lexical:
            params["defType"] = "edismax"
            params["qf"] = " ".join(f"{k}^{v}" for k, v in lexical.fields.items())
            params["q"] = lexical.query
            # mm is meaningless outside edismax; only set it when there is a
            # lexical query for it to constrain.
            params["mm"] = self._MM[plan.match_mode]
        else:
            params["q"] = "*:*"

        # kNN runs as a RERANKER so the lexical query defines the facet domain.
        # Using it as a should-clause would truncate the match set via topK and
        # corrupt facet counts on category pages.
        vector = next((s for s in plan.strategies if isinstance(s, VectorStrategy)), None)
        if vector and vector.vector:
            literal = "[" + ",".join(str(x) for x in vector.vector) + "]"
            params["rq"] = (
                f"{{!rerank reRankQuery=$rqq reRankDocs={vector.topk} "
                f"reRankWeight={vector.weight}}}"
            )
            params["rqq"] = f"{{!knn f={vector.field} topK={vector.topk}}}{literal}"

        fqs = [self._filter_to_fq(f) for f in plan.filters]
        if plan.collapse:
            fqs.append(f"{{!collapse field={plan.collapse} nullPolicy=expand}}")
        if fqs:
            params["fq"] = fqs

        if plan.facets:
            params["facet"] = "true"
            params["facet.field"] = [f.field for f in plan.facets]
            params["facet.mincount"] = 1

        return params

    def query(self, plan: RetrievalPlan, collection: str) -> ResultSet:
        params = self._params_for(plan)

        # POST, always -- never GET. A kNN vector travels in `rqq`, and a real
        # 384-dim embedding serialises to a ~8,950 char URL against Jetty's
        # 8192-byte requestHeaderSize, which Solr answers with 414 URI Too Long.
        # One transport for every query, so the path under test is the path
        # production runs; branching on "is there a vector" would leave the
        # lexical route untested against the limit it will eventually hit.
        r = self._client.post(f"{self._base}/{collection}/select", data=params)
        r.raise_for_status()
        data = r.json()

        hits = [
            Hit(
                doc_id=d["id"],
                score=d.get("score", 0.0),
                fields={k: v for k, v in d.items() if k not in ("id", "score")},
            )
            for d in data["response"]["docs"]
        ]

        facets: dict[str, Any] = {}
        raw = data.get("facet_counts", {}).get("facet_fields", {})
        for field, flat in raw.items():
            facets[field] = dict(zip(flat[::2], flat[1::2], strict=False))

        return ResultSet(hits=hits, total=data["response"]["numFound"], facets=facets)
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/index/test_solr_adapter.py -v
```
Expected: all pass, including the pre-existing adapter tests.

- [ ] **Step 5: Commit**

```bash
git add src/csearch/index/solr.py tests/index/test_solr_adapter.py
git commit -m "feat(index): map match_mode to edismax mm"
```

---

## Task 3: The sort stack on the contract

**Files:** Modify `src/csearch/model/plan.py`; Test: `tests/model/test_plan.py`

Endeca ranks by an ordered stack of modules (Nterms, Exact, Static). Spec §3.2.1 is explicit that
this is a **migration instrument** for proving parity — not the ranking we intend to ship. Modelling
it as an ordered list keeps that honest: the stack is data, so a deployment can carry its own.

- [ ] **Step 1: Write the failing test**

Append to `tests/model/test_plan.py`:

```python
def test_sort_clause_defaults_to_descending():
    from csearch.model.plan import SortClause

    assert SortClause(module="static", field="rating_bayes_f").direction == "desc"


def test_sort_stack_is_ordered_and_defaults_empty():
    from csearch.model.plan import RetrievalPlan, SortClause

    assert RetrievalPlan().sort_stack == []
    plan = RetrievalPlan(
        sort_stack=[
            SortClause(module="exact"),
            SortClause(module="static", field="rating_bayes_f"),
        ]
    )
    assert [c.module for c in plan.sort_stack] == ["exact", "static"]


def test_static_module_requires_a_field():
    import pytest
    from pydantic import ValidationError

    from csearch.model.plan import SortClause

    with pytest.raises(ValidationError):
        SortClause(module="static")
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/model/test_plan.py -v -k "sort"
```
Expected: FAIL — `ImportError: cannot import name 'SortClause'`.

- [ ] **Step 3: Implement**

In `src/csearch/model/plan.py`, add above `RetrievalPlan`:

```python
class SortClause(BaseModel):
    """One module in the Endeca ranking stack.

    `nterms` and `exact` are computed from the query, so they carry no field.
    `static` sorts on an indexed value and is meaningless without one -- a
    stack silently missing its tie-breaker is the failure this validator stops.
    """

    module: Literal["nterms", "exact", "static", "score"]
    field: str | None = None
    direction: Literal["asc", "desc"] = "desc"

    @model_validator(mode="after")
    def _static_needs_a_field(self) -> "SortClause":
        if self.module == "static" and not self.field:
            raise ValueError("a 'static' sort module requires a field")
        return self
```

Extend the import at the top of the file:

```python
from pydantic import BaseModel, Field, model_validator
```

and add to `RetrievalPlan`, directly after `match_mode`:

```python
    sort_stack: list[SortClause] = Field(default_factory=list)
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/model/test_plan.py -v
```
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/csearch/model/plan.py tests/model/test_plan.py
git commit -m "feat(model): SortClause and the Endeca sort stack"
```

---

## Task 4: Sort-stack mapping, and refusing the silent conflict

**Files:** Modify `src/csearch/index/solr.py`; Test: `tests/index/test_solr_adapter.py`

This is the task the whole plan exists to get right. Mapping the stack is easy; the value is the
**refusal**, because spec §3.5 proved the conflict fails quietly.

- [ ] **Step 1: Write the failing test**

Append to `tests/index/test_solr_adapter.py`:

```python
def test_sort_stack_becomes_a_comma_joined_sort(adapter):
    from csearch.model.plan import SortClause

    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")],
        sort_stack=[
            SortClause(module="exact"),
            SortClause(module="static", field="rating_bayes_f"),
            SortClause(module="score"),
        ],
    )
    assert adapter._params_for(plan)["sort"] == (
        "exact_match_i desc,rating_bayes_f desc,score desc"
    )


def test_sort_stack_actually_reorders_results(adapter):
    """Ranking is measured, not asserted -- so assert on real Solr order."""
    from csearch.model.plan import SortClause

    low = _doc("S1", "Running Shoe")
    high = _doc("S2", "Running Shoe Pro")
    # NOTE: the model field is `rating_bayesian`; the Solr field is
    # `rating_bayes_f`. Verified in mapping.py:70-71 -- they are NOT the same name.
    low.signals.rating_bayesian = 1.0
    high.signals.rating_bayesian = 5.0
    adapter.upsert([low, high], COLLECTION)
    adapter.commit(COLLECTION)

    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="running")],
        sort_stack=[SortClause(module="static", field="rating_bayes_f")],
    )
    assert [h.doc_id for h in adapter.query(plan, COLLECTION).hits] == [
        "acme!US!S2",
        "acme!US!S1",
    ]


def test_sort_stack_with_a_vector_is_refused_not_silently_dropped(adapter):
    """🔴 Solr lets rq={!rerank} win and DISCARDS sort, with no error.

    Measured in spec 3.5: sort=views asc alone -> A,C,B; with rerank -> B,C,A.
    A caller asking for both has a bug, and the only safe answer until
    application-layer fusion lands (Phase 2) is to refuse.
    """
    import pytest

    from csearch.index.solr import SortRerankConflictError
    from csearch.model.plan import SortClause, VectorStrategy

    plan = RetrievalPlan(
        strategies=[
            LexicalStrategy(fields={"title_en": 1.0}, query="shoe"),
            VectorStrategy(field="text_vector", topk=10, vector=[0.1] * 384),
        ],
        sort_stack=[SortClause(module="static", field="rating_bayes_f")],
    )
    with pytest.raises(SortRerankConflictError):
        adapter._params_for(plan)
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/index/test_solr_adapter.py -v -k "sort"
```
Expected: FAIL — `ImportError: cannot import name 'SortRerankConflictError'`.

- [ ] **Step 3: Add the schema field the `exact` module needs**

`exact_match_i` does not exist yet. In
`ops/solr/configsets/catalog/conf/managed-schema.xml`, add beside the other signal fields:

```xml
  <field name="exact_match_i" type="pint" indexed="true" stored="false" docValues="true" default="0"/>
```

Restart Solr so the configset reloads:

```bash
./ops/bin/stop-dev.sh && ./ops/bin/start-dev.sh
```

- [ ] **Step 4: Implement**

In `src/csearch/index/solr.py`, add near the top of the module:

```python
class SortRerankConflictError(ValueError):
    """A plan asked for both a sort stack and a kNN rerank.

    Solr resolves this by letting the rerank win and DISCARDING the sort --
    silently, with a 200 and a plausible-looking result set. Refusing is the
    only honest option until application-layer fusion lands (Phase 2).
    """
```

Add the module-to-field map beside `_MM`:

```python
    _SORT_FIELD = {
        "nterms": "nterms_i",
        "exact": "exact_match_i",
        "score": "score",
    }
```

and, inside `_params_for`, immediately after the `vector` block:

```python
        if plan.sort_stack:
            if vector and vector.vector:
                raise SortRerankConflictError(
                    "sort_stack and a kNN rerank cannot both apply: Solr keeps the "
                    "rerank and drops the sort without error. Use one, or wait for "
                    "application-layer fusion (Phase 2)."
                )
            params["sort"] = ",".join(
                f"{self._SORT_FIELD.get(c.module) or c.field} {c.direction}"
                for c in plan.sort_stack
            )
```

- [ ] **Step 5: Run to verify it passes**

```bash
uv run pytest tests/index/test_solr_adapter.py -v
```
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add src/csearch/index/solr.py tests/index/test_solr_adapter.py ops/solr/configsets/catalog/conf/managed-schema.xml
git commit -m "feat(index): sort stack mapping; refuse the silent sort/rerank conflict"
```

---

## Task 5: MatchAllPartial two-pass fallback

**Files:** Modify `src/csearch/query/stages/retrieve.py`; Test: `tests/query/test_stages.py`

Endeca's MatchAllPartial means "all terms, but if that finds nothing, loosen". That is a **policy**
retry, so it lives in the pipeline stage. Putting it in the adapter would hide a second network call
inside something that looks like one query.

- [ ] **Step 1: Write the failing test**

Append to `tests/query/test_stages.py`:

```python
class _RecordingAdapter:
    """Returns empty for the strict pass, one hit for the loose pass."""

    def __init__(self, strict_total: int) -> None:
        self.modes: list[str] = []
        self._strict_total = strict_total

    def query(self, plan, collection):
        from csearch.model.plan import ResultSet

        self.modes.append(plan.match_mode)
        if plan.match_mode == "all":
            if self._strict_total:
                return ResultSet(hits=[], total=self._strict_total)
            return ResultSet(hits=[], total=0)
        return ResultSet(hits=[], total=7)


def _ctx(raw: str = "red running shoe"):
    from csearch.model.context import QueryContext

    return QueryContext.model_validate(
        {"input": {"raw": raw, "locale": "en-US", "site_id": "US", "tenant_id": "acme"}}
    )


def test_all_partial_falls_back_when_the_strict_pass_is_empty():
    from csearch.query.stages.retrieve import RetrieveStage

    adapter = _RecordingAdapter(strict_total=0)
    ctx = _ctx()
    ctx.input.match_mode = "all_partial"
    out = RetrieveStage(adapter, "catalog_test_v1").run(ctx)
    assert adapter.modes == ["all", "any"]
    assert out.output.results.total == 7
    assert out.diag.notes.get("match_fallback") is True


def test_all_partial_does_not_fall_back_when_the_strict_pass_hit():
    from csearch.query.stages.retrieve import RetrieveStage

    adapter = _RecordingAdapter(strict_total=3)
    ctx = _ctx()
    ctx.input.match_mode = "all_partial"
    out = RetrieveStage(adapter, "catalog_test_v1").run(ctx)
    assert adapter.modes == ["all"], "a hit on the strict pass must not trigger a retry"
    assert out.diag.notes.get("match_fallback") is None


def test_plain_all_never_falls_back():
    from csearch.query.stages.retrieve import RetrieveStage

    adapter = _RecordingAdapter(strict_total=0)
    ctx = _ctx()
    out = RetrieveStage(adapter, "catalog_test_v1").run(ctx)
    assert adapter.modes == ["all"]
    assert out.output.results.total == 0
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/query/test_stages.py -v -k "partial or fall"
```
Expected: FAIL — `QueryContext.input` has no `match_mode`, and `diag` has no `notes`.

- [ ] **Step 3: Extend the context**

Read `src/csearch/model/context.py` first, then add `match_mode: MatchMode = "all"` to the input
model and `notes: dict[str, Any] = Field(default_factory=dict)` to the diag model, importing
`MatchMode` from `csearch.model.plan`. Keep the existing field ordering and style.

- [ ] **Step 4: Implement the fallback**

Replace the body of `RetrieveStage.run` in `src/csearch/query/stages/retrieve.py`:

```python
    def run(self, ctx: QueryContext) -> QueryContext:
        lang = ctx.derived.language or "en"
        title_field = _TITLE_FIELD.get(lang, "title_en")
        requested = ctx.input.match_mode

        # MatchAllPartial is two passes, not a mode Solr understands: try every
        # term, and only if that finds nothing, loosen. Doing this here rather
        # than in the adapter keeps the second network call visible.
        first_pass = "all" if requested == "all_partial" else requested

        plan = RetrievalPlan(
            strategies=[
                LexicalStrategy(
                    fields={title_field: 3.0, "brand_text": 1.5},
                    query=ctx.derived.corrected or ctx.input.raw,
                )
            ],
            filters=[
                # tenant and site are injected server-side, never client-supplied
                Filter(field="site_id", eq=ctx.input.site_id),
                Filter(field="entitlement_tokens", any=ctx.input.entitlement_tokens),
            ],
            match_mode=first_pass,
        )
        results = self._adapter.query(plan, self._collection)

        if requested == "all_partial" and results.total == 0:
            plan = plan.model_copy(update={"match_mode": "any"})
            results = self._adapter.query(plan, self._collection)
            ctx.diag.notes["match_fallback"] = True

        ctx.plan = plan
        ctx.output.results = results
        return ctx
```

- [ ] **Step 5: Run to verify it passes**

```bash
uv run pytest tests/query/ -v
```
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add src/csearch/query/stages/retrieve.py src/csearch/model/context.py tests/query/test_stages.py
git commit -m "feat(query): MatchAllPartial two-pass fallback with a diag note"
```

---

## Task 6: nDCG@10 harness

**Files:** Create `tools/eval_ndcg.py`, `tests/test_ndcg_harness.py`

Phase 1's exit criterion is "nDCG@10 measured against a judged set". A metric nobody tested is a
metric nobody should trust, so the maths gets unit tests **before** it is pointed at Solr.

- [ ] **Step 1: Write the failing test**

Create `tests/test_ndcg_harness.py`:

```python
import math

import pytest

from tools.eval_ndcg import dcg, ndcg_at_k


def test_dcg_of_an_empty_ranking_is_zero():
    assert dcg([]) == 0.0


def test_dcg_discounts_by_log2_of_rank():
    """A gain at rank 2 is worth 1/log2(3) of its face value."""
    assert math.isclose(dcg([0.0, 3.0]), 3.0 / math.log2(3))


def test_perfect_ranking_scores_one():
    assert math.isclose(ndcg_at_k([3, 2, 1], {"a": 3, "b": 2, "c": 1}, ["a", "b", "c"], 10), 1.0)


def test_reversed_ranking_scores_less_than_one():
    assert ndcg_at_k(None, {"a": 3, "b": 2, "c": 1}, ["c", "b", "a"], 10) < 1.0


def test_no_judged_document_retrieved_scores_zero():
    assert ndcg_at_k(None, {"a": 3}, ["x", "y"], 10) == 0.0


def test_k_truncates_the_ranking():
    """A relevant document at rank 11 must not count towards nDCG@10."""
    ranking = ["x"] * 10 + ["a"]
    assert ndcg_at_k(None, {"a": 3}, ranking, 10) == 0.0


def test_unjudged_documents_count_as_zero_gain_not_as_missing():
    assert 0.0 < ndcg_at_k(None, {"a": 3}, ["x", "a"], 10) < 1.0


def test_empty_judgements_raise_rather_than_return_a_meaningless_one():
    with pytest.raises(ValueError):
        ndcg_at_k(None, {}, ["a"], 10)
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/test_ndcg_harness.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'tools'`.

- [ ] **Step 3: Make `tools` importable**

```bash
touch tools/__init__.py
```

- [ ] **Step 4: Implement**

Create `tools/eval_ndcg.py`:

```python
"""nDCG@10 over a judged set. Run: uv run python tools/eval_ndcg.py

Phase 1's exit criterion. Ranking changes must move this number, or per spec 7
they are not changes worth making. The judged set below is a SEED, not a
benchmark -- replace it with real judgements before quoting a score anywhere.
"""

import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))

from csearch.index.solr import SolrAdapter  # noqa: E402
from csearch.model.plan import LexicalStrategy, RetrievalPlan  # noqa: E402

COLLECTION = "catalog_test_v1"
SOLR_URL = "http://localhost:8983/solr"

# query -> {doc_id: graded relevance}. 3 = perfect, 2 = good, 1 = marginal.
JUDGEMENTS: dict[str, dict[str, int]] = {
    "running shoe": {"acme!US!S1": 3, "acme!US!S2": 1},
    "headphones": {"acme!US!S3": 3},
}


def dcg(gains: list[float]) -> float:
    """Discounted cumulative gain. Rank i (0-based) is discounted by log2(i + 2)."""
    return sum(g / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at_k(_unused, judged: dict[str, int], ranking: list[str], k: int) -> float:
    """nDCG@k for one query.

    `judged` maps doc_id to graded relevance; `ranking` is the returned doc_ids
    in order. Retrieved documents with no judgement score zero gain -- they are
    unjudged, not irrelevant, and this harness cannot tell the difference. Say
    so when quoting the number.
    """
    if not judged:
        raise ValueError("no judgements for this query; nDCG is undefined, not 1.0")
    gains = [float(judged.get(doc_id, 0)) for doc_id in ranking[:k]]
    ideal = sorted((float(v) for v in judged.values()), reverse=True)[:k]
    best = dcg(ideal)
    return dcg(gains) / best if best else 0.0


def main() -> int:
    adapter = SolrAdapter(SOLR_URL)
    scores = []
    for query, judged in JUDGEMENTS.items():
        plan = RetrievalPlan(
            strategies=[LexicalStrategy(fields={"title_en": 3.0}, query=query)],
            rows=10,
        )
        ranking = [h.doc_id for h in adapter.query(plan, COLLECTION).hits]
        score = ndcg_at_k(None, judged, ranking, 10)
        scores.append(score)
        print(f"  {query:20}  nDCG@10={score:.3f}  returned={len(ranking)}")
    if scores:
        print(f"\n  MEAN nDCG@10 = {sum(scores) / len(scores):.3f}")
    print("\nNOTE: seed judgements only. Unjudged hits count as zero gain.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 5: Run to verify it passes**

```bash
uv run pytest tests/test_ndcg_harness.py -v
```
Expected: `8 passed`.

- [ ] **Step 6: Record the merchandising gap**

`CPD.Merchandising` (`badges`, `manual_boost`, `pinned_for_queries`, `buried_for_queries`,
`exclude_from_search`) is modelled but the mapper never writes it and the schema has no fields for
it — spec §5 calls it dead data. Phase 1b does not fix this. Append one line to the "Follow-on"
section of this plan file recording that it blocks Phase 2 Task 1, so it is tracked rather than
rediscovered.

- [ ] **Step 7: Commit**

```bash
git add tools/eval_ndcg.py tools/__init__.py tests/test_ndcg_harness.py docs/superpowers/plans/
git commit -m "tools: tested nDCG@10 harness; Phase 1 exit criterion"
```

---

## Task 7: Full verification

**Files:** none

- [ ] **Step 1: Run everything**

```bash
./ops/bin/start-dev.sh
uv run pytest -v
uv run ruff check .
```
Expected: all pass, `All checks passed!`

- [ ] **Step 2: Confirm the layering guard still holds**

```bash
uv run pytest tests/test_layering.py -v
```
Expected: pass. If it fails, `mm` or `sort` syntax has leaked out of `index/` — fix the leak, do
not relax the guard.

- [ ] **Step 3: Run the ranking harness end to end**

```bash
uv run python tools/eval_ndcg.py
```
Record the mean nDCG@10 in §3.6 of `docs/superpowers/specs/2026-08-12-query-features-design.md`
under a "Parity baseline" subsection, stating plainly that the judged set is seed data.

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|---|---|
| §4 Phase 1 — match modes via `mm` | 1, 2 |
| §4 Phase 1 — MatchAllPartial two-pass fallback | 5 |
| §4 Phase 1 — configurable sort-clause mechanism (Nterms, Exact, Static) | 3, 4 |
| §4 Phase 1 — judged set to measure parity; nDCG@10 exit criterion | 6, 7 |
| §5 `RetrievalPlan` gains `match_mode` | 1 |
| §5 `RetrievalPlan` gains `sort_stack` | 3 |
| §7 "the sort/rerank conflict gets a regression test" | 4 |
| §5 `elevate_ids` / `exclude_ids` / `boosts` | **Deferred — Phase 2, they need the rule store** |
| §5 merchandising fields are dead data | **Recorded in Task 6 Step 6, fixed in Phase 2** |
| §4 Phase 2/3/4 | **Out of scope, stated above** |

**Type consistency:** `MatchMode` (Task 1) is used by `RetrievalPlan` (Task 1), `_MM` (Task 2) and
`QueryContext.input` (Task 5). `SortClause` (Task 3) is consumed by `_SORT_FIELD` (Task 4).
`_params_for` is introduced in Task 2 and extended in Task 4, and is what Task 4's refusal test
calls. `dcg`/`ndcg_at_k` (Task 6) match the names imported by `tests/test_ndcg_harness.py`.

**Verified before execution:** the model field is `signals.rating_bayesian` and the mapper writes it
to `rating_bayes_f` (`mapping.py:70-71`) — the names differ, and Task 4's test uses the model name.
`Hit`/`ResultSet` are defined in `csearch.model.plan` and merely re-exported by
`csearch.index.adapter`, so Task 5's fake adapter imports them from `model.plan`.

---

## Follow-on

- **Phase 2** — rule store, two-stage condition engine, pin/bury/redirect/filter injection, managed
  synonyms, and application-layer fusion (which is what finally makes sort + vector coexist).
- `nterms_i` is mapped in Task 4 but never populated; the Nterms module stays inert until the
  indexer writes a term count. Track it with Phase 2's mapper work.
- **Blocks Phase 2 Task 1:** `CPD.Merchandising` is modelled but unmapped and unindexed — pins and
  buries cannot be indexed until `cpd_to_solr_doc` and the schema both carry those fields.
