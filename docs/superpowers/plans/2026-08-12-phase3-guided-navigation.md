# Phase 3 — Guided Navigation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Endeca-style guided navigation — a refinement list that hides what cannot help, reveals dimensions only when they become useful, and orders values by something better than alphabet — plus Solr 10 scalar quantization on the vector field.

**Architecture:** A new `src/csearch/nav/` module turns raw facet counts into a *refinement list*. It is pure computation over counts: no Solr, no Postgres, no I/O. Navigation state is expressed as filters already on the plan, so Phase 2's `filter_active` condition already lets rules fire on it — no second mechanism.

**Tech Stack:** Python 3.12, pydantic v2, Solr 10 (`knn_384` + scalar quantization), pytest against live Solr.

---

## Scope

**In:** implicit selection, precedence rules, dynamic refinement ranking, rules triggering on
navigation state, scalar quantization.

**Out, deliberately:** cross-lingual ES→EN is Phase 3's differentiator column but was **already
delivered in Phase 1a** and proven by `test_spanish_query_retrieves_english_product_through_solr` —
it is not rebuilt here. Zones, styles, spell/DYM, dimension search index, voice, image search and
LTR are Phase 4.

---

## File Structure

```
src/csearch/nav/
├── __init__.py
├── model.py      # Refinement, RefinementValue, PrecedenceRule - pure data
└── engine.py     # implicit selection, precedence gating, value ranking
src/csearch/query/stages/navigate.py   # turns facet counts into ctx.output.layout refinements
tests/nav/{__init__,test_model,test_engine}.py
tests/query/test_navigate_stage.py
```

**Boundary rule:** `nav/` may import `model/` only. Add it to `tests/test_layering.py`'s
`FORBIDDEN` map with no exemptions — unlike `rules/`, nothing in `nav/` has any reason to touch a
datastore.

---

## Task 1: Navigation model

**Files:** Create `src/csearch/nav/__init__.py`, `src/csearch/nav/model.py`; modify `tests/test_layering.py`; Test: `tests/nav/test_model.py`

- [ ] **Step 1: Write the failing test**

Create `tests/nav/__init__.py` (empty) and `tests/nav/test_model.py`:

```python
import pytest
from pydantic import ValidationError

from csearch.nav.model import PrecedenceRule, Refinement, RefinementValue


def test_refinement_carries_ordered_values():
    r = Refinement(
        dimension="brand_exact",
        values=[RefinementValue(value="Nike", count=3), RefinementValue(value="Asics", count=1)],
    )
    assert [v.value for v in r.values] == ["Nike", "Asics"]
    assert r.implicitly_selected is False


def test_a_refinement_value_cannot_have_a_negative_count():
    with pytest.raises(ValidationError):
        RefinementValue(value="Nike", count=-1)


def test_precedence_rule_names_a_trigger_and_a_revealed_dimension():
    rule = PrecedenceRule(when_selected="primary_category", reveal="size_exact")
    assert rule.when_selected == "primary_category"


def test_a_precedence_rule_cannot_reveal_its_own_trigger():
    """A dimension that unlocks itself can never be reached."""
    with pytest.raises(ValidationError):
        PrecedenceRule(when_selected="brand_exact", reveal="brand_exact")
```

- [ ] **Step 2: Run to verify it fails**

```bash
mkdir -p tests/nav && touch tests/nav/__init__.py
uv run pytest tests/nav/test_model.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.nav'`

- [ ] **Step 3: Implement**

Create `src/csearch/nav/__init__.py` (EMPTY) and `src/csearch/nav/model.py`:

```python
from pydantic import BaseModel, Field, model_validator


class RefinementValue(BaseModel):
    value: str
    count: int = Field(ge=0)


class Refinement(BaseModel):
    """One navigable dimension and the values still available within it."""

    dimension: str
    values: list[RefinementValue] = Field(default_factory=list)
    implicitly_selected: bool = False


class PrecedenceRule(BaseModel):
    """Reveal `reveal` only once `when_selected` has been narrowed.

    Endeca's answer to refinement overload: do not show Shoe Size until the
    shopper is actually looking at shoes.
    """

    when_selected: str
    reveal: str

    @model_validator(mode="after")
    def _no_self_reveal(self) -> "PrecedenceRule":
        if self.when_selected == self.reveal:
            raise ValueError(
                f"{self.reveal!r} would gate itself and could never be reached"
            )
        return self
```

