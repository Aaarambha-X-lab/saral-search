# Capability Framework — Plan 3: Composition

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans or subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Build the pipeline FROM the resolved capability set instead of from a hardcoded list, and make "core does not depend on an optional capability" a checked property.

**Architecture:** Each capability owns the stage that fills its slot, so the stage moves out of `query/stages/` into the capability's own module. `build_pipeline(skeleton, providers)` walks the core skeleton and asks the resolved set for a provider per slot; an unfilled slot is **omitted**, never stubbed. `deps.py` shrinks to assembling providers.

**Tech Stack:** Python 3.12, `uv`, pytest, live Postgres 17 and Solr 10 — no mocks.

**Spec:** [`2026-08-18-capability-framework-design.md`](../specs/2026-08-18-capability-framework-design.md)
**Covers:** R4, R16, R17, R18, R19 (the move), R25
**Deferred to Plan 4:** R20, R21, R22, R23, R24, R27 · **Plan 5:** R33, R34

---

## What is true before this plan starts

- `Services.capabilities(key)` returns a `Resolution`. **Nothing reads it.**
- The pipeline is a hardcoded list at `api/deps.py:315-359`, pinned by
  `tests/query/test_frozen_pipeline_order.py` (whole sequence + three adjacencies),
  and that test was **proven to discriminate** by reordering two stages.
- `SKELETON` in `capability/declare.py` already matches that list exactly, asserted
  against the same literal rather than restating it.

**R25's real size, measured:** only **three** stages import an optional module.

| Stage | Imports | Owner |
|---|---|---|
| `query/stages/page.py` | `csearch.experience` | `cms` |
| `query/stages/rules.py` | `csearch.rules` | `rules` |
| `query/stages/synonyms.py` | `csearch.rules` | `rules` |

Every other stage imports only `csearch.model`, `csearch.nav` or `csearch.query`.
`rerank.py` already takes its reranker by injection, so it needs no move.

🔴 `rules/` and `experience/` are FORBIDDEN from importing `csearch.query`. A stage
does not need to: `Stage` is a **Protocol**, so conformance is structural. The moved
files must import `csearch.model` only — if one reaches for `csearch.query`, the
layering test will say so.

---

## Task 1: `build_pipeline`

**Requirements:** R16, R17

**Files:** Create `src/csearch/query/compose.py`, `tests/query/test_compose.py`

- [ ] **Step 1: Write the failing test**

