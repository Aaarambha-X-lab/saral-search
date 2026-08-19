# Capability Framework — Plan 2: The four gates

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Turn the inert registry from Plan 1 into a resolver that answers, for a given tenant, which capabilities are actually effective right now — and says *why* each one is not.

**Architecture:** `effective = deployment ∩ tenant ∩ runtime ∩ health`, evaluated in that order so the reported reason is the most actionable. Gates live in `capability/resolve.py`, separate from `declare.py`, because they need Postgres, filesystem probes and metrics and those must not enter a module that is pure data. Nothing composes a pipeline yet — that is Plan 3.

**Tech Stack:** Python 3.12, `uv`, pytest, SQLAlchemy Core on the shared `fragments` metadata, live Postgres 17 — no mocks.

**Spec:** [`2026-08-18-capability-framework-design.md`](../specs/2026-08-18-capability-framework-design.md)
**Covers:** R6, R7, R9, R10, R11, R12, R13, R14, R15, R28
**Prior:** [Plan 1](2026-08-18-capability-framework-plan1-declaration.md) — R1, R2, R3, R5, R8, R35, R36, R40

---

## What Plan 1 established that this plan builds on

- `capability/declare.py`: frozen `Capability`, `Slot`, `SKELETON` (11 slots), `CAPABILITIES` (8, `MappingProxyType`), `validate_registry()` at import time.
- `tests/evidence.py` + conftest hooks: `spec_assertion`, `observations`, `artifacts/test_evidence.json`.
- 🔴 `tests/capability/test_no_dynamic_lookup.py` scans **the whole `capability/` package**. `resolve.py` lands inside it, so no `getattr` with a non-literal name, no dynamic import. Plan 1 already had to rewrite one line for this.
- 🔴 `tests/test_module_reachability.py` fails any module with no production importer. `resolve.py` must be reachable before this plan closes.

## The silent failure this plan removes, quoted from the code

`api/deps.py:122-138` today:

```python
self.embedder = None
self.reranker = None
if self.settings.semantic:
    model_dir = pathlib.Path(self.settings.model_dir)
    if (model_dir / "model.onnx").exists():        # ← a STAT, not an execution
        self.embedder = TextEmbedder(model_dir)
rerank_dir = pathlib.Path(self.settings.reranker_dir)
if (rerank_dir / "model.onnx").exists():
    self.reranker = CrossEncoderReranker(rerank_dir)
```

Two consequences, both real:

1. **Absent model → `RerankStage(None)` → the stage does nothing, silently.** A client sends `rerank: true`, gets HTTP 200 forever, and is never reranked.
2. **`settings.semantic` already exists** — an ad-hoc, deployment-level, single-capability flag. R9 generalises exactly this. Do not delete it in this plan; Plan 3 removes it when composition moves.

---

## File structure

| File | Responsibility |
|---|---|
| `src/csearch/capability/schema.py` | **Create.** `tenant_capability`, `tenant_privacy_ack` on the shared `fragments` metadata. Table definitions only. |
| `src/csearch/capability/resolve.py` | **Create.** `PipelineKey`, `Unavailable`, `Resolution`, the four gates, `resolve()`. |
| `src/csearch/capability/store.py` | **Create.** `TenantCapabilityStore` — the only module here allowed to speak SQL. |
| `src/csearch/capability/probes.py` | **Create.** Runtime probes that EXECUTE. |
| `src/csearch/capability/health.py` | **Create.** The rolling window and breaker, with injected clock. |
| `ops/bin/capability.py` | **Create.** The CLI write path (R28). |
| `tests/capability/test_*.py` | **Create.** One file per gate. |
| `tests/test_layering.py` | **Modify.** Declare `capability`'s boundary; only `store.py`/`schema.py` may import sqlalchemy. |

`store.py` and `schema.py` are split from `resolve.py` for the reason `rules/` already splits them: the layering test forbids sqlalchemy across the package and exempts exactly those two, which is what makes "the resolver knows nothing about storage" a checked statement.

---

## Task 1: The tables

**Requirements:** R10

**Files:** Create `src/csearch/capability/schema.py`, `tests/capability/test_schema.py`

- [ ] **Step 1: Write the failing test**