- [ ] **Step 4: Extend the layering guard**

In `tests/test_layering.py`, add to `FORBIDDEN`:

```python
    "nav": ("csearch.index", "csearch.fragments", "csearch.query", "sqlalchemy", "httpx"),
```

Add no `EXEMPT` entries — nav is pure computation.

- [ ] **Step 5: Run to verify both pass**

```bash
uv run pytest tests/nav/test_model.py tests/test_layering.py -v
```
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add src/csearch/nav tests/nav tests/test_layering.py
git commit -m "feat(nav): refinement and precedence model"
```

---

## Task 2: Implicit selection and precedence

**Files:** Create `src/csearch/nav/engine.py`; Test: `tests/nav/test_engine.py`

**Implicit selection:** if every matching document shares one value of a dimension, that dimension
cannot narrow anything. Endeca marks it selected and stops offering it. Showing it is worse than
useless — it is a click that provably changes nothing.

- [ ] **Step 1: Write the failing test**

Create `tests/nav/test_engine.py`:

```python
from csearch.nav.engine import NavigationEngine
from csearch.nav.model import PrecedenceRule


def test_a_single_value_dimension_is_implicitly_selected():
    """Every document is Nike, so 'brand' is a click that changes nothing."""
    facets = {"brand_exact": {"Nike": 5}}
    refs = NavigationEngine().refine(facets, total=5)
    assert refs[0].implicitly_selected is True


def test_a_multi_value_dimension_is_not_implicitly_selected():
    facets = {"brand_exact": {"Nike": 3, "Asics": 2}}
    assert NavigationEngine().refine(facets, total=5)[0].implicitly_selected is False


def test_a_value_matching_every_document_is_implicit_even_beside_others():
    """A value with count == total cannot narrow, whatever else is listed."""
    facets = {"availability_s": {"in_stock": 5}, "brand_exact": {"Nike": 3, "Asics": 2}}
    refs = {r.dimension: r for r in NavigationEngine().refine(facets, total=5)}
    assert refs["availability_s"].implicitly_selected is True
    assert refs["brand_exact"].implicitly_selected is False


def test_values_are_ranked_by_count_descending():
    """Dynamic refinement ranking: the most useful narrowing goes first."""
    facets = {"brand_exact": {"Asics": 1, "Nike": 9, "Puma": 5}}
    refs = NavigationEngine().refine(facets, total=15)
    assert [v.value for v in refs[0].values] == ["Nike", "Puma", "Asics"]


def test_equal_counts_fall_back_to_alphabetical_for_stability():
    """Two values with the same count must not swap order between requests."""
    facets = {"brand_exact": {"Zeta": 3, "Alpha": 3}}
    refs = NavigationEngine().refine(facets, total=6)
    assert [v.value for v in refs[0].values] == ["Alpha", "Zeta"]


def test_zero_count_values_are_dropped():
    """A refinement leading to no results is a dead end."""
    facets = {"brand_exact": {"Nike": 3, "Gone": 0}}
    refs = NavigationEngine().refine(facets, total=3)
    assert [v.value for v in refs[0].values] == ["Nike"]


def test_a_gated_dimension_is_hidden_until_its_trigger_is_selected():
    engine = NavigationEngine(
        precedence=[PrecedenceRule(when_selected="primary_category", reveal="size_exact")]
    )
    facets = {"size_exact": {"9": 2, "10": 1}, "brand_exact": {"Nike": 3}}
    shown = [r.dimension for r in engine.refine(facets, total=3, selected=[])]
    assert "size_exact" not in shown
    assert "brand_exact" in shown


def test_a_gated_dimension_appears_once_its_trigger_is_selected():
    engine = NavigationEngine(
        precedence=[PrecedenceRule(when_selected="primary_category", reveal="size_exact")]
    )
    facets = {"size_exact": {"9": 2, "10": 1}}
    shown = [
        r.dimension
        for r in engine.refine(facets, total=3, selected=["primary_category"])
    ]
    assert "size_exact" in shown


def test_an_ungated_dimension_is_always_shown():
    engine = NavigationEngine(
        precedence=[PrecedenceRule(when_selected="primary_category", reveal="size_exact")]
    )
    refs = engine.refine({"brand_exact": {"Nike": 3}}, total=3, selected=[])
    assert [r.dimension for r in refs] == ["brand_exact"]