```python
"""The pipeline is built FROM the resolved set. An unfilled slot is OMITTED."""

import pytest
from csearch.capability.declare import SKELETON
from csearch.query.compose import build_pipeline

from tests.evidence import spec_assertion


class FakeStage:
    def __init__(self, name: str) -> None:
        self.name = name

    def run(self, ctx):
        return ctx


def _providers(*names):
    return {n: FakeStage(n) for n in names}


@spec_assertion(
    requirement="R16",
    assertion="the built pipeline follows the core skeleton order, not the "
    "provider dict order",
)
def test_order_comes_from_the_skeleton(observations):
    """The dict is deliberately built in REVERSE skeleton order. If composition
    ever iterated the providers instead of the skeleton, this fails."""
    core = _providers("parse", "retrieve", "navigate", "attributes",
                      "constraints", "present")
    optional = _providers("spell", "rerank", "rules", "page", "synonyms")
    runner = build_pipeline(SKELETON, {**optional, **core})
    names = [s.name for s in runner._stages]
    observations["order"] = names
    assert names == [s.name for s in SKELETON]


@spec_assertion(
    requirement="R17",
    assertion="an unfilled slot is OMITTED from the pipeline, not stubbed",
)
def test_missing_provider_is_omitted(observations):
    """🔴 A no-op stage appears in diag.stages with ms: 0.0 and reads as "it ran and
    did nothing", which is indistinguishable from the silent failures this whole
    framework exists to remove."""
    providers = _providers("parse", "retrieve", "navigate", "attributes",
                           "constraints", "present", "rules", "page", "synonyms")
    runner = build_pipeline(SKELETON, providers)   # no `rerank`, no `spell`
    names = [s.name for s in runner._stages]
    observations["names"] = names
    assert "rerank" not in names
    assert "spell" not in names
    assert names == [s.name for s in SKELETON if s.name not in {"rerank", "spell"}]


@spec_assertion(
    requirement="R16", assertion="a missing CORE provider is an error, not an omission"
)
def test_a_missing_core_provider_raises():
    """Core is always present by definition. Omitting `retrieve` would return a
    pipeline that searches nothing and reports success."""
    with pytest.raises(ValueError, match="retrieve"):
        build_pipeline(SKELETON, _providers("parse", "present"))


@spec_assertion(
    requirement="R16", assertion="a provider for an unknown slot is rejected"
)
def test_an_unknown_provider_is_rejected():
    providers = _providers(*[s.name for s in SKELETON], "not_a_slot")
    with pytest.raises(ValueError, match="not_a_slot"):
        build_pipeline(SKELETON, providers)


@spec_assertion(
    requirement="R4",
    assertion="a slot whose run_if is False is omitted at BUILD time",
)
def test_run_if_false_omits_the_stage():
    providers = {s.name: FakeStage(s.name) for s in SKELETON}
    runner = build_pipeline(
        SKELETON, providers, predicates={"spell": lambda: False}
    )
    assert "spell" not in [s.name for s in runner._stages]


@spec_assertion(
    requirement="R4", assertion="a slot whose run_if is True is kept"
)
def test_run_if_true_keeps_the_stage():
    """Without this the predicate could be dropping everything and the test above
    would still pass -- trap #9."""
    providers = {s.name: FakeStage(s.name) for s in SKELETON}
    runner = build_pipeline(
        SKELETON, providers, predicates={"spell": lambda: True}
    )
    assert "spell" in [s.name for s in runner._stages]
```

- [ ] **Step 2: Run — expect ImportError**

- [ ] **Step 3: Implement `src/csearch/query/compose.py`**

```python
"""Build a PipelineRunner from the core skeleton and a set of providers.

query/runner.py has always claimed the stage signature is "what makes the pipeline
configuration rather than code". Until this module existed that claim was false: the
list was hardcoded in api/deps.py with its rationale in a docstring.

The ORDER comes from the skeleton, never from the providers. A capability says which
slot it fills; it can never say where the slot goes.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from csearch.capability.declare import Slot
from csearch.query.runner import PipelineRunner


def build_pipeline(
    skeleton: Sequence[Slot],
    providers: Mapping[str, object],
    predicates: Mapping[str, Callable[[], bool]] | None = None,
) -> PipelineRunner:
    """Walk the skeleton in order and take the provider for each filled slot.

    An unfilled OPTIONAL slot is omitted. An unfilled CORE slot raises: core is
    always present by definition, and a pipeline missing `retrieve` would search
    nothing and report success.
    """
    known = {slot.name for slot in skeleton}
    unknown = set(providers) - known
    if unknown:
        raise ValueError(
            f"providers for slots core does not own: {sorted(unknown)}; "
            f"known slots: {sorted(known)}"
        )

    predicates = predicates or {}
    stages = []
    for slot in skeleton:
        provider = providers.get(slot.name)
        if provider is None:
            if slot.core:
                raise ValueError(
                    f"core slot {slot.name!r} has no provider -- core is always "
                    f"present, so this is a wiring error rather than a disabled "
                    f"capability"
                )
            continue
        gate = predicates.get(slot.name)
        if gate is not None and not gate():
            continue
        stages.append(provider)
    return PipelineRunner(stages)
```

- [ ] **Step 4: Run — expect 6 passed**

---

## Task 2: Move the three optional stages to their capabilities

**Requirements:** R25

**Files:** move `query/stages/{page,rules,synonyms}.py` → `experience/stage.py`, `rules/stage.py`, `rules/synonym_stage.py`

- [ ] **Step 1: Move with `git mv`, so history follows**