```python
"""tenant_capability makes "tenant" a first-class row for the first time. Until now
tenant identity existed only as a column on api_keys."""

import pytest
from csearch.capability.schema import tenant_capability, tenant_privacy_ack
from sqlalchemy import insert, select

from tests.evidence import spec_assertion


@spec_assertion(
    requirement="R10",
    assertion="tenant_capability is keyed by (tenant_id, pipeline, name)",
)
def test_primary_key_includes_pipeline(observations):
    pk = [c.name for c in tenant_capability.primary_key.columns]
    assert pk == ["tenant_id", "pipeline", "name"]
    observations["primary_key"] = pk


@spec_assertion(
    requirement="R15",
    assertion="enabling a capability for one pipeline leaves another untouched",
)
def test_pipeline_is_part_of_the_key(db, engine):
    """The field is `pipeline`, NOT `profile`. QueryInput.profile already exists and
    means a shopper segment received from the commerce platform -- client-supplied
    data. A pipeline selector is an entitlement. Conflating them would give one
    name two opposite trust properties."""
    with engine.begin() as conn:
        for pipe in ("default", "b2b"):
            conn.execute(insert(tenant_capability).values(
                tenant_id="acme", pipeline=pipe, name="rerank",
                enabled=(pipe == "b2b"), updated_by="test",
            ))
    with engine.connect() as conn:
        rows = dict(conn.execute(
            select(tenant_capability.c.pipeline, tenant_capability.c.enabled)
            .where(tenant_capability.c.tenant_id == "acme")
        ).all())
    assert rows == {"default": False, "b2b": True}


@spec_assertion(
    requirement="R10", assertion="capability tables reuse the fragments metadata"
)
def test_tables_are_on_the_shared_metadata():
    """A second MetaData leaves the table uncreated by the db fixture with no
    error until the first query -- trap #12, already paid for once."""
    from csearch.fragments.schema import metadata

    assert tenant_capability.metadata is metadata
    assert tenant_privacy_ack.metadata is metadata


@spec_assertion(
    requirement="R7", assertion="a privacy acknowledgement records WHO and WHEN"
)
def test_privacy_ack_records_actor_and_time():
    cols = {c.name for c in tenant_privacy_ack.columns}
    assert {"tenant_id", "capability", "acknowledged_at", "acknowledged_by"} <= cols
```

- [ ] **Step 2: Run — expect `ModuleNotFoundError: csearch.capability.schema`**

`uv run pytest tests/capability/test_schema.py -q`

- [ ] **Step 3: Implement**

```python
"""Capability enablement, per tenant and per pipeline.

Reusing fragments' MetaData is DELIBERATE, as rules/schema.py and
registry/schema.py both do: the `db` fixture calls create_all() on that one
object, and a second MetaData leaves these tables uncreated with no error until
the first query (trap #12).
"""

from sqlalchemy import Boolean, Column, DateTime, String, Table, func

from csearch.fragments.schema import metadata

# 🔴 `pipeline`, NOT `profile`. QueryInput.profile already exists and means a
# shopper segment RECEIVED from the commerce platform -- client-supplied data. A
# pipeline selector is an entitlement. One name, two opposite trust properties, is
# how a filter becomes a privilege escalation.
tenant_capability = Table(
    "tenant_capability",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("pipeline", String, primary_key=True, default="default"),
    Column("name", String, primary_key=True),
    Column("enabled", Boolean, nullable=False, default=False),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
    # No default: "we could not determine who" must never look like an actor.
    Column("updated_by", String, nullable=False),
)

# Separate from tenant_capability because acknowledging a DPIA is not the same act
# as toggling a feature, and must not be doable by the same code path.
tenant_privacy_ack = Table(
    "tenant_privacy_ack",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("capability", String, primary_key=True),
    Column("acknowledged_at", DateTime(timezone=True), server_default=func.now()),
    Column("acknowledged_by", String, nullable=False),
)

__all__ = ["metadata", "tenant_capability", "tenant_privacy_ack"]
```

- [ ] **Step 4: Add both tables to `ops/bin/init-db.sh`'s import list if it names schema modules explicitly**

`rg -n "schema" ops/bin/init-db.sh` — if it imports modules by name, add `csearch.capability.schema`. If it imports every schema module by glob, nothing to do. **Then re-run `./ops/bin/init-db.sh` and confirm the tables appear in its output.**

- [ ] **Step 5: Run — expect 4 passed. Then commit-hold.**

---

## Task 2: `PipelineKey`, `Resolution`, and the deployment gate

**Requirements:** R9, R15

**Files:** Create `src/csearch/capability/resolve.py`, `tests/capability/test_resolve_deployment.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest
from csearch.capability.declare import CAPABILITIES
from csearch.capability.resolve import PipelineKey, deployment_gate

from tests.evidence import spec_assertion


@spec_assertion(
    requirement="R15", assertion="PipelineKey defaults its pipeline to 'default'"
)
def test_pipeline_key_defaults():
    key = PipelineKey(tenant_id="acme")
    assert key.pipeline == "default"


@spec_assertion(
    requirement="R15", assertion="PipelineKey is frozen and hashable"
)
def test_pipeline_key_is_frozen_and_hashable():
    import dataclasses

    key = PipelineKey(tenant_id="acme")
    with pytest.raises(dataclasses.FrozenInstanceError):
        key.tenant_id = "other"  # type: ignore[misc]
    assert len({key, PipelineKey(tenant_id="acme")}) == 1


@spec_assertion(
    requirement="R9",
    assertion="an absent CSEARCH_CAPABILITIES admits every declared capability",
)
def test_absent_env_admits_everything(observations):
    allowed = deployment_gate(None)
    assert allowed == set(CAPABILITIES)
    observations["allowed"] = sorted(allowed)


@spec_assertion(
    requirement="R9", assertion="the deployment gate is a whitelist, not a blacklist"
)
def test_env_narrows_to_exactly_what_is_named():
    assert deployment_gate("cms,rules") == {"cms", "rules"}


@spec_assertion(
    requirement="R9", assertion="an empty CSEARCH_CAPABILITIES admits nothing"
)
def test_empty_string_admits_nothing():
    """Distinct from ABSENT. `CSEARCH_CAPABILITIES=` is an operator saying "none",
    and reading it as "all" would silently enable the optional tier on a
    deployment that asked for a bare core."""
    assert deployment_gate("") == set()


@spec_assertion(
    requirement="R9",
    assertion="an unknown name in the env is ignored and does not admit itself",
)
def test_unknown_names_are_ignored():
    assert deployment_gate("cms,not_a_capability") == {"cms"}


@spec_assertion(
    requirement="R9", assertion="whitespace and case are normalised"
)
def test_env_parsing_is_forgiving_of_layout_but_not_of_meaning():
    assert deployment_gate(" cms , RULES ") == {"cms", "rules"}
```

