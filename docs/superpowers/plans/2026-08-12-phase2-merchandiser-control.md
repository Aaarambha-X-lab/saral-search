# Phase 2 — Merchandiser Control and Application-Layer Fusion

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A merchandiser can pin, bury, redirect and filter through a rule store, see the effect in the response, and see *which rule did it* in `diag` — and hybrid ranking finally works because fusion moves into the application layer, where a sort stack and a vector can coexist.

**Architecture:** A rule is a `(QueryContext) -> QueryContext` transformation of `ctx.plan` — the same shape every pipeline stage already has. Rules therefore live in `src/csearch/rules/`, know nothing about Solr, and survive an engine swap. The condition engine is two-stage: cheap declarative matching first, effects applied only to the rules that matched.

**Tech Stack:** Python 3.12, pydantic v2, SQLAlchemy 2 + Postgres (JSONB), Solr 10 `QueryElevationComponent`, pytest against live Postgres + Solr.

---

## Why fusion is in this phase

Spec §3.5 measured that `rq={!rerank}` silently discards `sort`. Phase 1b made that a hard
refusal (`SortRerankConflictError`) — correct, but it means **the sort stack and semantic ranking
cannot be used together at all today.** Application-layer fusion is what lifts that restriction:
run the lexical branch (carrying the sort stack, owning the facets) and the vector branch
separately, merge in the query service. Task 8 removes the refusal only once fusion replaces it.

---

## Scope

**In:** rule store, condition engine, pin/bury/filter-injection/redirect, the merchandising fields
the mapper never wrote, `elevate_ids`/`exclude_ids`/`boosts` on the plan, and RRF vs weighted
fusion measured against each other.

**Out, deliberately:** managed synonyms/thesaurus (needs an analysis-chain decision of its own),
implicit selection and precedence (Phase 3), zones/styles/rule-priority (Phase 4). Rule *priority*
is spec §8 open question 4 — Task 4 picks first-match-wins and says so; do not invent composition.

---

## File Structure

```
src/csearch/rules/
├── __init__.py
├── model.py          # Rule, Condition, Effect - pydantic, no engine, no SQL
├── store.py          # RuleStore over Postgres, mirrors FragmentStore's shape
├── engine.py         # two-stage: match(ctx) -> [Rule], apply(ctx, rules) -> ctx
└── schema.py         # SQLAlchemy table
src/csearch/query/stages/rules.py    # the pipeline stage
src/csearch/query/fusion.py          # RRF and weighted merge over two ResultSets
tests/rules/{__init__,test_model,test_store,test_engine}.py
tests/query/test_rules_stage.py
tests/query/test_fusion.py
```

**Boundary rule:** `rules/` may import `model/` only — never `index/`, never `query/`. Task 1
adds it to `tests/test_layering.py`'s `FORBIDDEN` map. This is what makes rules engine-agnostic,
which is the entire argument against Querqy in spec §6.

---

## Task 1: Rule model and the layering boundary

**Files:** Create `src/csearch/rules/__init__.py`, `src/csearch/rules/model.py`; modify `tests/test_layering.py`; Test: `tests/rules/test_model.py`

- [ ] **Step 1: Write the failing test**

Create `tests/rules/__init__.py` (empty) and `tests/rules/test_model.py`:

```python
import pytest
from pydantic import ValidationError

from csearch.rules.model import Condition, Effect, Rule


def test_a_rule_carries_conditions_and_effects():
    rule = Rule(
        rule_id="pin-shoes",
        tenant_id="acme",
        conditions=[Condition(kind="query_is", value="shoes")],
        effects=[Effect(kind="pin", doc_ids=["acme!US!S1"])],
    )
    assert rule.enabled is True
    assert rule.effects[0].kind == "pin"


def test_pin_requires_doc_ids():
    """A pin with nothing to pin is a merchandiser mistake, not a no-op."""
    with pytest.raises(ValidationError):
        Effect(kind="pin")


def test_redirect_requires_a_target():
    with pytest.raises(ValidationError):
        Effect(kind="redirect")


def test_filter_effect_requires_field_and_value():
    with pytest.raises(ValidationError):
        Effect(kind="filter", field="brand_exact")


def test_unknown_condition_kind_is_rejected():
    with pytest.raises(ValidationError):
        Condition(kind="phase_of_moon", value="waxing")
```

- [ ] **Step 2: Run to verify it fails**

```bash
mkdir -p tests/rules && touch tests/rules/__init__.py
uv run pytest tests/rules/test_model.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.rules'`

- [ ] **Step 3: Implement**

Create `src/csearch/rules/__init__.py` (EMPTY) and `src/csearch/rules/model.py`:

```python
from typing import Literal

from pydantic import BaseModel, Field, model_validator

ConditionKind = Literal["query_is", "query_contains", "filter_active", "always"]
EffectKind = Literal["pin", "bury", "filter", "redirect", "boost"]


class Condition(BaseModel):
    """Declarative and cheap to evaluate. Stage one of the engine only ever
    reads these -- no effect is applied while matching, so a rule that matches
    is never half-applied."""

    kind: ConditionKind
    value: str | None = None
    field: str | None = None


class Effect(BaseModel):
    """What a matched rule does to the plan. Every effect validates its own
    required arguments: an effect that silently does nothing is worse than an
    error, because the merchandiser sees no pin and no reason."""

    kind: EffectKind
    doc_ids: list[str] = Field(default_factory=list)
    field: str | None = None
    value: str | None = None
    target: str | None = None
    factor: float = 1.0

    @model_validator(mode="after")
    def _required_arguments(self) -> "Effect":
        if self.kind in ("pin", "bury") and not self.doc_ids:
            raise ValueError(f"a {self.kind!r} effect requires doc_ids")
        if self.kind == "redirect" and not self.target:
            raise ValueError("a 'redirect' effect requires a target")
        if self.kind == "filter" and not (self.field and self.value):
            raise ValueError("a 'filter' effect requires both field and value")
        if self.kind == "boost" and not self.field:
            raise ValueError("a 'boost' effect requires a field")
        return self


class Rule(BaseModel):
    rule_id: str
    tenant_id: str
    conditions: list[Condition] = Field(default_factory=list)
    effects: list[Effect] = Field(default_factory=list)
    priority: int = 100
    enabled: bool = True
```

- [ ] **Step 4: Extend the layering guard**

In `tests/test_layering.py`, add to the `FORBIDDEN` dict:

```python
    "rules": ("csearch.index", "csearch.query", "sqlalchemy", "httpx"),
```

Note `rules/store.py` legitimately imports sqlalchemy, so exclude it the way the map already
handles `fragments`. Read the existing file and follow whatever mechanism it uses; if it forbids
per-package rather than per-module, put the table in `rules/schema.py` and the guard entry on
`rules.model` and `rules.engine` only.

- [ ] **Step 5: Run to verify both pass**

```bash
uv run pytest tests/rules/test_model.py tests/test_layering.py -v
```
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add src/csearch/rules tests/rules tests/test_layering.py
git commit -m "feat(rules): rule model with self-validating effects"
```

---

## Task 2: Rule store

**Files:** Create `src/csearch/rules/schema.py`, `src/csearch/rules/store.py`; Test: `tests/rules/test_store.py`

Mirrors `FragmentStore`: one table, JSONB payload, engine passed in, each call its own transaction.

- [ ] **Step 1: Write the failing test**

Create `tests/rules/test_store.py`:

```python
import pytest

from csearch.rules.model import Condition, Effect, Rule
from csearch.rules.store import RuleStore

pytestmark = pytest.mark.live


def _rule(rule_id: str, query: str = "shoes", priority: int = 100) -> Rule:
    return Rule(
        rule_id=rule_id,
        tenant_id="acme",
        conditions=[Condition(kind="query_is", value=query)],
        effects=[Effect(kind="pin", doc_ids=["acme!US!S1"])],
        priority=priority,
    )


def test_put_then_get_round_trips(db):
    store = RuleStore(db)
    store.put(_rule("pin-shoes"))
    loaded = store.get("acme", "pin-shoes")
    assert loaded.effects[0].doc_ids == ["acme!US!S1"]


def test_put_is_an_upsert(db):
    store = RuleStore(db)
    store.put(_rule("pin-shoes"))
    store.put(_rule("pin-shoes", query="boots"))
    assert store.get("acme", "pin-shoes").conditions[0].value == "boots"


def test_list_returns_enabled_rules_in_priority_order(db):
    store = RuleStore(db)
    store.put(_rule("low", priority=200))
    store.put(_rule("high", priority=10))
    assert [r.rule_id for r in store.list_active("acme")] == ["high", "low"]


def test_disabled_rules_are_not_listed(db):
    store = RuleStore(db)
    r = _rule("off")
    r.enabled = False
    store.put(r)
    assert store.list_active("acme") == []


def test_rules_are_tenant_scoped(db):
    """A pin for acme must never reach another tenant's results."""
    store = RuleStore(db)
    store.put(_rule("pin-shoes"))
    assert store.list_active("other") == []


def test_get_returns_none_for_an_unknown_rule(db):
    assert RuleStore(db).get("acme", "nope") is None
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/rules/test_store.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.rules.store'`

- [ ] **Step 3: Implement the table**

Create `src/csearch/rules/schema.py`:

```python
from sqlalchemy import Boolean, Column, DateTime, Integer, MetaData, String, Table, func
from sqlalchemy.dialects.postgresql import JSONB

from csearch.fragments.schema import metadata

rules = Table(
    "rules",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("rule_id", String, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("priority", Integer, nullable=False, default=100),
    Column("enabled", Boolean, nullable=False, default=True),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

__all__ = ["MetaData", "metadata", "rules"]
```

**Reusing `fragments.schema.metadata` is deliberate** — the `db` fixture calls
`metadata.create_all`, so a second MetaData would leave `rules` uncreated and every test would
fail on a missing table.

- [ ] **Step 4: Implement the store**

Create `src/csearch/rules/store.py`:

```python
from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.rules.model import Rule
from csearch.rules.schema import rules


class RuleStore:
    """Merchandiser rules. Postgres is the source of truth; nothing is cached
    here, because a merchandiser expects a pin to take effect on the next query,
    not on the next deploy."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def put(self, rule: Rule) -> None:
        stmt = (
            insert(rules)
            .values(
                tenant_id=rule.tenant_id,
                rule_id=rule.rule_id,
                payload=rule.model_dump(mode="json"),
                priority=rule.priority,
                enabled=rule.enabled,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "rule_id"],
                set_={
                    "payload": rule.model_dump(mode="json"),
                    "priority": rule.priority,
                    "enabled": rule.enabled,
                },
            )
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def get(self, tenant_id: str, rule_id: str) -> Rule | None:
        stmt = select(rules.c.payload).where(
            rules.c.tenant_id == tenant_id, rules.c.rule_id == rule_id
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).first()
        return Rule.model_validate(row[0]) if row else None

    def list_active(self, tenant_id: str) -> list[Rule]:
        """Enabled rules, lowest priority number first. Ordering is the store's
        job so the engine never has to re-sort and never disagrees with itself."""
        stmt = (
            select(rules.c.payload)
            .where(rules.c.tenant_id == tenant_id, rules.c.enabled.is_(True))
            .order_by(rules.c.priority, rules.c.rule_id)
        )
        with self._engine.connect() as conn:
            return [Rule.model_validate(r[0]) for r in conn.execute(stmt)]
```

- [ ] **Step 5: Run to verify it passes**

```bash
./ops/bin/start-dev.sh
uv run pytest tests/rules/test_store.py -v
```
Expected: `6 passed`

- [ ] **Step 6: Commit**

```bash
git add src/csearch/rules/schema.py src/csearch/rules/store.py tests/rules/test_store.py
git commit -m "feat(rules): Postgres rule store, tenant-scoped and priority-ordered"
```

---

## Task 3: Plan surface for merchandising

**Files:** Modify `src/csearch/model/plan.py`; Test: `tests/model/test_plan.py`

Spec §5 names these exactly. They are plan *intent*; the adapter turns them into Solr syntax.

- [ ] **Step 1: Write the failing test**

Append to `tests/model/test_plan.py`:

```python
def test_plan_carries_merchandising_intent():
    from csearch.model.plan import Boost, RetrievalPlan

    plan = RetrievalPlan(
        elevate_ids=["acme!US!S1"],
        exclude_ids=["acme!US!S9"],
        boosts=[Boost(field="brand_exact", value="Nike", factor=2.0)],
    )
    assert plan.elevate_ids == ["acme!US!S1"]
    assert plan.exclude_ids == ["acme!US!S9"]
    assert plan.boosts[0].factor == 2.0


def test_merchandising_intent_defaults_to_empty():
    from csearch.model.plan import RetrievalPlan

    plan = RetrievalPlan()
    assert plan.elevate_ids == [] and plan.exclude_ids == [] and plan.boosts == []
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/model/test_plan.py -v -k "merchandis"
```
Expected: FAIL — `ImportError: cannot import name 'Boost'`

- [ ] **Step 3: Implement**

In `src/csearch/model/plan.py`, add above `RetrievalPlan`:

```python
class Boost(BaseModel):
    """A multiplicative nudge on documents matching field:value."""

    field: str
    value: str
    factor: float = 1.0
```

and add to `RetrievalPlan` after `sort_stack`:

```python
    elevate_ids: list[str] = Field(default_factory=list)
    exclude_ids: list[str] = Field(default_factory=list)
    boosts: list[Boost] = Field(default_factory=list)
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/model/test_plan.py -v
```
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/csearch/model/plan.py tests/model/test_plan.py
git commit -m "feat(model): elevate_ids, exclude_ids and boosts on the plan"
```

---

## Task 4: Condition engine

**Files:** Create `src/csearch/rules/engine.py`; Test: `tests/rules/test_engine.py`

Two stages, deliberately: `match` reads conditions only, `apply` mutates the plan only. A rule can
therefore never be half-applied because a later condition failed.

**Rule priority (spec §8 Q4) is decided here: rules apply in priority order and effects COMPOSE,
except `redirect`, which short-circuits.** Two pins both apply; a redirect wins outright. This is
the simplest rule that is not surprising — document it, do not extend it without asking.

- [ ] **Step 1: Write the failing test**

Create `tests/rules/test_engine.py`:

```python
from csearch.model.context import QueryContext
from csearch.model.plan import RetrievalPlan
from csearch.rules.engine import RuleEngine
from csearch.rules.model import Condition, Effect, Rule