```bash
git mv src/csearch/query/stages/page.py src/csearch/experience/stage.py
git mv src/csearch/query/stages/rules.py src/csearch/rules/stage.py
git mv src/csearch/query/stages/synonyms.py src/csearch/rules/synonym_stage.py
```

- [ ] **Step 2: Fix the imports in `api/deps.py`**

```python
from csearch.experience.stage import PageStage
from csearch.rules.stage import RulesStage
from csearch.rules.synonym_stage import SynonymStage
```

Remove the three old `from csearch.query.stages...` lines.

- [ ] **Step 3: Check the moved files import nothing forbidden**

```bash
rg -n "^from csearch|^import csearch" src/csearch/experience/stage.py \
   src/csearch/rules/stage.py src/csearch/rules/synonym_stage.py
```

Expected: `csearch.model` and the capability's own module only. **If any imports
`csearch.query`, stop** — `rules/` and `experience/` are forbidden from it, and the
right fix is to take that dependency by injection rather than to widen `EXEMPT`.

- [ ] **Step 4: Run the whole suite**

`uv run pytest -q` — expect green. The frozen-order test must still pass: the stages
moved, the ORDER did not.

- [ ] **Step 5: Add the core/optional rule to `tests/test_layering.py`**

```python
# 🔴 CORE must not import an OPTIONAL capability. This is what makes "pluggable" a
# checked property rather than an intention: with it, a deployment that ships
# without rules/ or experience/ still imports. The Stage protocol is the seam --
# core owns the SLOT, the capability owns the STAGE that fills it.
CORE = ("model", "fragments", "index", "query", "nav", "registry", "feed",
        "auth", "audit", "observe", "capability")
OPTIONAL = ("rules", "experience", "workbench", "events", "recommend", "migrate")


def test_core_does_not_import_an_optional_capability():
    violations = []
    for package in CORE:
        for path in (SRC / package).rglob("*.py"):
            module = path.relative_to(SRC).as_posix()
            for imported in _imports(path):
                for opt in OPTIONAL:
                    target = f"csearch.{opt}"
                    if imported == target or imported.startswith(target + "."):
                        if (module, target) in EXEMPT:
                            continue
                        violations.append(f"{module} imports {imported}")
    assert not violations, (
        "core imports an optional capability:\n  " + "\n  ".join(violations) +
        "\n\nCore owns the SLOT; the capability owns the STAGE that fills it. Move "
        "the stage into the capability rather than adding an exemption."
    )
```

- [ ] **Step 6: Run it and fix what it finds**

`uv run pytest tests/test_layering.py -q`

⚠️ Expect further violations beyond the three stages — `enrich/` is not in `CORE`
above because it is partly optional (embedder/reranker), and `capability/contract.py`
imports `csearch.index`, which is core-to-core and therefore fine. Fix each
violation by moving code. **Add an `EXEMPT` entry only if the import is genuinely
structural**, and say why in the commit.

---

## Task 3: `deps.py` builds from the Resolution

**Requirements:** R16, R18, R19

**Files:** Modify `src/csearch/api/deps.py`, create `tests/api/test_pipeline_from_resolution.py`

- [ ] **Step 1: Write the failing test**