- [ ] **Step 2: Run — expect ImportError**

- [ ] **Step 3: Implement**

```python
"""Which capabilities are EFFECTIVE, for a given tenant, right now.

    effective = deployment ∩ tenant ∩ runtime ∩ health

Evaluated in that order and stopping at the first failure, so the reason reported
is the most actionable one: "not licensed" beats "no model on disk" beats "the box
is busy".

declare.py is pure data; this module needs Postgres, the filesystem and metrics.
Keeping them apart is what lets the declaration be imported anywhere.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from csearch.capability.declare import CAPABILITIES


@dataclass(frozen=True)
class PipelineKey:
    """Whose capabilities, under which pipeline.

    🔴 `pipeline`, NOT `profile`. See capability/schema.py.
    """

    tenant_id: str
    pipeline: str = "default"


@dataclass(frozen=True)
class Unavailable:
    name: str
    reason: str          # deployment | tenant | runtime | privacy | health
    detail: str


@dataclass(frozen=True)
class Resolution:
    effective: frozenset[str] = frozenset()
    unavailable: tuple[Unavailable, ...] = ()

    def is_on(self, name: str) -> bool:
        return name in self.effective

    def why_not(self, name: str) -> Unavailable | None:
        return next((u for u in self.unavailable if u.name == name), None)


def deployment_gate(raw: str | None) -> set[str]:
    """What this INSTALLATION may run, from CSEARCH_CAPABILITIES.

    ABSENT means "everything declared" -- the default for a dev box and for a
    single-tenant deployment that bought the lot. An EMPTY STRING means "nothing",
    which is an operator deliberately asking for a bare core; reading it as "all"
    would silently switch the optional tier on.

    Unknown names are ignored rather than rejected, so a config naming a capability
    from a newer build does not stop an older one from starting.
    """
    if raw is None:
        return set(CAPABILITIES)
    named = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return {n for n in named if n in CAPABILITIES}
```

- [ ] **Step 4: Run — expect 6 passed**

---

## Task 3: The tenant gate

**Requirements:** R10

**Files:** Create `src/csearch/capability/store.py`, `tests/capability/test_resolve_tenant.py`

- [ ] **Step 1: Write the failing test**

```python
from csearch.capability.resolve import PipelineKey
from csearch.capability.store import TenantCapabilityStore

from tests.evidence import spec_assertion


@spec_assertion(
    requirement="R10",
    assertion="a tenant with no rows gets NOTHING, not everything",
)
def test_absent_rows_mean_disabled(db, engine, observations):
    """🔴 The single most important default in this plan. "No row" must mean OFF.
    Defaulting to ON would enable behavioural capture on a tenant that never asked
    for it, the moment the framework shipped."""
    store = TenantCapabilityStore(engine)
    enabled = store.enabled_for(PipelineKey(tenant_id="never-configured"))
    observations["enabled"] = sorted(enabled)
    assert enabled == set()


@spec_assertion(
    requirement="R10", assertion="only rows with enabled=true are returned"
)
def test_disabled_rows_are_not_returned(db, engine):
    store = TenantCapabilityStore(engine)
    key = PipelineKey(tenant_id="acme")
    store.set(key, "cms", True, actor="test")
    store.set(key, "rerank", False, actor="test")
    assert store.enabled_for(key) == {"cms"}


@spec_assertion(
    requirement="R10", assertion="one tenant cannot see another tenant's rows"
)
def test_tenant_isolation(db, engine):
    store = TenantCapabilityStore(engine)
    store.set(PipelineKey(tenant_id="acme"), "cms", True, actor="test")
    assert store.enabled_for(PipelineKey(tenant_id="rival")) == set()


@spec_assertion(
    requirement="R15", assertion="one pipeline cannot see another pipeline's rows"
)
def test_pipeline_isolation(db, engine):
    store = TenantCapabilityStore(engine)
    store.set(PipelineKey("acme", "b2b"), "cms", True, actor="test")
    assert store.enabled_for(PipelineKey("acme", "default")) == set()


@spec_assertion(
    requirement="R28", assertion="a write records the actor, with no default"
)
def test_the_actor_is_required(db, engine):
    import pytest

    store = TenantCapabilityStore(engine)
    with pytest.raises(TypeError):
        store.set(PipelineKey("acme"), "cms", True)  # type: ignore[call-arg]
```

- [ ] **Step 2: Run — expect ImportError**

- [ ] **Step 3: Implement `store.py`**

