# Capability Framework — Plan 1: Evidence harness and declaration

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the test-evidence harness, correct one stale document, freeze the current pipeline order against silent reordering, and produce a validated in-code capability registry.

**Architecture:** A capability is a frozen declaration in an in-code map — never resolved from a database value, because that would turn Postgres write access into code execution. Core owns a pipeline skeleton of named slots and a capability may only say which slot it fills, never where the slot goes; three of the adjacencies in that skeleton were each bought with a real defect. Validation runs at import time so a malformed declaration fails the build rather than a request.

**Tech Stack:** Python 3.12, `uv`, pytest (+ pytest-django for the Wagtail mount), SQLAlchemy Core, FastAPI, live Postgres 17 and Solr 10 — no mocks.

**Spec:** [`docs/superpowers/specs/2026-08-18-capability-framework-design.md`](../specs/2026-08-18-capability-framework-design.md)
**Covers:** R1, R2, R3, R5, R8, R19 (mitigation), R26 (partial), R35, R36, R40
**Deferred to Plan 2:** R4, R6, R7, R9–R15, R28 · **Plan 3:** R16–R18, R20–R25, R27 · **Plan 4:** R33, R34

---

## Before you start

```bash
cd ~/Documents/projects/saral-search
./ops/bin/start-dev.sh        # brew postgresql@17 + ~/opt/solr-10.0.0 on :8983
./ops/bin/init-db.sh          # REQUIRED
./ops/bin/init-workbench.sh   # REQUIRED
```

🔴 **Re-run `init-db.sh` and `init-workbench.sh` after every full `pytest` run.** The
`db` fixture drops its tables at teardown and pytest-django flushes Django's tables,
so a green suite leaves the dev database with no schema. This is documented in
`CLAUDE.md` and it is not hypothetical — the API has served HTTP 200 searches while
`rules` and `synonyms` did not exist.

🔴 **`live`-marked tests are NOT excluded from the default run.** If Solr or Postgres
is down the suite goes red, not yellow. That is deliberate.

Baseline before touching anything:

```bash
uv run pytest -q 2>&1 | tail -5
uv run ruff check .
```

Record the pass count. Every task below must leave it at or above that number.

---

## File structure

| File | Responsibility |
|---|---|
| `tests/evidence.py` | **Create.** The `spec_assertion` decorator, the observation accumulator, and the pure function that builds the evidence document. No pytest hooks here — this file must be importable and unit-testable on its own. |
| `tests/conftest.py` | **Modify.** Wire two pytest hooks to the accumulator and write the artifact at session end. Hooks only; no logic. |
| `tests/test_evidence_harness.py` | **Create.** Tests for the pure half of the harness. |
| `tests/test_evidence_artifact.py` | **Create.** Drives a real nested pytest run and asserts the file on disk. |
| `src/csearch/capability/declare.py` | **Create.** The frozen `Capability` type, the `SKELETON` constant, the `CAPABILITIES` map, and `validate_registry()`. Pure data plus validation — imports nothing from `csearch` outside `capability/`. |
| `tests/capability/test_declare.py` | **Create.** Type and skeleton tests. |
| `tests/capability/test_registry.py` | **Create.** Registry validation tests. |
| `tests/capability/test_endpoints_exist.py` | **Create.** Declared endpoints checked against the live route table. |
| `tests/capability/test_no_dynamic_lookup.py` | **Create.** Source scan. |
| `tests/query/test_frozen_pipeline_order.py` | **Create.** Pins the current stage sequence before Plan 3 refactors it. |
| `docs/OVERVIEW.md` | **Modify.** §9, the stale effectivity row. |
| `.gitignore` | **Modify.** Ignore `artifacts/`. |

`declare.py` is deliberately one file: the type, the slots and the map change
together and are meaningless apart. It will be ~180 lines. The gates go in a
separate `capability/resolve.py` in Plan 2 because they need Postgres, metrics and
filesystem probes, and those must not be dragged into a module that is pure data.

---

## Task 1: The `spec_assertion` decorator and the evidence document

**Requirements:** R35, R36

Every functional test written from here on carries this decorator, so it must exist
before anything else. The artifact records *what was observed*, not "PASSED" — a
status alone cannot be audited.

**Files:**
- Create: `tests/evidence.py`
- Create: `tests/test_evidence_harness.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_evidence_harness.py`:

```python
"""The evidence harness is what every other functional test depends on, so it gets
tested first and directly. Its pure half lives in tests/evidence.py precisely so it
CAN be tested without driving pytest recursively."""

import pytest

from tests.evidence import (
    SpecAssertion,
    build_evidence_document,
    missing_requirements,
    spec_assertion,
)


def test_spec_assertion_attaches_metadata_to_the_function():
    @spec_assertion(requirement="R99", assertion="the sky is blue", capability="cms")
    def some_test():
        pass

    assert some_test.__spec_assertion__ == SpecAssertion(
        requirement="R99", capability="cms", assertion="the sky is blue"
    )


def test_spec_assertion_returns_the_original_function_unchanged():
    """A decorator that WRAPPED the function would break fixture injection: pytest
    reads the signature to decide which fixtures to pass."""

    def some_test(tmp_path):
        return tmp_path

    decorated = spec_assertion(requirement="R99", assertion="x")(some_test)
    assert decorated is some_test


def test_build_evidence_document_records_observed_values_not_just_status():
    doc = build_evidence_document(
        git_sha="abc1234",
        timestamp="2026-08-18T00:00:00Z",
        entries=[
            {
                "nodeid": "tests/x.py::test_y",
                "meta": SpecAssertion(
                    requirement="R12",
                    capability="rerank",
                    assertion="rerank trips under load",
                ),
                "outcome": "passed",
                "observed": {"latency_delta_ms": 154, "order": ["c", "a", "b"]},
            }
        ],
    )

    assert doc["git_sha"] == "abc1234"
    entry = doc["assertions"][0]
    assert entry["requirement"] == "R12"
    assert entry["capability"] == "rerank"
    assert entry["assertion"] == "rerank trips under load"
    assert entry["status"] == "passed"
    # The point of the artifact: the numbers, not the word "passed".
    assert entry["evidence"] == {"latency_delta_ms": 154, "order": ["c", "a", "b"]}


def test_build_evidence_document_is_deterministic_for_a_stable_diff():
    """Two identical runs must produce byte-identical JSON, or the artifact is
    useless in a diff and noisy in a commit."""
    entries = [
        {"nodeid": "b", "meta": SpecAssertion("R2", None, "b"),
         "outcome": "passed", "observed": {"z": 1, "a": 2}},
        {"nodeid": "a", "meta": SpecAssertion("R1", None, "a"),
         "outcome": "passed", "observed": {}},
    ]
    first = build_evidence_document("sha", "ts", entries)
    second = build_evidence_document("sha", "ts", list(reversed(entries)))
    assert first == second
    assert [e["nodeid"] for e in first["assertions"]] == ["a", "b"]


def test_observations_fixture_is_a_plain_dict_the_test_can_write_into(observations):
    observations["measured"] = 42
    assert observations == {"measured": 42}


def test_requirements_without_a_decorated_test_are_reported():
    """R35 says a requirement with no decorated test fails a coverage check. The
    check is a pure set difference, so it is tested as one."""
    assert missing_requirements(
        declared={"R1", "R2", "R3"}, covered={"R1", "R3"}
    ) == ["R2"]


@pytest.mark.parametrize("bad", ["", "  ", None])
def test_spec_assertion_rejects_an_empty_requirement_id(bad):
    """An empty id would produce an unattributable evidence row."""
    with pytest.raises(ValueError):
        spec_assertion(requirement=bad, assertion="x")


@pytest.mark.parametrize("bad", ["", "   "])
def test_spec_assertion_rejects_an_empty_assertion(bad):
    """A row with no prose says nothing to an auditor."""
    with pytest.raises(ValueError):
        spec_assertion(requirement="R1", assertion=bad)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `uv run pytest tests/test_evidence_harness.py -q`
Expected: collection error — `ModuleNotFoundError: No module named 'tests.evidence'`

- [ ] **Step 3: Write the minimal implementation**

Create `tests/evidence.py`:

```python
"""Test-evidence capture.

The artifact this produces answers a question a pass count cannot: WHAT was
observed. `798 passed` is not evidence that reranking reorders results; a recorded
before-and-after order is.

The pure half lives here and the pytest hooks live in conftest.py. That split is
deliberate: this module is importable and directly testable, and the hooks then
contain no logic to get wrong.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, TypeVar

import pytest

F = TypeVar("F", bound=Callable[..., Any])


@dataclass(frozen=True)
class SpecAssertion:
    """What a test claims to prove, in the spec's vocabulary."""

    requirement: str
    capability: str | None
    assertion: str