def test_dimensions_come_back_in_a_stable_order():
    facets = {"z_dim": {"a": 1}, "a_dim": {"b": 1}}
    refs = NavigationEngine().refine(facets, total=2)
    assert [r.dimension for r in refs] == ["a_dim", "z_dim"]
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/nav/test_engine.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.nav.engine'`

- [ ] **Step 3: Implement**

Create `src/csearch/nav/engine.py`:

```python
from csearch.nav.model import PrecedenceRule, Refinement, RefinementValue


class NavigationEngine:
    """Turns raw facet counts into a refinement list a shopper can act on.

    Pure computation over counts -- no I/O, no engine, no store. That is what
    lets navigation policy be tested exhaustively without a running Solr.
    """

    def __init__(self, precedence: list[PrecedenceRule] | None = None) -> None:
        self._precedence = precedence or []

    def _is_gated(self, dimension: str, selected: list[str]) -> bool:
        """Gated when SOME rule reveals it and NO revealing trigger is selected."""
        triggers = [r.when_selected for r in self._precedence if r.reveal == dimension]
        return bool(triggers) and not any(t in selected for t in triggers)

    def refine(
        self,
        facets: dict[str, dict[str, int]],
        total: int,
        selected: list[str] | None = None,
    ) -> list[Refinement]:
        selected = selected or []
        out: list[Refinement] = []

        # Dimensions sorted by name, values by count then name. Both tie-breaks
        # exist so the refinement panel does not reshuffle between identical
        # requests -- a moving target is worse than a bad order.
        for dimension in sorted(facets):
            if self._is_gated(dimension, selected):
                continue

            counts = facets[dimension]
            values = [
                RefinementValue(value=v, count=c)
                for v, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
                # A refinement leading to zero results is a dead end, not a choice.
                if c > 0
            ]

            # Implicit selection: this dimension cannot narrow anything, either
            # because one value covers every document or because only one value
            # survives at all.
            implicit = bool(values) and (
                len(values) == 1 or any(v.count == total for v in values)
            )
            out.append(
                Refinement(
                    dimension=dimension, values=values, implicitly_selected=implicit
                )
            )
        return out
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/nav/test_engine.py -v
```
Expected: `10 passed`

- [ ] **Step 5: Commit**

```bash
git add src/csearch/nav/engine.py tests/nav/test_engine.py
git commit -m "feat(nav): implicit selection, precedence gating, count ranking"
```

---

## Task 3: Navigate stage

**Files:** Create `src/csearch/query/stages/navigate.py`; Test: `tests/query/test_navigate_stage.py`

Runs **after** retrieve (it needs counts) and **before** present (which builds the layout).

- [ ] **Step 1: Write the failing test**

Create `tests/query/test_navigate_stage.py`:

```python
from csearch.model.context import QueryContext
from csearch.model.plan import Filter, ResultSet, RetrievalPlan
from csearch.nav.model import PrecedenceRule
from csearch.query.stages.navigate import NavigateStage


def _ctx(facets: dict, total: int, filters: list[Filter] | None = None) -> QueryContext:
    ctx = QueryContext.new(raw="shoes", tenant_id="acme", site_id="US", locale="en-US")
    ctx.plan = RetrievalPlan(filters=filters or [])
    ctx.output.results = ResultSet(hits=[], total=total, facets=facets)
    return ctx


def test_stage_writes_refinements_onto_the_context():
    ctx = NavigateStage().run(_ctx({"brand_exact": {"Nike": 3, "Asics": 1}}, total=4))
    assert [r.dimension for r in ctx.output.refinements] == ["brand_exact"]


def test_stage_marks_an_implicit_dimension():
    ctx = NavigateStage().run(_ctx({"brand_exact": {"Nike": 4}}, total=4))
    assert ctx.output.refinements[0].implicitly_selected is True


def test_active_filters_count_as_selected_for_precedence():
    """Navigation state IS the filter list. There is no second mechanism."""
    stage = NavigateStage(
        precedence=[PrecedenceRule(when_selected="primary_category", reveal="size_exact")]
    )
    facets = {"size_exact": {"9": 2}}
    hidden = stage.run(_ctx(facets, total=2)).output.refinements
    assert [r.dimension for r in hidden] == []

    shown = stage.run(
        _ctx(facets, total=2, filters=[Filter(field="primary_category", eq="shoes")])
    ).output.refinements
    assert [r.dimension for r in shown] == ["size_exact"]


def test_stage_is_a_no_op_without_results():
    """A failed retrieve must not make this stage explode and hide the error."""
    ctx = QueryContext.new(raw="x", tenant_id="acme", site_id="US", locale="en-US")
    assert NavigateStage().run(ctx).output.refinements == []
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/query/test_navigate_stage.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.query.stages.navigate'`