```python
"""The only module in capability/ allowed to speak SQL.

The same arrangement as rules/store.py and experience/store.py: the layering test
forbids sqlalchemy across the package and exempts exactly this file and schema.py,
which is what makes "the resolver knows nothing about storage" a checked statement
rather than a hope.
"""

from __future__ import annotations

from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.capability.resolve import PipelineKey
from csearch.capability.schema import tenant_capability


class TenantCapabilityStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def enabled_for(self, key: PipelineKey) -> set[str]:
        """🔴 ABSENT means OFF. A tenant with no rows gets nothing.

        Defaulting to ON would enable behavioural capture on tenants that never
        asked for it the moment this shipped.
        """
        stmt = select(tenant_capability.c.name).where(
            tenant_capability.c.tenant_id == key.tenant_id,
            tenant_capability.c.pipeline == key.pipeline,
            tenant_capability.c.enabled.is_(True),
        )
        with self._engine.connect() as conn:
            return {r[0] for r in conn.execute(stmt)}

    def set(self, key: PipelineKey, name: str, enabled: bool, *, actor: str) -> None:
        """`actor` is keyword-only and has NO default -- "we could not determine
        who" must never look like a real actor."""
        stmt = insert(tenant_capability).values(
            tenant_id=key.tenant_id, pipeline=key.pipeline, name=name,
            enabled=enabled, updated_by=actor,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["tenant_id", "pipeline", "name"],
            set_={"enabled": enabled, "updated_by": actor},
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)
```

- [ ] **Step 4: Run — expect 5 passed**

---

## Task 4: Runtime probes that EXECUTE

**Requirements:** R11

**Files:** Create `src/csearch/capability/probes.py`, `tests/capability/test_probes.py`

- [ ] **Step 1: Write the failing test**

```python
import pathlib

from csearch.capability.probes import ProbeResult, probe_model_dir, probe_pepper

from tests.evidence import spec_assertion


@spec_assertion(
    requirement="R11",
    assertion="a probe EXECUTES the model rather than stat-ing the file",
)
def test_a_zero_byte_model_fails_the_probe(tmp_path, observations):
    """🔴 api/deps.py:126 today does `(model_dir / "model.onnx").exists()` -- a stat.
    The repo has already paid for the difference once: a 2-element vector fixture
    hid a 414 on every semantic query behind 77 green tests."""
    (tmp_path / "model.onnx").write_bytes(b"")
    (tmp_path / "tokenizer.json").write_text("{}")
    result = probe_model_dir(tmp_path)
    observations["ok"] = result.ok
    observations["detail"] = result.detail
    assert result.ok is False
    assert "onnx" in result.detail.lower() or "load" in result.detail.lower()


@spec_assertion(requirement="R11", assertion="an absent model directory fails")
def test_an_absent_directory_fails(tmp_path):
    result = probe_model_dir(tmp_path / "nope")
    assert result.ok is False
    assert "not found" in result.detail.lower()


@spec_assertion(
    requirement="R11", assertion="the real shipped model passes the probe"
)
def test_the_real_model_passes(observations):
    """Without this, the probe could be returning ok=False for everything and the
    negative tests above would still pass."""
    real = pathlib.Path("models/multilingual-e5-small-onnx")
    if not (real / "model.onnx").exists():
        import pytest

        pytest.skip("model not fetched; run ./ops/bin/fetch-models.sh")
    result = probe_model_dir(real)
    observations["detail"] = result.detail
    assert result.ok is True


@spec_assertion(requirement="R11", assertion="an unset pepper fails the probe")
def test_unset_pepper_fails():
    assert probe_pepper("").ok is False
    assert probe_pepper(None).ok is False


@spec_assertion(requirement="R11", assertion="a set pepper passes, and is not echoed")
def test_a_set_pepper_passes_without_leaking_it():
    """The detail string reaches GET /capabilities for an admin. Echoing the pepper
    would put a secret in an API response and in every log that carries it."""
    result = probe_pepper("s3cr3t-value")
    assert result.ok is True
    assert "s3cr3t" not in result.detail
```

- [ ] **Step 2: Run — expect ImportError**

- [ ] **Step 3: Implement**

```python
"""Runtime probes: can this capability ACTUALLY run on this box, right now.

⚠️ A probe must EXECUTE, not stat. api/deps.py checks
`(model_dir / "model.onnx").exists()`, which a zero-byte file passes. This repo's
history is explicit about the difference: a 2-element vector fixture hid a 414 on
every semantic query behind 77 green tests.
"""

from __future__ import annotations

import pathlib
from dataclasses import dataclass


@dataclass(frozen=True)
class ProbeResult:
    ok: bool
    detail: str


def probe_model_dir(model_dir: pathlib.Path) -> ProbeResult:
    """Load the ONNX graph. Loading is the cheapest operation that proves the file
    is a model rather than a file with the right name."""
    onnx = model_dir / "model.onnx"
    if not onnx.exists():
        return ProbeResult(False, f"model not found at {onnx}")
    try:
        import onnxruntime as ort

        session = ort.InferenceSession(
            str(onnx), providers=["CPUExecutionProvider"]
        )
        inputs = [i.name for i in session.get_inputs()]
    except Exception as exc:
        return ProbeResult(False, f"failed to load {onnx}: {type(exc).__name__}")
    if not inputs:
        return ProbeResult(False, f"{onnx} loaded but declares no inputs")
    return ProbeResult(True, f"loaded {onnx.name}, inputs={inputs}")


def probe_pepper(pepper: str | None) -> ProbeResult:
    """⚠️ NEVER echo the value. This detail reaches GET /capabilities."""
    if not pepper:
        return ProbeResult(False, "CSEARCH_EVENT_PEPPER is unset")
    return ProbeResult(True, f"pepper set ({len(pepper)} chars)")
```