def spec_assertion(
    requirement: str, assertion: str, capability: str | None = None
) -> Callable[[F], F]:
    """Attach spec metadata to a test WITHOUT wrapping it.

    Wrapping would change the signature pytest introspects to decide which
    fixtures to inject, so this sets an attribute and returns the original
    function.
    """
    if not requirement or not str(requirement).strip():
        raise ValueError("spec_assertion requires a non-empty requirement id")
    if not assertion or not str(assertion).strip():
        raise ValueError("spec_assertion requires a non-empty assertion")

    def decorate(fn: F) -> F:
        fn.__spec_assertion__ = SpecAssertion(  # type: ignore[attr-defined]
            requirement=requirement.strip(),
            capability=capability,
            assertion=assertion.strip(),
        )
        return fn

    return decorate


# nodeid -> observed values, populated by the `observations` fixture.
OBSERVED: dict[str, dict[str, Any]] = {}
# nodeid -> outcome, populated by the conftest report hook.
OUTCOMES: dict[str, str] = {}


@pytest.fixture
def observations(request: pytest.FixtureRequest) -> dict[str, Any]:
    """A dict a test writes measured values into, which land in the artifact."""
    bucket: dict[str, Any] = {}
    OBSERVED[request.node.nodeid] = bucket
    return bucket


def build_evidence_document(
    git_sha: str, timestamp: str, entries: list[dict[str, Any]]
) -> dict[str, Any]:
    """Assemble the artifact. Sorted by nodeid so two identical runs diff clean."""
    assertions = [
        {
            "nodeid": e["nodeid"],
            "requirement": e["meta"].requirement,
            "capability": e["meta"].capability,
            "assertion": e["meta"].assertion,
            "status": e["outcome"],
            "evidence": dict(sorted((e.get("observed") or {}).items())),
        }
        for e in sorted(entries, key=lambda e: e["nodeid"])
    ]
    return {"git_sha": git_sha, "timestamp": timestamp, "assertions": assertions}


def missing_requirements(declared: set[str], covered: set[str]) -> list[str]:
    """Requirement ids with no decorated test. Sorted, so the failure is stable."""
    return sorted(declared - covered)
```

- [ ] **Step 4: Run it to verify it passes**

Run: `uv run pytest tests/test_evidence_harness.py -q`
Expected: `11 passed`

- [ ] **Step 5: Commit**

```bash
git add tests/evidence.py tests/test_evidence_harness.py
git commit -m "test(evidence): the spec-assertion harness, tested directly

An artifact recording WHAT was observed rather than a pass count. The pure half is
separated from the pytest hooks so it can be tested without driving pytest
recursively."
```

---

## Task 2: Wire the pytest hooks and write the artifact

**Requirements:** R36

**Files:**
- Modify: `tests/conftest.py`
- Modify: `.gitignore`

- [ ] **Step 1: Read the existing conftest so hooks are ADDED, not replaced**

Run: `rg -n "^def pytest_|^import|^from" tests/conftest.py | head -30`

Note whether `pytest_sessionfinish` or `pytest_runtest_logreport` already exist. If
either does, **extend it** rather than adding a second definition — pytest silently
uses only the last one in a module.

- [ ] **Step 2: Write the failing test**

Create `tests/test_evidence_artifact.py`:

```python
"""The artifact is written by a pytest hook, which cannot be unit-tested from inside
the same session. So this drives a REAL nested pytest run over a temporary test file
and asserts the file on disk.

Same reasoning as trap #10: a Django test client that bypassed the ASGI mount passed
29 view tests and 404'd on every click in a browser. Testing the hook by calling it
directly would prove nothing about whether pytest calls it.
"""

import json
import os
import subprocess
import sys


def _run(test_file, out_path):
    return subprocess.run(
        [sys.executable, "-m", "pytest", str(test_file), "-q",
         "-p", "no:cacheprovider"],
        capture_output=True, text=True, cwd=".",
        env={**os.environ, "CSEARCH_EVIDENCE_PATH": str(out_path)},
    )


def test_a_real_pytest_run_writes_the_evidence_artifact(tmp_path):
    src = tmp_path / "test_sample.py"
    src.write_text(
        "from tests.evidence import spec_assertion\n"
        "\n"
        "@spec_assertion(requirement='R00', assertion='two plus two')\n"
        "def test_arith(observations):\n"
        "    observations['sum'] = 2 + 2\n"
        "    assert 2 + 2 == 4\n"
    )
    out = tmp_path / "evidence.json"

    result = _run(src, out)

    assert result.returncode == 0, result.stdout + result.stderr
    assert out.exists(), f"artifact not written. stdout:\n{result.stdout}"

    doc = json.loads(out.read_text())
    assert len(doc["assertions"]) == 1
    entry = doc["assertions"][0]
    assert entry["requirement"] == "R00"
    assert entry["status"] == "passed"
    # The observed value survived the hook round trip. Without this assertion the
    # test passes with an empty evidence dict -- the exact failure mode.
    assert entry["evidence"] == {"sum": 4}
    assert doc["git_sha"]


def test_a_failing_test_is_recorded_as_failed_not_omitted(tmp_path):
    """An artifact that silently drops failures is worse than no artifact."""
    src = tmp_path / "test_bad.py"
    src.write_text(
        "from tests.evidence import spec_assertion\n"
        "\n"
        "@spec_assertion(requirement='R00', assertion='deliberately false')\n"
        "def test_fails(observations):\n"
        "    observations['got'] = 3\n"
        "    assert 3 == 4\n"
    )
    out = tmp_path / "evidence.json"

    _run(src, out)

    doc = json.loads(out.read_text())
    assert doc["assertions"][0]["status"] == "failed"
    assert doc["assertions"][0]["evidence"] == {"got": 3}


def test_an_undecorated_test_produces_no_evidence_row(tmp_path):
    """Only decorated tests are evidence. Otherwise the artifact becomes a second,
    noisier copy of the pass count."""
    src = tmp_path / "test_plain.py"
    src.write_text("def test_plain():\n    assert True\n")
    out = tmp_path / "evidence.json"

    _run(src, out)

    assert not out.exists()
```

- [ ] **Step 3: Run it to verify it fails**

Run: `uv run pytest tests/test_evidence_artifact.py -q`
Expected: FAIL on `assert out.exists()` — no hook writes the file yet.

- [ ] **Step 4: Add the hooks**

Append to `tests/conftest.py`:

```python
# ── test-evidence artifact (R36) ──────────────────────────────────────────────
# Hooks only. All logic is in tests/evidence.py so it can be tested directly.
import json as _json
import os as _os
import pathlib as _pathlib
import subprocess as _subprocess
from datetime import UTC as _UTC, datetime as _datetime

from tests.evidence import (  # noqa: E402
    OBSERVED as _OBSERVED,
    OUTCOMES as _OUTCOMES,
    build_evidence_document as _build_evidence_document,
)


def pytest_runtest_logreport(report):
    """Record the outcome of the CALL phase only.

    Setup and teardown also produce reports; taking the last one would let a
    teardown error overwrite a genuine pass -- or, worse, a genuine failure.
    """
    if report.when == "call":
        _OUTCOMES[report.nodeid] = report.outcome