- [ ] **Step 3: Add `refinements` to the output model**

In `src/csearch/model/context.py`, add to `QueryOutput`:

```python
    refinements: list[Refinement] = Field(default_factory=list)
```

and import it: `from csearch.nav.model import Refinement`.

**Check the layering guard first.** `model/` currently forbids `csearch.index`, `csearch.fragments`,
`csearch.query` and `csearch.enrich` — `csearch.nav` is not forbidden, so this import is legal
today. If a later change adds `csearch.nav` to `model`'s forbidden list, move `Refinement` into
`model/` instead of exempting it.

- [ ] **Step 4: Implement**

Create `src/csearch/query/stages/navigate.py`:

```python
from csearch.model.context import QueryContext
from csearch.nav.engine import NavigationEngine
from csearch.nav.model import PrecedenceRule


class NavigateStage:
    """Turns facet counts into refinements. Runs AFTER retrieve, BEFORE present.

    Navigation state is read from the plan's filters rather than from a separate
    "selected dimensions" field. One source of truth means a rule using
    `filter_active` and a precedence rule can never disagree about what the
    shopper has selected.
    """

    name = "navigate"

    def __init__(self, precedence: list[PrecedenceRule] | None = None) -> None:
        self._engine = NavigationEngine(precedence)

    def run(self, ctx: QueryContext) -> QueryContext:
        results = ctx.output.results
        if results is None:
            return ctx
        selected = [f.field for f in ctx.plan.filters] if ctx.plan else []
        ctx.output.refinements = self._engine.refine(
            results.facets, total=results.total, selected=selected
        )
        return ctx
```

- [ ] **Step 5: Run to verify it passes**

```bash
uv run pytest tests/query/ -v
```
Expected: all pass.

- [ ] **Step 6: Surface refinements in the layout**

In `src/csearch/query/stages/present.py`, add a refinements slot so the navigation actually reaches
the client:

```python
        if ctx.output.refinements:
            ctx.output.layout.append(
                {
                    "slot": "refinements",
                    "type": "guided_navigation",
                    # Implicit dimensions are returned but flagged: the client can
                    # show them as breadcrumbs, and hiding them here would make
                    # them impossible to explain.
                    "refinements": [r.model_dump() for r in ctx.output.refinements],
                }
            )
```

- [ ] **Step 7: Commit**

```bash
git add src/csearch/query/stages/navigate.py src/csearch/query/stages/present.py src/csearch/model/context.py tests/query/test_navigate_stage.py
git commit -m "feat(query): navigate stage emits guided-navigation refinements"
```

---

## Task 4: Rules trigger on navigation state

**Files:** Test only — `tests/rules/test_engine.py`

Phase 2 already built `Condition(kind="filter_active", field=...)`, and Task 3 defines navigation
state as the filter list. This task **proves the two agree** rather than building a second
mechanism — if it needed new code, that would be the finding.

- [ ] **Step 1: Write the test**

Append to `tests/rules/test_engine.py`:

```python
def test_a_rule_fires_on_navigation_state():
    """Navigation state is the filter list, so filter_active IS the nav trigger.
    If this needed new machinery, we would have built two sources of truth."""
    from csearch.model.plan import Filter

    rule = _rule(
        "boots-banner",
        Condition(kind="filter_active", field="primary_category"),
        Effect(kind="pin", doc_ids=["BOOT"]),
    )
    ctx = _ctx()
    assert RuleEngine([rule]).match(ctx) == [], "fires with no filter selected"

    ctx.plan.filters.append(Filter(field="primary_category", eq="boots"))
    assert RuleEngine([rule]).match(ctx) == [rule]
```

- [ ] **Step 2: Run it**

```bash
uv run pytest tests/rules/test_engine.py -v
```
Expected: pass with **no new source code**. If it fails, report why before changing anything.