- [ ] **Step 4: Run — expect 5 passed (1 may skip if models are not fetched)**

---

## Task 5: The health gate

**Requirements:** R12

**Files:** Create `src/csearch/capability/health.py`, `tests/capability/test_health.py`

- [ ] **Step 1: Write the failing test**

```python
from csearch.capability.health import HealthWindow

from tests.evidence import spec_assertion


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@spec_assertion(
    requirement="R12", assertion="a quiet window trips nothing"
)
def test_quiet_window_is_healthy():
    clock = FakeClock()
    w = HealthWindow(clock=clock, p95_threshold_ms=400.0, window_s=60.0)
    for _ in range(20):
        w.record(latency_ms=50.0)
    assert w.tripped() is False


@spec_assertion(
    requirement="R12",
    assertion="p95 latency above the threshold trips the breaker",
)
def test_slow_window_trips(observations):
    clock = FakeClock()
    w = HealthWindow(clock=clock, p95_threshold_ms=400.0, window_s=60.0)
    for _ in range(19):
        w.record(latency_ms=800.0)
    w.record(latency_ms=800.0)
    observations["p95_ms"] = w.p95()
    assert w.tripped() is True


@spec_assertion(
    requirement="R12", assertion="the breaker recovers once the window clears"
)
def test_it_recovers(observations):
    """A breaker that never recovers is an outage with extra steps."""
    clock = FakeClock()
    w = HealthWindow(clock=clock, p95_threshold_ms=400.0, window_s=60.0)
    for _ in range(20):
        w.record(latency_ms=900.0)
    assert w.tripped() is True
    clock.advance(61.0)          # every sample now falls outside the window
    for _ in range(20):
        w.record(latency_ms=40.0)
    observations["p95_after_recovery_ms"] = w.p95()
    assert w.tripped() is False


@spec_assertion(
    requirement="R12",
    assertion="samples older than the window are discarded, not averaged in",
)
def test_old_samples_leave_the_window():
    clock = FakeClock()
    w = HealthWindow(clock=clock, p95_threshold_ms=400.0, window_s=60.0)
    w.record(latency_ms=10_000.0)
    clock.advance(61.0)
    w.record(latency_ms=10.0)
    assert w.p95() < 400.0


@spec_assertion(
    requirement="R12",
    assertion="too few samples never trips -- one slow request is not a trend",
)
def test_a_single_slow_request_does_not_trip():
    """Tripping on n=1 would take reranking away from the first user after every
    restart, when the ONNX session is still warming."""
    clock = FakeClock()
    w = HealthWindow(clock=clock, p95_threshold_ms=400.0, window_s=60.0, min_samples=10)
    w.record(latency_ms=5_000.0)
    assert w.tripped() is False
```

- [ ] **Step 2: Run — expect ImportError**

- [ ] **Step 3: Implement**

```python
"""The health gate: should an expensive capability run RIGHT NOW.

VPS3 is 4 cores with no GPU, and reranking is measured at 112ms -> 266ms. Under
concurrency the cross-encoder is the queueing bottleneck, and an unbounded queue on
4 cores is a total outage rather than a degradation.

⚠️ The breaker must DEGRADE, never fail: a tripped `rerank` still returns 200 with
results, just unreranked. A breaker that turns a slow search into a failed search is
worse than the queue it was protecting.

The clock is injected so the tests drive time directly rather than sleeping.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable


class HealthWindow:
    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        p95_threshold_ms: float = 400.0,
        window_s: float = 60.0,
        min_samples: int = 10,
    ) -> None:
        self._clock = clock
        self._threshold = p95_threshold_ms
        self._window = window_s
        self._min = min_samples
        self._samples: deque[tuple[float, float]] = deque()

    def record(self, latency_ms: float) -> None:
        self._samples.append((self._clock(), latency_ms))
        self._evict()

    def _evict(self) -> None:
        cutoff = self._clock() - self._window
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.popleft()

    def p95(self) -> float:
        self._evict()
        if not self._samples:
            return 0.0
        values = sorted(v for _, v in self._samples)
        idx = min(len(values) - 1, int(round(0.95 * (len(values) - 1))))
        return values[idx]

    def tripped(self) -> bool:
        """Too few samples is NOT tripped. One slow request after a restart, while
        the ONNX session warms, is not a trend."""
        self._evict()
        if len(self._samples) < self._min:
            return False
        return self.p95() > self._threshold
```

- [ ] **Step 4: Run — expect 5 passed**

---

## Task 6: `resolve()` — order, no-cascade, privacy, suppression log