def _ctx(raw: str = "shoes") -> QueryContext:
    ctx = QueryContext.new(raw=raw, tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = raw
    ctx.plan = RetrievalPlan()
    return ctx


def _rule(rule_id: str, cond: Condition, *effects: Effect, priority: int = 100) -> Rule:
    return Rule(
        rule_id=rule_id, tenant_id="acme",
        conditions=[cond], effects=list(effects), priority=priority,
    )


def test_query_is_matches_exactly():
    rule = _rule("r", Condition(kind="query_is", value="shoes"),
                 Effect(kind="pin", doc_ids=["A"]))
    assert RuleEngine([rule]).match(_ctx("shoes")) == [rule]
    assert RuleEngine([rule]).match(_ctx("running shoes")) == []


def test_query_contains_matches_a_substring():
    rule = _rule("r", Condition(kind="query_contains", value="shoe"),
                 Effect(kind="pin", doc_ids=["A"]))
    assert RuleEngine([rule]).match(_ctx("running shoes")) == [rule]


def test_always_matches_everything():
    rule = _rule("r", Condition(kind="always"), Effect(kind="pin", doc_ids=["A"]))
    assert RuleEngine([rule]).match(_ctx("anything")) == [rule]


def test_pin_populates_elevate_ids():
    rule = _rule("r", Condition(kind="always"), Effect(kind="pin", doc_ids=["A", "B"]))
    ctx = RuleEngine([rule]).apply(_ctx(), [rule])
    assert ctx.plan.elevate_ids == ["A", "B"]
    assert ctx.diag.rules_fired == ["r"]


def test_bury_populates_exclude_ids():
    rule = _rule("r", Condition(kind="always"), Effect(kind="bury", doc_ids=["Z"]))
    assert RuleEngine([rule]).apply(_ctx(), [rule]).plan.exclude_ids == ["Z"]


def test_filter_injection_adds_a_filter():
    rule = _rule("r", Condition(kind="always"),
                 Effect(kind="filter", field="brand_exact", value="Nike"))
    ctx = RuleEngine([rule]).apply(_ctx(), [rule])
    assert ctx.plan.filters[0].field == "brand_exact"
    assert ctx.plan.filters[0].eq == "Nike"


def test_redirect_short_circuits_and_stops_later_rules():
    """A redirect means 'do not run this search at all'. A pin applied after it
    would be work nobody will ever see."""
    redirect = _rule("go", Condition(kind="always"),
                     Effect(kind="redirect", target="/sale"), priority=1)
    pin = _rule("pin", Condition(kind="always"),
                Effect(kind="pin", doc_ids=["A"]), priority=2)
    ctx = RuleEngine([redirect, pin]).apply(_ctx(), [redirect, pin])
    assert ctx.output.redirect == "/sale"
    assert ctx.plan.elevate_ids == []
    assert ctx.diag.rules_fired == ["go"]


def test_effects_compose_across_rules_in_priority_order():
    first = _rule("a", Condition(kind="always"), Effect(kind="pin", doc_ids=["A"]), priority=1)
    second = _rule("b", Condition(kind="always"), Effect(kind="pin", doc_ids=["B"]), priority=2)
    ctx = RuleEngine([first, second]).apply(_ctx(), [first, second])
    assert ctx.plan.elevate_ids == ["A", "B"]
    assert ctx.diag.rules_fired == ["a", "b"]


def test_a_rule_with_no_matching_condition_changes_nothing():
    rule = _rule("r", Condition(kind="query_is", value="boots"),
                 Effect(kind="pin", doc_ids=["A"]))
    engine = RuleEngine([rule])
    ctx = _ctx("shoes")
    ctx = engine.apply(ctx, engine.match(ctx))
    assert ctx.plan.elevate_ids == [] and ctx.diag.rules_fired == []
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/rules/test_engine.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.rules.engine'`

- [ ] **Step 3: Implement**

Create `src/csearch/rules/engine.py`:

```python
from csearch.model.context import QueryContext
from csearch.model.plan import Boost, Filter
from csearch.rules.model import Condition, Rule


class RuleEngine:
    """Two-stage by design: match reads, apply writes.

    Rules arrive already ordered by the store. Effects COMPOSE in that order --
    two pins both apply -- except `redirect`, which short-circuits, because a
    redirect means this search will never be shown.
    """

    def __init__(self, rules: list[Rule]) -> None:
        self._rules = rules

    @staticmethod
    def _matches(cond: Condition, ctx: QueryContext) -> bool:
        query = ctx.derived.corrected or ctx.input.raw
        if cond.kind == "always":
            return True
        if cond.kind == "query_is":
            return query == cond.value
        if cond.kind == "query_contains":
            return bool(cond.value) and cond.value in query
        if cond.kind == "filter_active":
            return any(f.field == cond.field for f in (ctx.plan.filters if ctx.plan else []))
        return False

    def match(self, ctx: QueryContext) -> list[Rule]:
        """Stage one. Reads conditions, touches nothing."""
        return [
            r
            for r in self._rules
            if r.enabled and all(self._matches(c, ctx) for c in r.conditions)
        ]

    def apply(self, ctx: QueryContext, matched: list[Rule]) -> QueryContext:
        """Stage two. Mutates only ctx.plan, ctx.output.redirect and ctx.diag."""
        for rule in matched:
            fired = False
            for effect in rule.effects:
                if effect.kind == "redirect":
                    ctx.output.redirect = effect.target
                    ctx.diag.rules_fired.append(rule.rule_id)
                    return ctx
                if effect.kind == "pin":
                    ctx.plan.elevate_ids.extend(effect.doc_ids)
                elif effect.kind == "bury":
                    ctx.plan.exclude_ids.extend(effect.doc_ids)
                elif effect.kind == "filter":
                    ctx.plan.filters.append(Filter(field=effect.field, eq=effect.value))
                elif effect.kind == "boost":
                    ctx.plan.boosts.append(
                        Boost(field=effect.field, value=effect.value or "", factor=effect.factor)
                    )
                fired = True
            if fired:
                ctx.diag.rules_fired.append(rule.rule_id)
        return ctx
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/rules/test_engine.py -v
```
Expected: `9 passed`

- [ ] **Step 5: Commit**

```bash
git add src/csearch/rules/engine.py tests/rules/test_engine.py
git commit -m "feat(rules): two-stage condition engine; redirect short-circuits"
```

---

## Task 5: Adapter support for pins, buries and boosts

**Files:** Modify `src/csearch/index/solr.py`; Test: `tests/index/test_solr_adapter.py`

`elevateIds` and `excludeIds` are `QueryElevationComponent` parameters. The component is already
declared and attached to `last-components` — solrconfig records that **without that attachment they
do nothing at all, silently**.

`forceElevation=true` is required: without it, elevated documents only move to the top when the
sort is by relevance, so a pin would silently stop working the moment a sort stack is in play.

- [ ] **Step 1: Write the failing test**

Append to `tests/index/test_solr_adapter.py`:

```python
def test_pin_lifts_a_document_to_the_top(adapter):
    """The Phase 2 exit criterion, at the adapter level."""
    from csearch.model.plan import SortClause

    adapter.upsert(
        [_doc("S1", "Running Shoe"), _doc("S2", "Running Shoe Pro")], COLLECTION
    )
    adapter.commit(COLLECTION)

    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="running")],
        elevate_ids=["acme!US!S2"],
    )
    assert adapter.query(plan, COLLECTION).hits[0].doc_id == "acme!US!S2"

    # and it must survive an explicit sort, which is what forceElevation buys
    plan = plan.model_copy(
        update={"sort_stack": [SortClause(module="static", field="rating_bayes_f")]}
    )
    assert adapter.query(plan, COLLECTION).hits[0].doc_id == "acme!US!S2"


def test_bury_removes_a_document(adapter):
    adapter.upsert(
        [_doc("S1", "Running Shoe"), _doc("S2", "Running Shoe Pro")], COLLECTION
    )
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="running")],
        exclude_ids=["acme!US!S2"],
    )
    ids = [h.doc_id for h in adapter.query(plan, COLLECTION).hits]
    assert ids == ["acme!US!S1"]


def test_boost_becomes_a_multiplicative_boost_param(adapter):
    from csearch.model.plan import Boost

    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")],
        boosts=[Boost(field="brand_exact", value="Nike", factor=2.0)],
    )
    assert adapter._params_for(plan)["boost"] == 'if(query({!v="brand_exact:Nike"}),2.0,1)'
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/index/test_solr_adapter.py -v -k "pin or bury or boost"
```
Expected: FAIL — pins are not sent, so S1 comes first.

- [ ] **Step 3: Implement**

In `_params_for`, immediately before the `fqs = [...]` line:

```python
        # QueryElevationComponent. solrconfig records the trap: elevateIds and
        # forceElevation do NOTHING unless the component is declared AND listed
        # in the handler's last-components. forceElevation is required here --
        # without it a pin only holds while sorting by relevance, so adding a
        # sort stack would silently unpin everything.
        if plan.elevate_ids:
            params["elevateIds"] = ",".join(plan.elevate_ids)
            params["forceElevation"] = "true"
        if plan.exclude_ids:
            params["excludeIds"] = ",".join(plan.exclude_ids)

        if plan.boosts:
            # Multiplicative, applied to the whole query. edismax `boost` takes
            # a function; `if(query(...),factor,1)` leaves non-matching
            # documents untouched instead of zeroing them.
            params["boost"] = " ".join(
                f'if(query({{!v="{b.field}:{b.value}"}}),{b.factor},1)'
                for b in plan.boosts
            )
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/index/test_solr_adapter.py -v
```
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/csearch/index/solr.py tests/index/test_solr_adapter.py
git commit -m "feat(index): elevateIds, excludeIds and multiplicative boosts"
```

---

## Task 6: The rules pipeline stage

**Files:** Create `src/csearch/query/stages/rules.py`; Test: `tests/query/test_rules_stage.py`

The stage runs **before** retrieve — it shapes the plan the retrieve stage will execute.

- [ ] **Step 1: Write the failing test**

Create `tests/query/test_rules_stage.py`:

```python
from csearch.model.context import QueryContext
from csearch.model.plan import RetrievalPlan
from csearch.query.stages.rules import RulesStage
from csearch.rules.model import Condition, Effect, Rule


class _StaticStore:
    def __init__(self, rules: list[Rule]) -> None:
        self._rules = rules
        self.tenants_asked: list[str] = []

    def list_active(self, tenant_id: str) -> list[Rule]:
        self.tenants_asked.append(tenant_id)
        return self._rules


def _ctx(raw: str = "shoes") -> QueryContext:
    ctx = QueryContext.new(raw=raw, tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = raw
    ctx.plan = RetrievalPlan()
    return ctx


def _pin_rule() -> Rule:
    return Rule(
        rule_id="pin-shoes", tenant_id="acme",
        conditions=[Condition(kind="query_is", value="shoes")],
        effects=[Effect(kind="pin", doc_ids=["acme!US!S1"])],
    )


def test_stage_applies_a_matching_rule():
    ctx = RulesStage(_StaticStore([_pin_rule()])).run(_ctx("shoes"))
    assert ctx.plan.elevate_ids == ["acme!US!S1"]
    assert ctx.diag.rules_fired == ["pin-shoes"]


def test_stage_leaves_a_non_matching_query_alone():
    ctx = RulesStage(_StaticStore([_pin_rule()])).run(_ctx("boots"))
    assert ctx.plan.elevate_ids == []
    assert ctx.diag.rules_fired == []


def test_stage_asks_the_store_for_this_tenant_only():
    store = _StaticStore([_pin_rule()])
    RulesStage(store).run(_ctx("shoes"))
    assert store.tenants_asked == ["acme"]


def test_stage_builds_a_plan_if_none_exists_yet():
    """RulesStage runs before RetrieveStage, so ctx.plan is usually None."""
    ctx = QueryContext.new(raw="shoes", tenant_id="acme", site_id="US", locale="en-US")
    ctx.derived.corrected = "shoes"
    out = RulesStage(_StaticStore([_pin_rule()])).run(ctx)
    assert out.plan is not None and out.plan.elevate_ids == ["acme!US!S1"]
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/query/test_rules_stage.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.query.stages.rules'`

- [ ] **Step 3: Implement**

Create `src/csearch/query/stages/rules.py`:

```python
from csearch.model.context import QueryContext
from csearch.model.plan import RetrievalPlan
from csearch.rules.engine import RuleEngine


class RulesStage:
    """Applies merchandiser rules to the plan, BEFORE retrieval.

    Ordering matters: this stage shapes the plan that RetrieveStage executes.
    Run it afterwards and a pin would arrive too late to change anything.
    """

    name = "rules"

    def __init__(self, store) -> None:
        self._store = store

    def run(self, ctx: QueryContext) -> QueryContext:
        # RulesStage runs before RetrieveStage, so there is usually no plan yet.
        # Conditions like `filter_active` still need something to inspect.
        if ctx.plan is None:
            ctx.plan = RetrievalPlan()
        engine = RuleEngine(self._store.list_active(ctx.input.tenant_id))
        return engine.apply(ctx, engine.match(ctx))
```

- [ ] **Step 4: Carry the merchandising intent through RetrieveStage**

`RetrieveStage` currently builds a fresh `RetrievalPlan`, which would discard everything
`RulesStage` just set. In `src/csearch/query/stages/retrieve.py`, after the plan is constructed and
before the first `self._adapter.query(...)`, merge the earlier intent:

```python
        # RulesStage ran first and may have put pins, buries, boosts and injected
        # filters on ctx.plan. Building a fresh plan here would throw all of that
        # away -- silently, since the query would still succeed.
        if ctx.plan is not None:
            plan.elevate_ids = list(ctx.plan.elevate_ids)
            plan.exclude_ids = list(ctx.plan.exclude_ids)
            plan.boosts = list(ctx.plan.boosts)
            plan.filters.extend(ctx.plan.filters)
```

- [ ] **Step 5: Run to verify it passes**

```bash
uv run pytest tests/query/ -v
```
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add src/csearch/query/stages/rules.py src/csearch/query/stages/retrieve.py tests/query/test_rules_stage.py
git commit -m "feat(query): rules stage applied before retrieval"
```

---

## Task 7: Merchandising fields are no longer dead data

**Files:** Modify `src/csearch/index/mapping.py`, `ops/solr/configsets/catalog/conf/managed-schema.xml`; Test: `tests/index/test_mapping.py`

Spec §5: `CPD.Merchandising` is modelled but the mapper never writes it and the schema has no
fields — currently dead data. `exclude_from_search` is the sharpest: a merchandiser can set it
today and the product still appears.

- [ ] **Step 1: Write the failing test**

Append to `tests/index/test_mapping.py` (match the file's existing helper style):

```python
def test_merchandising_fields_reach_the_index_document():
    from csearch.index.mapping import cpd_to_solr_doc

    doc = _doc("S1", "Running Shoe")
    doc.merchandising.badges = ["new", "sale"]
    doc.merchandising.manual_boost = 2.5
    doc.merchandising.exclude_from_search = True

    out = cpd_to_solr_doc(doc)
    assert out["badges"] == ["new", "sale"]
    assert out["manual_boost_f"] == 2.5
    assert out["exclude_from_search_b"] is True


def test_exclude_from_search_defaults_to_false_not_missing():
    """A missing boolean would make the filter fq=-exclude_from_search_b:true
    behave differently for old and new documents."""
    from csearch.index.mapping import cpd_to_solr_doc

    assert cpd_to_solr_doc(_doc("S1", "Shoe"))["exclude_from_search_b"] is False
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/index/test_mapping.py -v -k "merchandis or exclude"
```
Expected: FAIL — `KeyError: 'badges'`

- [ ] **Step 3: Add the schema fields**

In `ops/solr/configsets/catalog/conf/managed-schema.xml`, beside the other signal fields:

```xml
  <field name="badges"                type="string"  indexed="true"  stored="true"  multiValued="true"/>
  <field name="manual_boost_f"        type="pfloat"  indexed="false" stored="false" docValues="true" default="1.0"/>
  <field name="exclude_from_search_b" type="boolean" indexed="true"  stored="false" default="false"/>
```

Never write a double hyphen inside an XML comment here: it is invalid XML, Solr keeps the last
good schema, and RELOAD still answers status 0.

- [ ] **Step 4: Push the configset and verify it actually landed**

```bash
./ops/bin/push-solr-config.sh exclude_from_search_b
```
Expected: ends with `OK`. The script validates the XML before uploading and asserts the field is
live afterwards — a plain `zk upconfig` reports success even when the schema was rejected.

- [ ] **Step 5: Implement the mapping**

In `src/csearch/index/mapping.py`, inside `cpd_to_solr_doc`, beside the other signal writes:

```python
    out["badges"] = list(doc.merchandising.badges)
    out["manual_boost_f"] = doc.merchandising.manual_boost
    out["exclude_from_search_b"] = doc.merchandising.exclude_from_search
```

- [ ] **Step 6: Run to verify it passes**

```bash
uv run pytest tests/index/ -v
```
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add src/csearch/index/mapping.py ops/solr/configsets/catalog/conf/managed-schema.xml tests/index/test_mapping.py
git commit -m "feat(index): map merchandising fields; they were dead data"
```

---

## Task 8: Application-layer fusion

**Files:** Create `src/csearch/query/fusion.py`; Test: `tests/query/test_fusion.py`

This is what finally lets a sort stack and a vector coexist, and it is measured — spec §3.5 says
RRF vs weighted is decided by data, not preference.

- [ ] **Step 1: Write the failing test**

Create `tests/query/test_fusion.py`:

```python
import pytest

from csearch.model.plan import Fusion, Hit, ResultSet
from csearch.query.fusion import fuse


def _rs(*pairs) -> ResultSet:
    return ResultSet(
        hits=[Hit(doc_id=d, score=s) for d, s in pairs], total=len(pairs)
    )


def test_rrf_ranks_a_document_found_by_both_branches_first():
    """RRF's whole point: agreement beats a single strong score."""
    lexical = _rs(("A", 10.0), ("B", 9.0))
    vector = _rs(("B", 0.9), ("C", 0.8))
    fused = fuse(lexical, vector, Fusion(mode="rrf"))
    assert fused.hits[0].doc_id == "B"


def test_rrf_ignores_raw_score_scale():
    """Lexical scores are unbounded, cosine is 0-1. RRF uses ranks, so a
    100x difference in scale must not change the outcome."""
    small = _rs(("A", 0.001), ("B", 0.0005))
    large = _rs(("A", 1000.0), ("B", 500.0))
    a = fuse(small, _rs(("B", 0.9)), Fusion(mode="rrf"))
    b = fuse(large, _rs(("B", 0.9)), Fusion(mode="rrf"))
    assert [h.doc_id for h in a.hits] == [h.doc_id for h in b.hits]


def test_weighted_respects_the_configured_weights():
    lexical = _rs(("A", 1.0))
    vector = _rs(("B", 1.0))
    fused = fuse(lexical, vector, Fusion(mode="weighted", lexical=1.0, vector=0.1))
    assert fused.hits[0].doc_id == "A"


def test_weighted_flips_when_the_vector_is_weighted_higher():
    lexical = _rs(("A", 1.0))
    vector = _rs(("B", 1.0))
    fused = fuse(lexical, vector, Fusion(mode="weighted", lexical=0.1, vector=1.0))
    assert fused.hits[0].doc_id == "B"


def test_total_is_the_union_not_the_sum():
    """B appears in both branches. Adding the totals would double-count it and
    report 4 results for a 3-document union."""
    fused = fuse(_rs(("A", 1.0), ("B", 1.0)), _rs(("B", 1.0), ("C", 1.0)), Fusion())
    assert fused.total == 3


def test_an_empty_branch_degrades_to_the_other():
    fused = fuse(_rs(("A", 1.0)), ResultSet(), Fusion(mode="rrf"))
    assert [h.doc_id for h in fused.hits] == ["A"]


def test_facets_come_from_the_lexical_branch_only():
    """Spec 3.5: the lexical query owns the match domain, so its facet counts
    are the correct ones. Merging vector-branch facets would report counts for
    a set the user never asked for."""
    lexical = _rs(("A", 1.0))
    lexical.facets = {"brand_exact": {"Nike": 1}}
    vector = _rs(("B", 1.0))
    vector.facets = {"brand_exact": {"Asics": 99}}
    assert fuse(lexical, vector, Fusion()).facets == {"brand_exact": {"Nike": 1}}


def test_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        fuse(_rs(("A", 1.0)), _rs(("B", 1.0)), Fusion.model_construct(mode="vibes"))
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/query/test_fusion.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.query.fusion'`

- [ ] **Step 3: Implement**

Create `src/csearch/query/fusion.py`:

```python
from csearch.model.plan import Fusion, Hit, ResultSet

RRF_K = 60


def _rrf_scores(results: ResultSet, weight: float) -> dict[str, float]:
    """Reciprocal rank fusion. Uses RANK, never score, which is the point:
    lexical scores are unbounded and cosine similarity is 0-1, so any additive
    combination of raw scores is dominated by whichever branch happens to have
    the larger scale."""
    return {
        hit.doc_id: weight / (RRF_K + rank)
        for rank, hit in enumerate(results.hits, start=1)
    }


def _weighted_scores(results: ResultSet, weight: float) -> dict[str, float]:
    return {hit.doc_id: weight * hit.score for hit in results.hits}


def fuse(lexical: ResultSet, vector: ResultSet, fusion: Fusion) -> ResultSet:
    """Merge the two branches in the application layer.

    This exists because Solr resolves rq={!rerank} and sort by discarding the
    sort (spec 3.5). Running the branches separately and merging here is what
    lets the Endeca sort stack and semantic ranking both survive.

    Facets come from the LEXICAL branch only: it defines the match domain, so
    its counts are the ones a category page should show.
    """
    if fusion.mode == "rrf":
        score_of = _rrf_scores
    elif fusion.mode == "weighted":
        score_of = _weighted_scores
    else:
        raise ValueError(f"unknown fusion mode {fusion.mode!r}")

    scores: dict[str, float] = {}
    for doc_id, score in score_of(lexical, fusion.lexical).items():
        scores[doc_id] = scores.get(doc_id, 0.0) + score
    for doc_id, score in score_of(vector, fusion.vector).items():
        scores[doc_id] = scores.get(doc_id, 0.0) + score

    fields = {h.doc_id: h.fields for h in vector.hits}
    fields.update({h.doc_id: h.fields for h in lexical.hits})

    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return ResultSet(
        hits=[Hit(doc_id=d, score=s, fields=fields.get(d, {})) for d, s in ordered],
        # The union, not the sum: a document found by both branches is one result.
        total=len(scores),
        facets=lexical.facets,
    )
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/query/test_fusion.py -v
```
Expected: `8 passed`

- [ ] **Step 5: Commit**

```bash
git add src/csearch/query/fusion.py tests/query/test_fusion.py
git commit -m "feat(query): application-layer RRF and weighted fusion"
```

---

## Task 9: Full verification and the phase exit criterion

**Files:** none

- [ ] **Step 1: Run everything**

```bash
./ops/bin/start-dev.sh
uv run pytest -v
uv run ruff check .
```
Expected: all pass, `All checks passed!`

- [ ] **Step 2: Demonstrate the exit criterion end to end**

Phase 2's exit criterion is: *a merchandiser can pin a product for a query and see it in the
`layout` response with the rule recorded in `diag`.* Write a live test proving exactly that, in
`tests/query/test_rules_stage.py`, using the real `RuleStore`, the real `SolrAdapter` and the real
`PipelineRunner` — no fakes, per spec §7. Assert three things: the pinned doc_id is first in
`ctx.output.layout[0]["results"]`, `ctx.diag.rules_fired` names the rule, and removing the rule
puts the original order back.

- [ ] **Step 3: Record what fusion measured**

Run both modes over the nDCG harness and append the numbers to §3.5 of the spec, stating which
mode won and by how much. If the difference is inside noise, **say so** rather than picking a
winner — spec §3.5 said this is decided by measurement.

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|---|---|
| §4 Phase 2 — rule store (Postgres) | 2 |
| §4 Phase 2 — two-stage condition engine | 4 |
| §4 Phase 2 — pin, bury, redirect, filter injection | 4, 5, 6 |
| §4 Phase 2 — hybrid ranking via app-layer fusion | 8 |
| §4 Phase 2 — RRF vs weighted, measured | 8, 9 |
| §5 `RetrievalPlan` gains elevate_ids / exclude_ids / boosts | 3 |
| §5 new module `src/csearch/rules/`, engine-agnostic | 1, 2, 4 |
| §5 merchandising fields must actually be indexed | 7 |
| §7 every rule type gets a live test | 5, 9 |
| §8 Q4 rule priority | 4 — decided: compose in priority order, redirect short-circuits |
| §4 Phase 2 — managed synonyms / thesaurus | **Deferred — needs its own analysis-chain design** |
| §4 Phase 3/4 | **Out of scope, stated above** |

**Type consistency:** `Rule`/`Condition`/`Effect` (Task 1) are consumed by `RuleStore` (Task 2),
`RuleEngine` (Task 4) and `RulesStage` (Task 6). `Boost` (Task 3) is produced by the engine
(Task 4) and consumed by `_params_for` (Task 5). `elevate_ids`/`exclude_ids` (Task 3) are written
by the engine (Task 4), carried through retrieve (Task 6) and read by the adapter (Task 5).
`fuse` (Task 8) takes the `Fusion` model that already exists in `plan.py`.

**Known risks:**
- Task 5's `excludeIds` must actually remove documents rather than merely de-prioritise them.
  If the live test shows the document still present, that is a finding about
  `QueryElevationComponent` — report it and use a negative `fq` instead of loosening the assertion.
- Task 6's merge in `RetrieveStage` is a shallow copy of lists. If a later phase makes plans
  shared across requests, that becomes aliasing; it is safe only because each request builds its own.

---

## Follow-on

- **Phase 3** — implicit selection, precedence rules, dynamic refinement ranking, Solr 10 scalar
  quantization.
- `SortRerankConflictError` can only be relaxed once `fuse` is wired into a real two-branch
  retrieve path; Task 8 builds the merge but does not yet remove the refusal.
- Managed synonyms need an index-side analysis decision and a reindex story.