```python
"""The pipeline a request runs is built from that tenant's Resolution."""

from csearch.capability.resolve import PipelineKey

from tests.evidence import spec_assertion


@spec_assertion(
    requirement="R16",
    assertion="a tenant with no capabilities gets a CORE-ONLY pipeline",
)
def test_core_only_pipeline_for_an_unconfigured_tenant(services, observations):
    """`tenant_capability` absent means OFF (Plan 2), so an unconfigured tenant runs
    core and nothing else -- and still returns results."""
    runner = services.pipeline(PipelineKey("never-configured"))
    names = [s.name for s in runner._stages]
    observations["stages"] = names
    assert names == ["parse", "retrieve", "navigate", "attributes",
                     "constraints", "present"]


@spec_assertion(
    requirement="R17",
    assertion="a disabled capability leaves NO stage entry in diag",
)
def test_disabled_capability_leaves_no_trace(client, observations):
    """🔴 Not present-with-zero-ms. Absent. A no-op stage reads as "it ran and did
    nothing", which is the silent failure this framework exists to remove."""
    body = client.post("/search", json={"q": "shoe", "site_id": "us"}).json()
    stage_names = [s["name"] for s in body["diag"]["stages"]]
    observations["stages"] = stage_names
    assert "rerank" not in stage_names


@spec_assertion(
    requirement="R16",
    assertion="enabling a capability puts its stage into that tenant's pipeline",
)
def test_enabling_a_capability_adds_its_stage(services, db, engine):
    """Without this the builder could be dropping everything and the two tests above
    would still pass -- trap #9."""
    from csearch.capability.store import TenantCapabilityStore

    key = PipelineKey("acme")
    before = [s.name for s in services.pipeline(key)._stages]
    TenantCapabilityStore(engine).set(key, "rules", True, actor="test")
    after = [s.name for s in services.pipeline(key)._stages]
    assert "rules" not in before
    assert "rules" in after
    assert "synonyms" in after      # the same capability owns both slots
```

- [ ] **Step 2: Run — expect failure (`pipeline()` takes no argument today)**

- [ ] **Step 3: Change `Services.pipeline` to take a `PipelineKey`**

Replace the hardcoded list with a provider map plus `build_pipeline`. The 45-line
docstring holding the ordering rationale moves to the `SKELETON` constant in
`capability/declare.py`, which already carries it — delete the duplicate rather than
keeping two copies.

```python
    def pipeline(self, key: PipelineKey) -> PipelineRunner:
        """The pipeline THIS tenant runs, built from its Resolution.

        The ORDER lives in capability.declare.SKELETON, with the three
        defect-bought adjacencies documented there and pinned by
        tests/query/test_frozen_pipeline_order.py. This method only says which
        provider fills which slot.
        """
        resolution = self.capabilities(key)
        vocab = self.vocabulary()

        providers: dict[str, object] = {
            "parse": ParseStage(),
            "retrieve": RetrieveStage(self.adapter, self.settings.collection),
            "navigate": NavigateStage(),
            "attributes": AttributeResolveStage(
                self.adapter, self.settings.collection, self.embedder,
                self.vocabularies(), set(vocab.terms),
            ),
            "constraints": ConstraintStage(self.adapter, self.settings.collection),
            "present": PresentStage(),
        }
        if resolution.is_on("rules"):
            providers["synonyms"] = SynonymStage(self.synonyms)
            providers["rules"] = RulesStage(self.rules)
        if resolution.is_on("cms"):
            providers["page"] = PageStage(self.pages)
        if resolution.is_on("rerank") and self.reranker is not None:
            providers["rerank"] = RerankStage(
                self.reranker, depth=self.settings.rerank_depth
            )
        # `spell` is core behaviour with no capability of its own today. It stays
        # unconditional until someone declares a capability that owns it.
        providers["spell"] = SpellStage(vocab)

        return build_pipeline(SKELETON, providers)
```

- [ ] **Step 4: Update every caller**

`rg -n "\.pipeline\(\)" src/ tests/` — each call site must now pass a `PipelineKey`.
In `api/app.py` the key comes from the authenticated principal:
`PipelineKey(tenant_id=who.tenant_id)`.

- [ ] **Step 5: Rewrite `tests/query/test_frozen_pipeline_order.py` for the new signature**

The literal does NOT change. Only how the pipeline is obtained changes: build it with
**every capability enabled** so the frozen sequence is still the all-on order.

⚠️ Keep both assertions — the whole sequence AND the three adjacencies. This is the
test that catches a builder silently reordering, and it was proven to discriminate.

- [ ] **Step 6: Run the whole suite. Expect real breakage in `tests/api/` — many tests assume every stage runs.**

For each failure, decide honestly: either the test's tenant should have the
capability enabled (add a fixture that enables it), or the test was asserting
behaviour that is now capability-gated and its expectation should change. **Do not
default every tenant to all-on to make tests pass** — that would delete the feature.