**Requirements:** R6, R7, R13, R14

**Files:** Modify `resolve.py`, create `tests/capability/test_resolve_full.py`

- [ ] **Step 1: Write the failing test**

```python
from csearch.capability.resolve import (
    CapabilityDependencyError,
    PipelineKey,
    Resolution,
    resolve,
    validate_activation,
)

from tests.evidence import spec_assertion


def _resolve(**kw):
    base = dict(
        key=PipelineKey("acme"),
        deployment=None,
        tenant_enabled={"cms", "rules", "rerank", "signals", "recommend"},
        probes={"reranker_model": True, "embedder_model": True, "event_pepper": True},
        privacy_acked={"signals"},
        tripped=set(),
    )
    base.update(kw)
    return resolve(**base)


@spec_assertion(
    requirement="R13",
    assertion="the reported reason is the FIRST gate that failed, not the last",
)
def test_first_failure_wins(observations):
    """A capability failing both tenant and runtime reports `tenant`, because
    "this tenant did not buy it" is more actionable than "no model on disk"."""
    r = _resolve(tenant_enabled=set(), probes={"reranker_model": False})
    why = r.why_not("rerank")
    observations["reason"] = why.reason
    assert why.reason == "tenant"


@spec_assertion(
    requirement="R13", assertion="deployment beats tenant"
)
def test_deployment_beats_tenant():
    r = _resolve(deployment="cms")
    assert r.why_not("rules").reason == "deployment"


@spec_assertion(
    requirement="R11",
    assertion="a failed probe makes an otherwise-enabled capability unavailable",
)
def test_a_failed_probe_removes_the_capability():
    r = _resolve(probes={"reranker_model": False, "embedder_model": True,
                         "event_pepper": True})
    assert not r.is_on("rerank")
    assert r.why_not("rerank").reason == "runtime"


@spec_assertion(
    requirement="R7",
    assertion="a privacy-sensitive capability needs an acknowledgement even with "
              "its probe green",
)
def test_privacy_gate_blocks_signals_without_acknowledgement():
    r = _resolve(privacy_acked=set())
    assert not r.is_on("signals")
    assert r.why_not("signals").reason == "privacy"


@spec_assertion(
    requirement="R12", assertion="a tripped breaker removes only what it names"
)
def test_health_removes_only_the_tripped_capability():
    r = _resolve(tripped={"rerank"})
    assert not r.is_on("rerank")
    assert r.why_not("rerank").reason == "health"
    assert r.is_on("cms")


@spec_assertion(
    requirement="R6",
    assertion="enabling a capability whose prerequisite is off RAISES and does "
              "NOT enable the prerequisite",
)
def test_no_auto_cascade(observations):
    """🔴 The failure mode we most fear. `signals` is behavioural capture -- a
    privacy decision needing a DPIA, a consent surface, a retention period and a
    pepper-rotation policy decided BEFORE the first event. A config toggle must not
    be able to start collecting personal data as a side effect."""
    import pytest

    active: set[str] = set()
    with pytest.raises(CapabilityDependencyError, match="signals"):
        validate_activation(requested={"personalize"}, active=active)
    observations["active_after"] = sorted(active)
    # Asserting only the exception would pass even if the cascade ran first.
    assert "signals" not in active


@spec_assertion(
    requirement="R6",
    assertion="enabling both together in one call is allowed",
)
def test_explicit_pair_is_allowed():
    validate_activation(requested={"personalize", "signals"}, active=set())


@spec_assertion(
    requirement="R14",
    assertion="a suppression is logged once per window, not once per request",
)
def test_suppression_is_logged_once_per_window():
    """A tripped breaker on a loaded box must not add a log storm to the load."""
    from csearch.capability.resolve import SuppressionLog

    clock = iter([0.0, 1.0, 2.0, 61.0])
    log = SuppressionLog(clock=lambda: next(clock), window_s=60.0)
    assert log.should_emit("rerank", "acme", "health") is True
    assert log.should_emit("rerank", "acme", "health") is False
    assert log.should_emit("rerank", "acme", "health") is False
    assert log.should_emit("rerank", "acme", "health") is True
```

- [ ] **Step 2: Run — expect ImportError**

- [ ] **Step 3: Implement — append to `resolve.py`**