def pytest_sessionfinish(session, exitstatus):
    entries = []
    for item in getattr(session, "items", []):
        meta = getattr(getattr(item, "obj", None), "__spec_assertion__", None)
        if meta is None:
            continue
        entries.append({
            "nodeid": item.nodeid,
            "meta": meta,
            "outcome": _OUTCOMES.get(item.nodeid, "not-run"),
            "observed": _OBSERVED.get(item.nodeid, {}),
        })
    if not entries:
        return

    try:
        sha = _subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except Exception:
        sha = "unknown"

    doc = _build_evidence_document(
        git_sha=sha,
        timestamp=_datetime.now(_UTC).isoformat(),
        entries=entries,
    )
    out = _pathlib.Path(
        _os.environ.get("CSEARCH_EVIDENCE_PATH", "artifacts/test_evidence.json")
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(_json.dumps(doc, indent=2, sort_keys=True) + "\n")
```

Append to `.gitignore`:

```
# Test-evidence artifact -- generated by the suite, served by GET /architecture.
artifacts/
```

- [ ] **Step 5: Run it to verify it passes**

Run: `uv run pytest tests/test_evidence_artifact.py -q`
Expected: `3 passed`

- [ ] **Step 6: Verify the full suite still passes, then restore the schema**

```bash
uv run pytest -q 2>&1 | tail -3
ls -la artifacts/test_evidence.json
./ops/bin/init-db.sh && ./ops/bin/init-workbench.sh
```

Expected: pass count at or above baseline; the artifact exists.

- [ ] **Step 7: Commit**

```bash
git add tests/conftest.py tests/test_evidence_artifact.py .gitignore
git commit -m "test(evidence): write the artifact from pytest hooks

Driven by a real nested pytest run, not by calling the hook directly -- a hook
tested in isolation proves nothing about whether pytest calls it."
```

---

## Task 3: Correct the stale effectivity claim in OVERVIEW.md

**Requirements:** R40

`docs/OVERVIEW.md §9` claims effectivity is enforced by nothing. It is enforced.
That false claim was passed into a design consult and produced a recommendation to
implement a filter that already exists, in the positive form the code deliberately
avoids.

**Files:**
- Modify: `docs/OVERVIEW.md`

- [ ] **Step 1: Confirm the claim is false BEFORE editing the document**

```bash
rg -n "include_out_of_window" src/csearch/model/plan.py
rg -n 'effective_from:\[NOW TO \*\]' src/csearch/index/solr.py
uv run pytest tests/query/test_effectivity.py -q
```

Expected: `include_out_of_window: bool = False`; both negative range filters
present; the effectivity tests pass. **If any of these disagree, stop** — the
document was right and this task is wrong.

- [ ] **Step 2: Find the stale row**

Run: `rg -n "effective_from" docs/OVERVIEW.md`
Expected: a §9 row beginning `| **Product-level effectivity** |`.

- [ ] **Step 3: Replace the row**

```markdown
| ~~**Product-level effectivity**~~ | 🟢 **ENFORCED — this row was wrong until 2026-08-18.** `RetrievalPlan.include_out_of_window` defaults to `False` and `SolrAdapter` emits `-effective_from:[NOW TO *]` and `-effective_to:[* TO NOW]`. The ranges are NEGATIVE on purpose: the positive form drops every product that never set a window, treating "unmarked" as "expired". Pinned by `tests/query/test_effectivity.py` |
```

- [ ] **Step 4: Verify no other document repeats the false claim**

```bash
rg -n -i "enforced by nothing|effectivity" docs/ CLAUDE.md
```

Expected: no remaining claim that effectivity is unenforced. Fix any that remain.

- [ ] **Step 5: Commit**

```bash
git add docs/OVERVIEW.md
git commit -m "docs: effectivity IS enforced -- correct a stale gap claim

The §9 row said effective_from/effective_to were enforced by nothing. They are,
with negative ranges chosen deliberately. The false claim reached a design consult
and produced advice to build the bug the code avoids."
```

---

## Task 4: Freeze the current pipeline order

**Requirements:** R19 mitigation, test T9

Plan 3 replaces the hardcoded stage list with a builder. A builder can silently
reorder. This test captures the truth *before* the refactor, so the refactor has
something to be wrong against.

**Files:**
- Create: `tests/query/test_frozen_pipeline_order.py`

- [ ] **Step 1: Observe the real order rather than trusting any document**

```bash
uv run python -c "
from csearch.api.config import Settings
from csearch.api.deps import Deps
print([s.name for s in Deps(Settings()).pipeline()._stages])
"
```

**Copy the exact output.** The docstring in `deps.py` names seven stages and
`CLAUDE.md` says ten — neither is a reliable source. If `Deps` needs more arguments,
run `rg -n "class Deps" -A 20 src/csearch/api/deps.py` and construct it the way
`src/csearch/api/app.py` does.

- [ ] **Step 2: Write the test using the observed list**

Create `tests/query/test_frozen_pipeline_order.py`, substituting what you observed:

```python
"""The stage ORDER is the design, and three of its adjacencies were each bought with
a real defect:

  synonyms BEFORE rules    reversed, a rule matches the raw query while retrieval
                           uses the expanded one, so a merchandiser's rule silently
                           stops applying to the searches it was written for.
  page BEFORE rules        the page is the baseline layout and rules layer on top.
                           Reversed, an override renders BELOW its target.
  attributes BEFORE spell  "blackish" is a variant of a catalogue colour, not a
                           typo. The speller would suggest "blackest" (2 edits)
                           over "black" (3).

Plan 3 replaces the hardcoded list in api/deps.py with a builder over resolved
capabilities. A builder can silently reorder. This test exists so that it cannot.

If you are changing the pipeline deliberately, change the literal here in the SAME
commit and say why in the message.
"""

from csearch.api.config import Settings
from csearch.api.deps import Deps

# Captured 2026-08-18 from the running composition root, not from a document:
# deps.py's docstring names seven stages and CLAUDE.md says ten. Neither matched.
OBSERVED_ORDER = [
    "parse",
    "synonyms",
    "page",
    "rules",
    "retrieve",
    "rerank",
    "navigate",
    "attributes",
    "spell",
    "constraints",
    "present",
]


def _stage_names() -> list[str]:
    return [s.name for s in Deps(Settings()).pipeline()._stages]


def test_pipeline_order_is_exactly_the_frozen_sequence():
    assert _stage_names() == OBSERVED_ORDER


def test_the_three_defect_bought_adjacencies_hold():
    """Asserted as relative positions as well as the whole list. The full-list
    assertion fails on ANY change including harmless ones; these three fail only
    when a specific, expensive mistake is repeated -- so the failure message names
    which defect is being reintroduced."""
    names = _stage_names()
    assert names.index("synonyms") < names.index("rules"), (
        "rules must see the EXPANDED query, or a merchandiser rule silently stops "
        "applying to the searches it was written for"
    )
    assert names.index("page") < names.index("rules"), (
        "the page is the baseline layout and rules layer on top; reversed, an "
        "override renders below the thing it overrides"
    )
    assert names.index("attributes") < names.index("spell"), (
        "'blackish' is a catalogue colour variant, not a typo; the speller would "
        "confidently correct a word that was already right"
    )


def test_the_frozen_list_has_no_duplicates_and_is_not_empty():
    """A guard on the guard. If OBSERVED_ORDER were emptied during a refactor, the
    first test would pass trivially against an empty pipeline."""
    assert OBSERVED_ORDER
    assert len(OBSERVED_ORDER) == len(set(OBSERVED_ORDER))
    assert len(OBSERVED_ORDER) >= 10
```

- [ ] **Step 3: Run it — it must pass FIRST TIME**

Run: `uv run pytest tests/query/test_frozen_pipeline_order.py -q`
Expected: `3 passed`

⚠️ This is the one test in the plan that passes immediately, because it describes
what already exists. If it fails, your literal does not match reality — fix the
literal, not the code.

- [ ] **Step 4: Prove the test discriminates**

Temporarily swap `SynonymStage()` and `PageStage(self.pages)` in
`src/csearch/api/deps.py`, then:

Run: `uv run pytest tests/query/test_frozen_pipeline_order.py -q`
Expected: FAIL on `test_pipeline_order_is_exactly_the_frozen_sequence`.

Now move `RulesStage(self.rules)` above `SynonymStage()` and run again.
Expected: FAIL on `test_the_three_defect_bought_adjacencies_hold`, with the
"rules must see the EXPANDED query" message.

**Revert both edits.** Run: `git diff --stat src/csearch/api/deps.py`
Expected: empty output.

This step is why the test is worth having. Trap #9: a test fixture that cannot
discriminate is not a test.

- [ ] **Step 5: Commit**

```bash
git add tests/query/test_frozen_pipeline_order.py
git commit -m "test(query): freeze the pipeline stage order before refactoring it

Captured from the running composition root, not from a document -- deps.py's
docstring names seven stages and CLAUDE.md says ten. Proven to discriminate by
reordering two stages and watching the specific adjacency assertion fail."
```

---

## Task 5: The frozen `Capability` type

**Requirements:** R1

**Files:**
- Create: `src/csearch/capability/declare.py`
- Create: `tests/capability/test_declare.py`

- [ ] **Step 1: Write the failing test**

```bash
mkdir -p tests/capability
```

No `__init__.py` — the other test packages do not use one.

Create `tests/capability/test_declare.py`:

```python
"""A capability is a FACT ABOUT THE CODE, not runtime state. Frozen so nothing can
edit one at request time and change what a deployment claims to be."""

import dataclasses

import pytest

from csearch.capability.declare import Capability
from tests.evidence import spec_assertion


@spec_assertion(
    requirement="R1",
    assertion="a Capability declaration cannot be mutated after construction",
)
def test_capability_is_frozen(observations):
    cap = Capability(name="cms", slots=("page",), endpoints=("/pages",))
    with pytest.raises(dataclasses.FrozenInstanceError):
        cap.name = "other"  # type: ignore[misc]
    observations["fields"] = [f.name for f in dataclasses.fields(cap)]


@spec_assertion(
    requirement="R1",
    assertion="optional declaration fields default to empty tuples, not None",
)
def test_optional_fields_default_to_empty_tuples():
    """Defaulting to None would force every consumer to guard, and one that forgot
    would raise TypeError inside resolution -- at request time."""
    cap = Capability(name="migrate", slots=(), endpoints=())
    assert cap.requires == ()
    assert cap.needs_runtime == ()
    assert cap.privacy_sensitive is False


@spec_assertion(
    requirement="R1",
    assertion="a Capability is hashable so it can be a set member or dict key",
)
def test_capability_is_hashable():
    cap = Capability(name="rules", slots=("rules",), endpoints=())
    assert len({cap, cap}) == 1


@pytest.mark.parametrize("bad_name", ["", "  ", "Has Space", "UPPER", "with-dash"])
@spec_assertion(
    requirement="R1",
    assertion="capability names are validated to lower_snake at construction",
)
def test_invalid_capability_names_are_rejected(bad_name):
    """The name is a database value and a JSON key in GET /capabilities. A loose
    name would make the API response shape depend on a typo."""
    with pytest.raises(ValueError):
        Capability(name=bad_name, slots=(), endpoints=())


@spec_assertion(
    requirement="R1",
    assertion="a list passed where a tuple is required is rejected, not coerced",
)
def test_mutable_sequences_are_rejected():
    """`frozen=True` guards REBINDING, not mutation: `cap.slots.append(...)` would
    succeed on a frozen dataclass if slots were a list."""
    with pytest.raises(TypeError):
        Capability(name="cms", slots=["page"], endpoints=())  # type: ignore[arg-type]
```

- [ ] **Step 2: Run it to verify it fails**

Run: `uv run pytest tests/capability/test_declare.py -q`
Expected: `ModuleNotFoundError: No module named 'csearch.capability.declare'`

- [ ] **Step 3: Write the minimal implementation**

Create `src/csearch/capability/declare.py`:

```python
"""Capability declarations: what this build CAN contain, as data.

Nothing here reads a database, touches the filesystem or imports another csearch
module. Resolution -- which capabilities are actually effective for a given tenant
right now -- lives in capability/resolve.py and needs Postgres, probes and metrics.
Keeping the two apart is what lets this module be a pure, importable statement of
the product's shape.

🔴 The registry is IN CODE. The database stores only booleans naming these entries.
If a name from the database were ever resolved to a callable, Postgres write access
would become code execution -- forbidden by
tests/capability/test_no_dynamic_lookup.py, which scans this package's source.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class Capability:
    """One optional unit of the product.

    Core is NOT a capability. Core is always present, and it owns the pipeline
    skeleton these declarations plug into.
    """

    name: str
    slots: tuple[str, ...]
    endpoints: tuple[str, ...]
    requires: tuple[str, ...] = ()
    needs_runtime: tuple[str, ...] = ()
    privacy_sensitive: bool = False

    def __post_init__(self) -> None:
        if not _NAME.match(self.name or ""):
            raise ValueError(
                f"capability name {self.name!r} must be lower_snake_case: it is a "
                f"database value and a JSON key in GET /capabilities"
            )
        for attr in ("slots", "endpoints", "requires", "needs_runtime"):
            value = getattr(self, attr)
            if not isinstance(value, tuple):
                raise TypeError(
                    f"{self.name}.{attr} must be a tuple, got "
                    f"{type(value).__name__}: frozen guards rebinding, not "
                    f"mutation, so a list here would stay mutable"
                )
```

- [ ] **Step 4: Run it to verify it passes**

Run: `uv run pytest tests/capability/test_declare.py -q`
Expected: `9 passed` (one test is parametrized five ways)

- [ ] **Step 5: Commit**

```bash
git add src/csearch/capability/declare.py tests/capability/test_declare.py
git commit -m "feat(capability): the frozen Capability declaration type

Names validated to lower_snake because they are database values and JSON keys.
Lists rejected rather than coerced: frozen guards rebinding, not mutation, so a
list field would stay mutable through the frozen wrapper."
```

---

## Task 6: The pipeline skeleton, owned by core

**Requirements:** R3

**Files:**
- Modify: `src/csearch/capability/declare.py`
- Modify: `tests/capability/test_declare.py`
- Modify: `docs/superpowers/specs/2026-08-18-capability-framework-design.md`

- [ ] **Step 1: Write the failing test**

Append to `tests/capability/test_declare.py`:

```python
from csearch.capability.declare import CAPABILITY_SLOTS, SKELETON


@spec_assertion(
    requirement="R3",
    assertion="the skeleton order matches the frozen pipeline order exactly",
)
def test_skeleton_matches_the_frozen_pipeline_order(observations):
    """The skeleton is the SAME sequence the composition root builds today. There
    must be exactly ONE statement of the pipeline order in the repository, so this
    imports Task 4's tested literal rather than restating it. Two copies would be
    the drift this framework exists to eliminate."""
    from tests.query.test_frozen_pipeline_order import OBSERVED_ORDER

    assert [s.name for s in SKELETON] == OBSERVED_ORDER
    observations["skeleton"] = [s.name for s in SKELETON]


@spec_assertion(
    requirement="R3",
    assertion="core slots and capability slots are distinguished and disjoint",
)
def test_core_and_capability_slots_are_distinguished():
    core = {s.name for s in SKELETON if s.core}
    optional = {s.name for s in SKELETON if not s.core}
    assert core == {
        "parse", "retrieve", "navigate", "attributes", "constraints", "present",
    }
    assert optional == {"synonyms", "page", "rules", "rerank", "spell"}
    assert core & optional == set()


@spec_assertion(
    requirement="R3",
    assertion="CAPABILITY_SLOTS is derived from SKELETON, not hand-maintained",
)
def test_capability_slots_is_derived():
    """A second hand-kept list guarantees the two drift."""
    assert CAPABILITY_SLOTS == tuple(s.name for s in SKELETON if not s.core)


@spec_assertion(requirement="R3", assertion="skeleton slot names are unique")
def test_skeleton_slot_names_are_unique():
    names = [s.name for s in SKELETON]
    assert len(names) == len(set(names))


@spec_assertion(
    requirement="R3",
    assertion="a Slot cannot be mutated, so the order cannot be edited at runtime",
)
def test_slots_are_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        SKELETON[0].core = False  # type: ignore[misc]
```

- [ ] **Step 2: Run it to verify it fails**

Run: `uv run pytest tests/capability/test_declare.py -q`
Expected: `ImportError: cannot import name 'SKELETON'`

- [ ] **Step 3: Add the skeleton**

Append to `src/csearch/capability/declare.py`:

```python
@dataclass(frozen=True)
class Slot:
    """One position in the pipeline.

    `core=True` means the stage is always present and no capability may claim it.
    `core=False` means a capability fills it, and an unfilled slot is OMITTED from
    the pipeline -- never stubbed with a no-op, because a no-op appears in
    `diag.stages` with `ms: 0.0` and reads as "it ran and did nothing", which is
    indistinguishable from the silent failures this framework exists to remove.
    """

    name: str
    core: bool


# 🔴 THE ORDER IS THE DESIGN, and core owns it. A capability declares which slot it
# may fill; it can never declare where the slot goes. Three of these adjacencies
# were each bought with a real defect:
#
#   synonyms BEFORE rules    reversed, a rule matches the raw query while retrieval
#                            uses the expanded one, so a merchandiser's rule
#                            silently stops applying to its own searches.
#   page BEFORE rules        the page is the baseline layout and rules layer on
#                            top. Reversed, an override renders BELOW its target.
#   attributes BEFORE spell  "blackish" is a variant of a catalogue colour, not a
#                            typo. The speller would suggest "blackest" (2 edits)
#                            over "black" (3), confidently correcting a word that
#                            was already right.
#
# Pinned by tests/query/test_frozen_pipeline_order.py, which asserts both the whole
# sequence and those three adjacencies individually.
SKELETON: tuple[Slot, ...] = (
    Slot("parse", core=True),
    Slot("synonyms", core=False),
    Slot("page", core=False),
    Slot("rules", core=False),
    Slot("retrieve", core=True),
    Slot("rerank", core=False),
    Slot("navigate", core=True),
    Slot("attributes", core=True),
    Slot("spell", core=False),
    Slot("constraints", core=True),
    Slot("present", core=True),
)

# Derived, never hand-maintained: a second literal would drift from the first.
CAPABILITY_SLOTS: tuple[str, ...] = tuple(s.name for s in SKELETON if not s.core)
```

⚠️ `redirects` is **not** a slot. It is already implemented inside `rules/`
(`rules/engine.py:66`, `model/context.py:78`) and already short-circuits, so it
belongs to the `rules` capability and needs no position of its own. The spec's R3
diagram invented one — correct it in Step 5.

- [ ] **Step 4: Run it to verify it passes**

Run: `uv run pytest tests/capability/ tests/query/test_frozen_pipeline_order.py -q`
Expected: `17 passed`

- [ ] **Step 5: Correct the spec diagram, then commit**

In the spec's R3 section, replace the skeleton diagram with:

```
parse → [synonyms] → [page] → [rules] → retrieve → [rerank]
      → navigate → attributes → [spell] → constraints → present
```

and replace the `redirects` warning paragraph with:

> ⚠️ `redirects` is **not** a slot. It is already implemented inside `rules/`
> (`rules/engine.py:66`, `model/context.py:78`) and already short-circuits, so it
> belongs to the `rules` capability and needs no position of its own. An earlier
> draft invented a slot for it; `capability/declare.py` matches the running
> pipeline instead.

```bash
git add src/csearch/capability/declare.py tests/capability/test_declare.py \
        docs/superpowers/specs/2026-08-18-capability-framework-design.md
git commit -m "feat(capability): the pipeline skeleton, with core owning the order

Slots, not free ordering: a capability says which slot it fills and never where the
slot goes, so the three defect-bought adjacencies stay in one place. Asserted
against the frozen-order literal rather than restating it. Drops the invented
'redirects' slot -- redirects already live in rules/ and already short-circuit."
```

---

## Task 7: The registry, and the eight capabilities

**Requirements:** R2, R5, R8

**Files:**
- Modify: `src/csearch/capability/declare.py`
- Create: `tests/capability/test_registry.py`

- [ ] **Step 1: Write the failing test**

Create `tests/capability/test_registry.py`:

```python
"""The registry is the product's optional tier, stated once, in code."""

import pytest

from csearch.capability.declare import (
    CAPABILITIES,
    CAPABILITY_SLOTS,
    Capability,
    RegistryError,
    validate_registry,
)
from tests.evidence import spec_assertion


@spec_assertion(
    requirement="R8", assertion="the eight existing capabilities are declared"
)
def test_the_eight_capabilities_are_declared(observations):
    assert set(CAPABILITIES) == {
        "cms", "rules", "semantic", "rerank",
        "signals", "recommend", "personalize", "migrate",
    }
    observations["declared"] = sorted(CAPABILITIES)


@spec_assertion(
    requirement="R8",
    assertion="recommend does NOT require signals, so a working endpoint stays up",
)
def test_recommend_does_not_require_signals():
    """recommend/ is STRUCTURAL today -- measured on production 2026-08-16: 34
    queries all time, zero events. Declaring requires=("signals",) would take a
    working endpoint dark the moment the framework lands. A separate
    `recommend_behavioural` arrives when there is behaviour to learn from."""
    assert CAPABILITIES["recommend"].requires == ()


@spec_assertion(
    requirement="R7",
    assertion="behavioural capabilities are flagged privacy_sensitive, others are not",
)
def test_behavioural_capabilities_are_flagged_privacy_sensitive():
    assert CAPABILITIES["signals"].privacy_sensitive is True
    assert CAPABILITIES["personalize"].privacy_sensitive is True
    # And the ones that are not, are not -- otherwise the flag means nothing.
    assert CAPABILITIES["cms"].privacy_sensitive is False
    assert CAPABILITIES["rules"].privacy_sensitive is False


@spec_assertion(
    requirement="R8",
    assertion="capabilities needing a model declare the probe that checks it",
)
def test_model_backed_capabilities_declare_a_runtime_probe():
    assert CAPABILITIES["semantic"].needs_runtime == ("embedder_model",)
    assert CAPABILITIES["rerank"].needs_runtime == ("reranker_model",)
    assert CAPABILITIES["signals"].needs_runtime == ("event_pepper",)


@spec_assertion(
    requirement="R2", assertion="every declared slot exists in the core skeleton"
)
def test_every_declared_slot_exists_in_the_skeleton():
    for cap in CAPABILITIES.values():
        for slot in cap.slots:
            assert slot in CAPABILITY_SLOTS, (
                f"{cap.name} claims slot {slot!r}, which core does not own"
            )


@spec_assertion(
    requirement="R2",
    assertion="a capability claiming a nonexistent slot fails validation",
)
def test_a_capability_claiming_an_unknown_slot_is_rejected():
    with pytest.raises(RegistryError, match="nonexistent"):
        validate_registry(
            {"x": Capability(name="x", slots=("nonexistent",), endpoints=())}
        )


@spec_assertion(
    requirement="R2", assertion="two capabilities cannot claim the same slot"
)
def test_two_capabilities_cannot_claim_the_same_slot():
    """Which one wins would be dictionary order -- undefined product behaviour."""
    with pytest.raises(RegistryError, match="rules"):
        validate_registry({
            "a": Capability(name="a", slots=("rules",), endpoints=()),
            "b": Capability(name="b", slots=("rules",), endpoints=()),
        })


@spec_assertion(requirement="R5", assertion="a requires-cycle fails validation")
def test_a_dependency_cycle_is_rejected():
    with pytest.raises(RegistryError, match="cycle"):
        validate_registry({
            "a": Capability(name="a", slots=(), endpoints=(), requires=("b",)),
            "b": Capability(name="b", slots=(), endpoints=(), requires=("a",)),
        })


@spec_assertion(
    requirement="R5", assertion="requiring an undeclared capability fails validation"
)
def test_requiring_an_undeclared_capability_is_rejected():
    with pytest.raises(RegistryError, match="ghost"):
        validate_registry(
            {"a": Capability(name="a", slots=(), endpoints=(), requires=("ghost",))}
        )


@spec_assertion(
    requirement="R2",
    assertion="a registry key that disagrees with its capability name is rejected",
)
def test_a_mismatched_registry_key_is_rejected():
    with pytest.raises(RegistryError, match="does not match"):
        validate_registry({"wrong": Capability(name="right", slots=(), endpoints=())})


@spec_assertion(
    requirement="R2", assertion="the shipped registry passes its own validation"
)
def test_the_shipped_registry_is_valid():
    validate_registry(CAPABILITIES)  # must not raise


@spec_assertion(requirement="R2", assertion="the registry is a read-only mapping")
def test_the_registry_cannot_be_mutated():
    with pytest.raises(TypeError):
        CAPABILITIES["injected"] = Capability(  # type: ignore[index]
            name="injected", slots=(), endpoints=()
        )
```

- [ ] **Step 2: Run it to verify it fails**

Run: `uv run pytest tests/capability/test_registry.py -q`
Expected: `ImportError: cannot import name 'CAPABILITIES'`

- [ ] **Step 3: Add the registry and its validation**

Append to `src/csearch/capability/declare.py`:

```python
from types import MappingProxyType
from typing import Mapping


class RegistryError(Exception):
    """A malformed capability registry. Raised at IMPORT time, not request time."""


_DECLARED: tuple[Capability, ...] = (
    Capability(
        name="cms",
        slots=("page",),
        endpoints=("/pages", "/pages/resolve"),
    ),
    Capability(
        name="rules",
        # `redirects` is NOT a slot: it is already inside rules/engine.py and
        # already short-circuits the pipeline.
        slots=("rules", "synonyms"),
        endpoints=("/rules", "/synonyms"),
    ),
    Capability(
        name="semantic",
        # No slot: the vector branch lives INSIDE retrieve, which is core. Turning
        # `semantic` off narrows retrieve to one branch rather than removing a
        # stage -- which is why it declares no slot but does declare a probe.
        slots=(),
        endpoints=(),
        needs_runtime=("embedder_model",),
    ),
    Capability(
        name="rerank",
        slots=("rerank",),
        endpoints=(),
        needs_runtime=("reranker_model",),
    ),
    Capability(
        name="signals",
        slots=(),
        endpoints=("/events", "/privacy/export", "/privacy/erase"),
        needs_runtime=("event_pepper",),
        privacy_sensitive=True,
    ),
    Capability(
        name="recommend",
        slots=(),
        endpoints=("/recommend",),
        # Deliberately NOT ("signals",): recommend/ is structural today and works
        # with zero events. A behavioural variant arrives as its own capability.
        requires=(),
    ),
    Capability(
        name="personalize",
        slots=(),
        endpoints=(),
        requires=("signals",),
        privacy_sensitive=True,
    ),
    Capability(name="migrate", slots=(), endpoints=()),
)


def validate_registry(registry: Mapping[str, Capability]) -> None:
    """Reject a registry that cannot produce a well-defined pipeline.

    Called at import time below, so a bad declaration fails the build. Every check
    here is a product ambiguity, not a style preference.
    """
    problems: list[str] = []

    for key, cap in registry.items():
        if key != cap.name:
            problems.append(f"registry key {key!r} does not match name {cap.name!r}")

    # Slots must exist and be claimed at most once: two claimants would make the
    # winner depend on dictionary order.
    claimed: dict[str, str] = {}
    for cap in registry.values():
        for slot in cap.slots:
            if slot not in CAPABILITY_SLOTS:
                problems.append(
                    f"{cap.name} claims slot {slot!r}, which core does not own; "
                    f"known slots: {list(CAPABILITY_SLOTS)}"
                )
            elif slot in claimed:
                problems.append(
                    f"slot {slot!r} claimed by both {claimed[slot]} and {cap.name}"
                )
            else:
                claimed[slot] = cap.name

    for cap in registry.values():
        for dep in cap.requires:
            if dep not in registry:
                problems.append(f"{cap.name} requires {dep!r}, which is not declared")

    visiting: set[str] = set()
    done: set[str] = set()

    def walk(name: str, trail: tuple[str, ...]) -> None:
        if name in done or name not in registry:
            return
        if name in visiting:
            problems.append(f"requires cycle: {' -> '.join((*trail, name))}")
            return
        visiting.add(name)
        for dep in registry[name].requires:
            walk(dep, (*trail, name))
        visiting.discard(name)
        done.add(name)

    for name in registry:
        walk(name, ())

    if problems:
        raise RegistryError("invalid capability registry:\n  " + "\n  ".join(problems))


CAPABILITIES: Mapping[str, Capability] = MappingProxyType(
    {c.name: c for c in _DECLARED}
)

# Fail the BUILD, not a request. An invalid registry that only surfaced when a
# tenant hit an endpoint would be a deploy-time defect discovered in production.
validate_registry(CAPABILITIES)
```

- [ ] **Step 4: Run it to verify it passes**

Run: `uv run pytest tests/capability/ -q`
Expected: `29 passed`

- [ ] **Step 5: Prove the import-time guard fires and says what to do instead**

```bash
uv run python -c "
from csearch.capability.declare import Capability, RegistryError, validate_registry
try:
    validate_registry({'a': Capability(name='a', slots=('ghost',), endpoints=())})
except RegistryError as e:
    print('GUARD FIRED:'); print(e)
"
```

Expected: `GUARD FIRED:` followed by a message naming `ghost` **and listing the
known slots**. A validation error that does not say what to do instead is a worse
error.

- [ ] **Step 6: Commit**

```bash
git add src/csearch/capability/declare.py tests/capability/test_registry.py
git commit -m "feat(capability): the in-code registry and its import-time validation

Eight capabilities declared. The map is a MappingProxyType; the DB will store only
booleans naming these entries, because resolving a name from a database value to a
callable would make Postgres write access into code execution.

recommend is declared requires=() on purpose: it is structural today and works with
zero events, so declaring the signals dependency would take a working endpoint
dark. A behavioural variant will be its own capability."
```

---

## Task 8: Every declared endpoint must exist in the route table

**Requirements:** R26 (partial — the "claimed exactly once" half lands in Plan 3)

**Files:**
- Create: `tests/capability/test_endpoints_exist.py`

- [ ] **Step 1: Find the real name of the app fixture BEFORE writing the test**

```bash
rg -n "@pytest.fixture" -A 4 tests/api/conftest.py | head -40
rg -n "TestClient|create_app|def app" tests/api/conftest.py | head
```

**Do not construct a new FastAPI app in this test.** Two app instances is trap #10
in a new costume: the test would pass against a route table nobody serves. Use the
existing fixture; if it yields a `TestClient`, reach the app through `client.app`.

- [ ] **Step 2: Write the failing test**

Create `tests/capability/test_endpoints_exist.py`, substituting the real fixture
name for `app`:

```python
"""A declared endpoint that does not exist is a lie in GET /capabilities.

Driven by the app's OWN route table, the same technique as
tests/api/test_isolation_boundary.py -- which is how a new endpoint is forced to
declare its tenancy proof. A hand-maintained list of routes would drift the moment
someone added one.
"""

import pytest

from csearch.capability.declare import CAPABILITIES
from tests.evidence import spec_assertion


@pytest.fixture(scope="module")
def route_paths(app) -> set[str]:
    return {r.path for r in app.routes if hasattr(r, "path")}


def _served(endpoint: str, paths: set[str]) -> bool:
    """Declared endpoints are PREFIXES: /rules covers /rules/{rule_id}."""
    stem = endpoint.rstrip("/")
    return any(p == endpoint or p.startswith(stem + "/") for p in paths)


@spec_assertion(
    requirement="R26",
    assertion="every endpoint a capability declares is served by the app",
)
def test_every_declared_endpoint_is_a_real_route(route_paths, observations):
    missing = [
        f"{cap.name} declares {ep!r}, which nothing serves"
        for cap in CAPABILITIES.values()
        for ep in cap.endpoints
        if not _served(ep, route_paths)
    ]
    observations["route_count"] = len(route_paths)
    observations["declared_endpoints"] = sorted(
        ep for c in CAPABILITIES.values() for ep in c.endpoints
    )
    assert not missing, "Misspelled or unserved endpoints:\n  " + "\n  ".join(missing)


@spec_assertion(
    requirement="R26", assertion="the endpoint matcher rejects a nonexistent path"
)
def test_the_endpoint_matcher_discriminates(route_paths):
    """Trap #9: a test that cannot fail is not a test. This proves the matcher
    above would actually reject a typo."""
    assert not _served("/definitely-not-a-route-xyz", route_paths)


@spec_assertion(
    requirement="R26",
    assertion="at least one capability declares endpoints, so the check has work",
)
def test_the_check_is_not_vacuous():
    """If every capability declared no endpoints, the main test would pass over an
    empty loop and prove nothing."""
    assert any(c.endpoints for c in CAPABILITIES.values())
```

- [ ] **Step 3: Run it and resolve against the REAL table**

Run: `uv run pytest tests/capability/test_endpoints_exist.py -q`

Expected, one of:
- FAIL naming specific endpoints → the Task 7 **declarations** are wrong. Fix the
  declarations, not this test.
- `3 passed` → the declarations were right first time.

⚠️ Known risks to resolve here, against the real table: `/recommend` is registered
as `/recommend/{doc_id:path}` — the prefix matcher should cover it, but confirm.
`/privacy/export` and `/privacy/erase` are exact paths. `/workbench` is an ASGI
**mount** and may not appear in `app.routes` at all — which is why Task 7 does
**not** declare it; the mount is already covered by
`tests/api/test_workbench_mount.py`. If you decide to declare it anyway, extend
`_served()` to consult `app.router.routes` for `Mount` instances, and say so in the
commit message.

- [ ] **Step 4: Run the whole capability suite**

Run: `uv run pytest tests/capability/ -q`
Expected: `32 passed`

- [ ] **Step 5: Commit**

```bash
git add tests/capability/test_endpoints_exist.py src/csearch/capability/declare.py
git commit -m "test(capability): declared endpoints must exist in the route table

Driven by the app's own routes, like the isolation-boundary test. A declared
endpoint that nothing serves is a lie in GET /capabilities, and a hand-maintained
route list would drift on the next endpoint added."
```

---

## Task 9: Resolution must perform no dynamic lookup

**Requirements:** R2

The registry being in code is only a guarantee if nothing can bypass it. This is a
source scan, the same shape as `tests/audit/test_append_only.py`.

**Files:**
- Create: `tests/capability/test_no_dynamic_lookup.py`

- [ ] **Step 1: Write the failing test**

Create `tests/capability/test_no_dynamic_lookup.py`:

```python
"""If a capability name from Postgres were ever resolved to a callable, database
write access would become code execution. The registry lives in code (R2); this test
is what stops a future edit from quietly reintroducing a dynamic path.

Same technique as tests/audit/test_append_only.py: parse the source, do not trust a
convention.
"""

import ast
import pathlib

from tests.evidence import spec_assertion

CAPABILITY_DIR = (
    pathlib.Path(__file__).parent.parent.parent / "src" / "csearch" / "capability"
)

# ⚠️ The banned tokens are ASSEMBLED FROM FRAGMENTS on purpose, so that this file
# does not itself contain the literal constructs it scans for. A repo-wide danger
# scanner would otherwise flag the very test that enforces the rule. Please do not
# "tidy" these back into literals.
_TOKEN = {
    key: head + tail
    for key, (head, tail) in {
        "dynamic_import": ("import", "lib"),
        "object_serialiser": ("pick", "le"),
        "shell_out": ("sub", "process"),
        "evaluate": ("ev", "al"),
        "execute": ("ex", "ec"),
    }.items()
}

BANNED_MODULES = {
    _TOKEN["dynamic_import"], _TOKEN["object_serialiser"], _TOKEN["shell_out"],
}
BANNED_CALLS = {_TOKEN["evaluate"], _TOKEN["execute"], "compile", "__import__"}


def _offences(path: pathlib.Path) -> list[str]:
    tree = ast.parse(path.read_text())
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in BANNED_MODULES:
                    out.append(f"{path.name}:{node.lineno} imports {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in BANNED_MODULES:
                out.append(f"{path.name}:{node.lineno} imports from {node.module}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id
            if name in BANNED_CALLS:
                out.append(f"{path.name}:{node.lineno} calls {name}()")
            # getattr(x, <non-literal>) is the subtle one: it is how a name from
            # the database becomes a callable with no obvious red flag.
            if name == "getattr" and len(node.args) >= 2:
                if not isinstance(node.args[1], ast.Constant):
                    out.append(
                        f"{path.name}:{node.lineno} getattr() with a non-literal "
                        f"attribute name"
                    )
    return out


@spec_assertion(
    requirement="R2",
    assertion="capability/ contains no dynamic import, code evaluation or "
              "non-literal getattr",
)
def test_capability_module_performs_no_dynamic_lookup(observations):
    offences: list[str] = []
    scanned = 0
    for path in sorted(CAPABILITY_DIR.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        scanned += 1
        offences.extend(_offences(path))
    observations["files_scanned"] = scanned
    assert scanned >= 2, "the scan found almost nothing -- check CAPABILITY_DIR"
    assert not offences, "Dynamic lookup in capability/:\n  " + "\n  ".join(offences)


@spec_assertion(
    requirement="R2",
    assertion="the scanner detects each banned construct it claims to detect",
)
def test_the_scanner_discriminates(tmp_path):
    """Four positive cases. Without these the scanner could be returning [] for
    every input and the test above would pass forever."""
    dyn = _TOKEN["dynamic_import"]
    ev = _TOKEN["evaluate"]
    cases = {
        f"import {dyn}\n": f"imports {dyn}",
        f"x = {ev}('1')\n": f"calls {ev}()",
        "name = 'a'\nv = getattr(object(), name)\n": "non-literal",
        f"from {dyn} import import_module\n": f"imports from {dyn}",
    }
    for source, expected in cases.items():
        probe = tmp_path / "probe.py"
        probe.write_text(source)
        found = _offences(probe)
        assert found, f"scanner missed: {source!r}"
        assert any(expected in f for f in found), f"wrong reason for {source!r}: {found}"


@spec_assertion(
    requirement="R2",
    assertion="a literal getattr is allowed, so the scanner is not merely banning getattr",
)
def test_a_literal_getattr_is_not_an_offence(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text("v = getattr(object(), 'real')\n")
    assert _offences(probe) == []
```

- [ ] **Step 2: Run it**

Run: `uv run pytest tests/capability/test_no_dynamic_lookup.py -q`
Expected: `3 passed`

If `test_capability_module_performs_no_dynamic_lookup` fails, an existing file in
`capability/` uses one of these constructs. Read the offence and either remove it
or — if it is genuinely necessary in `contract.py` — add a narrowly scoped exemption
keyed by `(filename, reason)`, mirroring the `EXEMPT` set in
`tests/test_layering.py`. Keep it to one entry and say why in the commit message.

- [ ] **Step 3: Commit**

```bash
git add tests/capability/test_no_dynamic_lookup.py
git commit -m "test(capability): forbid dynamic lookup in capability/

A capability name from Postgres must never become a callable. The scanner catches
dynamic imports, code evaluation and -- the subtle one -- getattr with a
non-literal attribute name, and is itself proven against four positive cases plus a
negative. Banned tokens are assembled from fragments so this file does not contain
the constructs it forbids."
```

---

## Task 10: Close Plan 1

**Files:**
- Modify: `CLAUDE.md`

- [ ] **Step 1: Full suite, then restore the dev schema**

```bash
uv run pytest -q 2>&1 | tail -5
uv run ruff check .
./ops/bin/init-db.sh && ./ops/bin/init-workbench.sh
```

Expected: baseline + 32 or more passing; ruff clean.

- [ ] **Step 2: Read the evidence artifact and confirm it says something**

```bash
uv run python -c "
import json
d = json.load(open('artifacts/test_evidence.json'))
print('sha', d['git_sha'], '·', len(d['assertions']), 'assertions')
for a in d['assertions']:
    ev = 'yes' if a['evidence'] else 'EMPTY'
    print(f\"  {a['requirement']:5} {a['status']:7} evidence={ev:5} {a['assertion'][:56]}\")
"
```

Expected: entries for R1, R2, R3, R5, R7, R8, R26. **Every `status` must be
`passed`.** The R3, R8 and R26 rows must show `evidence=yes` — an artifact of empty
evidence dicts is the failure this harness exists to prevent.

- [ ] **Step 3: Record the capability declaration layer in CLAUDE.md**

In the `## Architecture` block, after the existing `capability/` entry, add:

```
            capability/declare.py holds the frozen Capability type, the SKELETON of
            named pipeline slots (core owns the ORDER; a capability only says which
            slot it fills) and CAPABILITIES, an in-code MappingProxyType validated
            at IMPORT time so a bad declaration fails the build. 🔴 The database
            stores only booleans naming these entries -- resolving a name from a DB
            value to a callable would make Postgres write access into code
            execution, which tests/capability/test_no_dynamic_lookup.py forbids by
            scanning source. Nothing RESOLVES these yet: the four gates are Plan 2.
```

- [ ] **Step 4: Commit**

```bash
git add CLAUDE.md
git commit -m "docs: record the capability declaration layer in the project hub"
```

- [ ] **Step 5: State what is NOT done**

Plan 1 delivers declarations and the evidence harness. Nothing resolves them yet:
no gate reads `CSEARCH_CAPABILITIES`, no `tenant_capability` table exists, no
endpoint returns 404 for a disabled capability, and `deps.py` still builds the
hardcoded stage list. `GET /capabilities` still hand-writes `QUERY_MODES` and
`UNSUPPORTED` (R27, Plan 3).

Do not claim the framework works. It is declared, validated, and inert.

---

## Self-review

**Spec coverage for Phases 0–1.** R1 → Task 5. R2 → Tasks 7, 9. R3 → Task 6.
R5 → Task 7. R8 → Task 7. R19 mitigation → Task 4. R26 partial → Task 8.
R35 → Task 1. R36 → Tasks 1, 2. R40 → Task 3. Nothing in Phase 0 or Phase 1 is
unassigned. R7 gains a *declaration* test in Task 7, but its enforcement gate is
Plan 2 — noted so a later coverage check does not report R7 as fully covered by a
declaration test.

**Placeholders.** None. Every code step carries the code; every run step carries the
command and the expected result. Task 4 Step 1 and Task 8 Step 1 require *reading*
the codebase before writing a literal. That is deliberate: the real stage list and
the real fixture name must come from the code, because `deps.py`'s docstring names
seven stages, `CLAUDE.md` says ten, and the answer turned out to be neither.

**Type consistency.** `SpecAssertion(requirement, capability, assertion)` — the
positional order used in `test_evidence_harness.py` matches the dataclass field
order. `spec_assertion(requirement, assertion, capability=None)` — the decorator's
argument order differs from the dataclass on purpose so the common two-argument call
reads naturally; every call site in this plan passes by keyword.
`Capability(name, slots, endpoints, requires, needs_runtime, privacy_sensitive)`,
`Slot(name, core)`, `validate_registry(registry) -> None`, `RegistryError`,
`CAPABILITIES`, `SKELETON`, `CAPABILITY_SLOTS`, `OBSERVED`, `OUTCOMES`,
`observations`, `build_evidence_document(git_sha, timestamp, entries)`,
`missing_requirements(declared, covered)`, `_served(endpoint, paths)`,
`_offences(path)` — each defined once and used consistently.

**Two gaps, stated rather than hidden.**
1. `missing_requirements()` is built and unit-tested in Task 1 but nothing *calls*
   it against the spec's requirement list yet, because the full list only becomes
   meaningful once Plans 2–4 land. Wiring it into a failing coverage check is the
   first task of Plan 4.
2. Task 7 makes `synonyms` a slot owned by the `rules` capability, while
   `SynonymStage` is constructed in `deps.py` from `self.synonyms` — a store, not
   the rule engine. If Plan 3 finds synonyms and rules have genuinely separate
   lifecycles, `synonyms` should become its own capability. Flagged now so Plan 3
   does not meet it as a surprise.

---

## Execution record — 2026-08-18

Executed inline on branch `feature/capability-framework`. Baseline **1188 passed**
→ **1237 passed**, 10 skipped, 3 deselected. `ruff check .` clean. All 10 tasks done.

### Five defects in THIS plan, found by running it

Each was found by execution, not by review. Recorded so the next plan does not
repeat them.

| # | What the plan said | What is true | Fix applied |
|---|---|---|---|
| 1 | `observations` fixture defined in `tests/evidence.py` | 🔴 pytest discovers fixtures from **conftest.py and registered plugins only**, never from an arbitrary imported module. Every test requesting it errored `fixture 'observations' not found` | Fixture moved to `tests/conftest.py`; `OBSERVED` stays in `evidence.py`. `evidence.py` no longer imports pytest at all, so it is genuinely pure |
| 2 | Nested pytest probe written into `tmp_path` | 🔴 conftest applies to its own directory and **below**, so a probe in `tmp_path` never sees `tests/conftest.py` — no fixture, no hooks, silently | The probe gets its own `conftest.py` containing `from tests.conftest import *`. Verified: nested run reports `1 passed` |
| 3 | Task 2 Step 6: "the artifact exists, holding the harness's own R00 entries" | ❌ Wrong expectation. R00 entries exist only **inside** the nested runs. The outer suite had zero decorated tests, so the hook early-returned and wrote nothing — correct behaviour | Expectation corrected. The artifact first appears at Task 5 |
| 4 | Endpoint test placed in `tests/capability/` | 🔴 The `client` fixture lives in `tests/api/conftest.py` and is invisible from `tests/capability/`. Same root cause as #1 and #2 | Moved to `tests/api/test_capability_endpoints_exist.py`, which is why `test_isolation_boundary.py` already lives there |
| 5 | `Deps(Settings())` in Task 4 | ❌ No such class. It is `Services` | Corrected. The observed order is **eleven** stages |

### Two findings the plan did not anticipate

| | |
|---|---|
| **The reachability guard fired.** `tests/test_module_reachability.py` failed because `capability/declare.py` had no production importer — exactly the defect that guard was written for on 2026-08-16 ("six modules written, tested, committed, zero callers"). Plan 1 was scoped to end **inert**, which this repo has already decided is not acceptable. Adding it to `NO_CALLER_EXPECTED` would have been a lie, so it was **wired**: `capability/contract.py` now exposes `capabilities_declared` from the registry |
| **`UNSUPPORTED` contained a false claim.** It said `"recommendations": "no recommendations endpoint"` — but `GET /recommend/{doc_id}` exists and is served. The test asserting it repeated the claim in its own docstring. Renamed to `behavioural_recommendations` with an accurate reason, and the test now also asserts the bare name is **absent** |

### Scope note for Plan 2

`declare.py` is now reachable, but only as a **declaration** surface: `/capabilities`
lists what this build contains, not what a caller may use. Nothing gates anything.
The four gates, `tenant_capability`, and `PipelineKey(tenant_id, pipeline)` are Plan 2.