---

## Task 4: Close

- [ ] **Step 1:** `uv run pytest -q` green, `uv run ruff check .` clean, then
  `./ops/bin/init-db.sh && ./ops/bin/init-workbench.sh`.
- [ ] **Step 2:** Evidence artifact — expect R4, R16, R17, R25 present, all passed.
- [ ] **Step 3:** Update `CLAUDE.md`: the pipeline is per-tenant; the order lives in
  `SKELETON`; core does not import optional.
- [ ] **Step 4:** Append an execution record listing every defect found by running.

---

## Self-review

**Coverage.** R4 → Task 1. R16 → Tasks 1, 3. R17 → Tasks 1, 3. R18 → Task 3.
R19 (the move) → Task 3. R25 → Task 2.

**Placeholders.** Task 2 Step 6 and Task 3 Step 6 describe a decision rather than
code, deliberately: neither the full set of layering violations nor the set of
api tests that assume all-stages-on can be known before running. Both steps say what
the honest options are and which one is forbidden.

**Type consistency.** `build_pipeline(skeleton, providers, predicates=None) -> PipelineRunner`,
`Slot(name, core)`, `SKELETON`, `Services.pipeline(key: PipelineKey) -> PipelineRunner`,
`Services.capabilities(key) -> Resolution`, `Resolution.is_on(name)`.

**Known risk, stated.** Task 3 changes a method signature every search path uses. If
Step 6 uncovers more than a handful of api-test failures, STOP and split: land
`build_pipeline` with an all-on providers map first (behaviour identical, frozen
order still green), and gate on the Resolution in a follow-up. That keeps a green
suite between two small changes rather than one large red one.

---

## Execution record — 2026-08-18

**1286 → 1301 passed**, 10 skipped, exit 0, `ruff check .` clean. Evidence artifact:
**94 assertions across 20 requirements, none non-passing.**

### What the run found

| | |
|---|---|
| **The stage moves were clean.** All three moved files import only `csearch.model` plus their own capability. None reached for `csearch.query` -- `Stage` is a Protocol, so conformance is structural and no import is needed |
| 🔴 **`model/context.py` imported `csearch.experience.trigger`.** The purest core module -- the one the layering test describes as "depends on nothing" -- imported an OPTIONAL capability, for the `PageType` alias. Found only because the core/optional rule was added; the existing FORBIDDEN map never covered it. `PageType` now lives in `model/enums.py` and `experience/trigger.py` re-exports it, so every existing import site still works |
| **7 api tests failed after gating, and every one was CORRECT.** They assert merchandising and experience behaviour for a tenant that now had no entitlements. Fixed by provisioning `rules`, `cms`, `semantic` in the api fixture -- **not** by defaulting every tenant to all-on, which would have deleted the feature to make the tests pass |
| 🔴 **The plan skipped its own gating test.** Task 3 Step 1 specified `test_pipeline_from_resolution.py` and the execution jumped to the implementation. Without it, gating would have been proven only by a fixture -- the suite would have shown capabilities being *provisioned*, never *withheld*. Written afterwards, against a tenant with zero rows, including "two tenants get different pipelines from one process", which is the property the whole framework exists for and which was impossible before |
| **`query.compose` tripped the reachability guard** between Task 1 and Task 3, exactly as expected: it had no production importer until `deps.py` used it |

### `spell` is knowingly unclaimed

`spell` is an optional SLOT that no capability declares, so it is provided
unconditionally. `test_no_optional_slot_is_orphaned` asserts the unclaimed set is
exactly `{"spell"}` -- so a second orphan cannot appear unnoticed, and this one is
recorded as a decision rather than an oversight.

### What is NOT done

`GET /capabilities` still hand-writes `QUERY_MODES` and `UNSUPPORTED`. A disabled
capability's endpoint still answers normally rather than 404. There is no
`/architecture`, and `diag` does not name the effective capabilities. All Plan 4.