```python
class CapabilityDependencyError(Exception):
    """A requested activation whose prerequisite is not also active or requested."""


def validate_activation(requested: set[str], active: set[str]) -> None:
    """🔴 NO AUTO-CASCADE, deliberately.

    Enabling `recommend` while `signals` is off must FAIL, never quietly enable
    `signals`. Behavioural capture is a privacy decision requiring a DPIA, a consent
    surface, a retention period and a pepper-rotation policy -- and rotating the
    pepper orphans existing rows and breaks erasure for them, so it must be decided
    BEFORE the first event. A config toggle must not be able to start collecting
    personal data as a side effect.

    This function MUTATES NOTHING. That is the contract the test asserts.
    """
    have = active | requested
    for name in sorted(requested):
        cap = CAPABILITIES.get(name)
        if cap is None:
            raise CapabilityDependencyError(f"unknown capability {name!r}")
        missing = [d for d in cap.requires if d not in have]
        if missing:
            raise CapabilityDependencyError(
                f"cannot enable {name!r}: missing prerequisites {missing}. "
                f"Enable them EXPLICITLY -- they are not switched on for you."
            )


class SuppressionLog:
    """Rate-limits the structured `capability_suppressed` event.

    A tripped breaker fires on every request. Logging each one would add a log
    storm to the load the breaker exists to shed.
    """

    def __init__(self, clock=None, window_s: float = 60.0) -> None:
        import time as _time

        self._clock = clock or _time.monotonic
        self._window = window_s
        self._seen: dict[tuple[str, str, str], float] = {}

    def should_emit(self, capability: str, tenant: str, gate: str) -> bool:
        now = self._clock()
        key = (capability, tenant, gate)
        last = self._seen.get(key)
        if last is not None and now - last < self._window:
            return False
        self._seen[key] = now
        return True


# The order IS the design: the first failure is the one reported, because
# "this tenant did not buy it" is more actionable than "no model on disk", which is
# more actionable than "the box is busy right now".
_GATE_ORDER = ("deployment", "tenant", "runtime", "privacy", "health")


def resolve(
    key: PipelineKey,
    deployment: str | None,
    tenant_enabled: set[str],
    probes: dict[str, bool],
    privacy_acked: set[str],
    tripped: set[str],
) -> Resolution:
    allowed = deployment_gate(deployment)
    effective: set[str] = set()
    unavailable: list[Unavailable] = []

    for name in sorted(CAPABILITIES):
        cap = CAPABILITIES[name]
        if name not in allowed:
            unavailable.append(Unavailable(name, "deployment",
                                           "not in CSEARCH_CAPABILITIES"))
            continue
        if name not in tenant_enabled:
            unavailable.append(Unavailable(name, "tenant",
                                           f"not enabled for {key.tenant_id}"))
            continue
        failed = [p for p in cap.needs_runtime if not probes.get(p, False)]
        if failed:
            unavailable.append(Unavailable(name, "runtime",
                                           f"probe failed: {', '.join(failed)}"))
            continue
        if cap.privacy_sensitive and name not in privacy_acked:
            unavailable.append(Unavailable(
                name, "privacy",
                "behavioural capture requires an explicit DPIA acknowledgement",
            ))
            continue
        if name in tripped:
            unavailable.append(Unavailable(name, "health",
                                           "circuit breaker open"))
            continue
        effective.add(name)

    return Resolution(effective=frozenset(effective),
                      unavailable=tuple(unavailable))
```

- [ ] **Step 4: Run — expect 8 passed**

---

## Task 7: The CLI write path

**Requirements:** R28

**Files:** Create `ops/bin/capability.py`, `tests/capability/test_cli.py`

- [ ] **Step 1: Write the failing test**

```python
import subprocess
import sys

from csearch.capability.resolve import PipelineKey
from csearch.capability.store import TenantCapabilityStore

from tests.evidence import spec_assertion


@spec_assertion(
    requirement="R28",
    assertion="no API route writes tenant_capability -- the CLI is the only path",
)
def test_no_route_writes_tenant_capability(observations):
    """🔴 If a tenant admin could flip their own entitlements through the API, the
    tenant gate would not be a gate. Scans src/ the way
    tests/audit/test_append_only.py does."""
    import pathlib

    api = pathlib.Path("src/csearch/api")
    offences = [
        f"{p.name}: writes tenant_capability"
        for p in api.rglob("*.py")
        if "tenant_capability" in p.read_text()
    ]
    observations["files_scanned"] = len(list(api.rglob("*.py")))
    assert not offences, offences


@spec_assertion(
    requirement="R7",
    assertion="the CLI refuses to enable a privacy-sensitive capability without "
              "an explicit acknowledgement flag",
)
def test_cli_refuses_signals_without_the_dpia_flag(db, engine):
    result = subprocess.run(
        [sys.executable, "ops/bin/capability.py", "enable",
         "--tenant", "acme", "--name", "signals", "--actor", "test"],
        capture_output=True, text=True,
    )
    assert result.returncode != 0
    assert "acknowledge-dpia" in (result.stdout + result.stderr)
    assert TenantCapabilityStore(engine).enabled_for(PipelineKey("acme")) == set()
```

- [ ] **Step 2: Run — expect failure**

- [ ] **Step 3: Implement `ops/bin/capability.py`** — argparse with `enable`/`disable`/`list`, `--acknowledge-dpia` required for a `privacy_sensitive` capability, `--actor` required.

- [ ] **Step 4: Run — expect 2 passed**

---

## Task 8: Layering, reachability, close

**Requirements:** R25 (partial), plus the two guards Plan 1 met

- [ ] **Step 1: Declare `capability`'s boundary in `tests/test_layering.py`**

```python
    # The resolver must know nothing about storage -- the same arrangement as
    # rules/ and experience/. Only its store and table may speak SQL.
    "capability": ("csearch.query", "csearch.fragments", "httpx", "sqlalchemy"),
```

and add to `EXEMPT`:

```python
    ("capability/store.py", "sqlalchemy"),
    ("capability/schema.py", "sqlalchemy"),
    ("capability/schema.py", "csearch.fragments"),
```