- [ ] **Step 3: Commit**

```bash
git add tests/rules/test_engine.py
git commit -m "test(rules): navigation state triggers rules via filter_active"
```

---

## Task 5: Scalar quantization on the vector field

**Files:** Modify `ops/solr/configsets/catalog/conf/managed-schema.xml`; Test: `tests/index/test_solr_adapter.py`

Solr 10 can store `knn` vectors as int8 instead of float32 — roughly a 4x cut in vector memory, at
some recall cost. The cost is the point: it must be **measured**, not assumed.

- [ ] **Step 1: Record the baseline before changing anything**

```bash
uv run python tools/eval_crosslingual.py
```
Write the Recall@1 and MRR down. Without a before, an after means nothing.

- [ ] **Step 2: Change the field type**

In `managed-schema.xml`, find the `knn_384` fieldType and add the quantization codec attribute:

```xml
  <fieldType name="knn_384" class="solr.DenseVectorField" vectorDimension="384"
             similarityFunction="cosine" knnAlgorithm="hnsw"
             vectorEncoding="FLOAT32" hnswMaxConnections="16" hnswBeamWidth="100"/>
```

Read the existing definition first and change **only** what is needed. In Solr 10 the quantized
variant is selected with `knnAlgorithm="hnsw"` plus a codec format supporting scalar quantization;
if the attribute this Solr build accepts differs from the above, use what the build accepts and
record the exact attribute in the spec. **Do not write a double hyphen inside an XML comment.**

- [ ] **Step 3: Push and verify it landed**

```bash
./ops/bin/push-solr-config.sh text_vector
```
Expected: ends with `OK`.

- [ ] **Step 4: Reindex and re-measure**

Quantization applies at write time, so existing vectors keep their old encoding.

```bash
uv run pytest tests/enrich/test_enrich_end_to_end.py -v
uv run python tools/eval_crosslingual.py
```

- [ ] **Step 5: Record the result honestly**

Append a "Scalar quantization" subsection to §3 of the spec with **both** numbers and the delta. If
recall drops more than the memory saving justifies, say so and revert — a 4x memory win that loses
the cross-lingual match is not a win. If this Solr build does not support the attribute, report
**BLOCKED** with the actual error rather than silently leaving FLOAT32 in place and calling the
task done.

- [ ] **Step 6: Commit**

```bash
git add ops/solr/configsets/catalog/conf/managed-schema.xml docs/superpowers/specs/
git commit -m "ops(solr): scalar quantization on the vector field, with measured recall"
```

---

## Task 6: Full verification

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
`nav/` must have no exemptions. If one seems necessary, the design is wrong.

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|---|---|
| §4 Phase 3 — implicit selection | 2, 3 |
| §4 Phase 3 — precedence rules | 1, 2, 3 |
| §4 Phase 3 — dynamic refinement ranking | 2 |
| §4 Phase 3 — rules triggering on navigation state | 4 |
| §4 Phase 3 — Solr 10 scalar quantization | 5 |
| §4 Phase 3 — cross-lingual ES→EN | **Already delivered in Phase 1a; not rebuilt** |
| §5 new module `src/csearch/nav/` | 1, 2 |
| §4 Phase 4 | **Out of scope** |

**Type consistency:** `Refinement`/`RefinementValue`/`PrecedenceRule` (Task 1) are produced by
`NavigationEngine.refine` (Task 2), consumed by `NavigateStage` (Task 3) and stored on
`QueryOutput.refinements` (Task 3). `NavigationEngine(precedence=...)` and
`NavigateStage(precedence=...)` take the same list type.

**Known risks:**
- Task 5's exact quantization attribute varies across Solr 10 builds. The plan says to report
  BLOCKED rather than guess, because silently leaving FLOAT32 would look identical to success.
- Task 3 imports `csearch.nav` into `model/`. That is legal under the current guard but couples
  the context model to nav; if it becomes awkward, move `Refinement` into `model/`.

---

## Follow-on

- **Phase 4** — zones, styles, rule priority composition, spell/DYM, dimension search index.
- **Cannot be built here, and should not be faked:** LTR needs real click traffic (spec says so
  explicitly), voice needs ASR, image search needs an image embedding model plus real product
  images. `image_vector` already exists in the schema, so image search is wiring plus a model —
  not new architecture.