- [ ] **Step 2: Run `uv run pytest tests/test_layering.py -q`** — fix any violation by moving code, not by widening `EXEMPT`.

- [ ] **Step 3: Wire `resolve.py` into production so `test_module_reachability` passes**

Plan 1 already hit this guard. `Services` gains a `capabilities(key)` method returning a `Resolution`, built from settings, the store and the probes. Nothing consumes it yet — but a method on the composition root IS production reachability, and Plan 3 consumes it.

- [ ] **Step 4: `uv run pytest -q` and `uv run ruff check .`** — full suite green, then `./ops/bin/init-db.sh && ./ops/bin/init-workbench.sh`.

- [ ] **Step 5: Read the evidence artifact.** Expect R6, R7, R9, R10, R11, R12, R13, R14, R15, R28 present, every status `passed`.

- [ ] **Step 6: Update `CLAUDE.md`** — record `capability/resolve.py`, the four gates, and that composition is still Plan 3.

- [ ] **Step 7: Append an execution record** to this plan, listing every defect found by running it.

---

## Self-review

**Coverage.** R6 → Task 6. R7 → Tasks 1, 6, 7. R9 → Task 2. R10 → Tasks 1, 3. R11 → Task 4. R12 → Task 5. R13 → Task 6. R14 → Task 6. R15 → Tasks 1, 2, 3. R28 → Tasks 3, 7. Nothing in Phase 2 unassigned.

**Placeholders.** Task 7 Step 3 describes the CLI rather than giving its full source — the only such step, because argparse plumbing is mechanical and the two tests fully pin its behaviour. Everything else carries the code.

**Type consistency.** `PipelineKey(tenant_id, pipeline="default")`, `Unavailable(name, reason, detail)`, `Resolution(effective, unavailable)` with `is_on`/`why_not`, `deployment_gate(raw) -> set[str]`, `TenantCapabilityStore(engine)` with `enabled_for(key)` and `set(key, name, enabled, *, actor)`, `ProbeResult(ok, detail)`, `probe_model_dir(path)`, `probe_pepper(str|None)`, `HealthWindow(clock, p95_threshold_ms, window_s, min_samples)` with `record`/`p95`/`tripped`, `SuppressionLog(clock, window_s).should_emit(capability, tenant, gate)`, `validate_activation(requested, active)`, `CapabilityDependencyError`, `resolve(key, deployment, tenant_enabled, probes, privacy_acked, tripped)`.

**Known risk.** `resolve()` takes six arguments, which is a lot. It is kept as a pure function precisely so every gate can be driven directly in a test without a database, a filesystem or a clock; `Services.capabilities()` is the one place that assembles the real six. If Plan 3 finds the call site awkward, bundle them into a `GateInputs` dataclass — do not move the I/O inside.

---

## Execution record — 2026-08-18

Executed inline on `feature/capability-framework`. **1237 → 1286 passed**, 10
skipped, exit 0, `ruff check .` clean. Evidence artifact: **81 assertions across 16
requirements, none non-passing.**

### Four guards fired, each correctly

Every one is a guard this repo already owned, catching this plan.

| Guard | What it caught | Fix |
|---|---|---|
| `test_module_reachability` | `resolve.py`, `store.py`, `probes.py`, `health.py` had no production importer. The same defect it was written for on 2026-08-16 | `Services.capabilities(key)` added. Nothing consumes it yet, but a method on the composition root IS reachability |
| `test_health_covers_schema::test_every_table_is_classified` | The two new tables were in neither health bucket | Classified as OPTIONAL, with the reason: no query stage reads them **yet**, and a note that both become REQUIRED once Plan 3 builds the pipeline from a Resolution |
| `test_health_covers_schema::test_the_buckets_name_only_real_tables` | The tables were named but **not registered on the MetaData** — because `capabilities()` imported the store LAZILY, so nothing imported `capability/schema.py` at start-up. Trap #12 in a new costume | Imports hoisted to module level in `deps.py`, with a comment saying the import is what registers the table |
| `test_layering` | — | `capability` boundary declared. `csearch.index` deliberately NOT forbidden: `contract.py` builds the manifest by EXECUTING the real mapper, which is that module's entire claim |

### One defect in this plan's own test

`test_no_api_module_writes_tenant_capability` scanned for the **string**
`tenant_capability` and failed the moment `app.py` named the table in its read-only
`/health` classification. Naming a table is not writing to it, and a scan that
cannot tell the difference forces you to weaken the rule or contort the code.

Rewritten to parse the AST: it rejects importing the table OBJECTS (a Core write
needs them) and tracks which locals are `TenantCapabilityStore` instances, rejecting
calls to `set` / `acknowledge` on them. Reading stays legal and deliberate —
`Services.capabilities()` calls `enabled_for()`. A discrimination test was added
alongside it, per trap #9.

### What is NOT done

`Services.capabilities()` returns a `Resolution` that **nothing reads**. The pipeline
is still the hardcoded list in `deps.py:315`. `GET /capabilities` still hand-writes
`QUERY_MODES`. No endpoint returns 404 for a disabled capability. All of that is
Plan 3.
