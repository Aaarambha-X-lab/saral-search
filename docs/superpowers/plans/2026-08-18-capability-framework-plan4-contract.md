# Capability Framework — Plan 4: The degradation contract

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Make the framework HONEST at the API surface — a disabled capability's endpoint disappears, a broken one says so, `/capabilities` tells each caller only what it should know, and every response names which capabilities actually ran.

**Architecture:** One FastAPI dependency, `requires(capability)`, gates the routes a capability owns. Disabled → **404** (hides the feature's existence); enabled-but-runtime-unmet → **503** (here and broken). `/capabilities` becomes caller-scoped, `/architecture` becomes a machine-readable attestation, and `contract.py` derives from the Resolution instead of hand-written constants.

**Covers:** R20, R21, R22, R23, R24, R27 · **Deferred to Plan 5:** R33, R34

---

## Facts this plan builds on

- `Services.pipeline(PipelineKey)` builds from the `Resolution` (Plan 3).
- `searcher = _scoped(Scope.SEARCH)` / `administrator = _scoped(Scope.ADMIN)` are the
  existing auth dependencies; every route already declares one.
- `capability_contract(tenant_id)` builds the manifest per request, deliberately
  uncached because the facet list is the tenant's.
- The search response already carries `diag = {tenant, stages, rules_fired, notes}`.
- `Resolution.why_not(name)` returns an `Unavailable(name, reason, detail)` where
  `reason` is one of `deployment | tenant | runtime | privacy | health`.

🔴 **Why 404 and not 501.** `501 Not Implemented` confirms the software *contains*
the feature, disclosing the codebase and the roadmap to an unauthenticated prober.
`404` hides its existence on that deployment. The spec's first draft said 501; the
security review overrode it.

---

## Task 1: `requires(capability)` — 404 and 503

**Requirements:** R20, R21

**Files:** Modify `src/csearch/api/app.py`, create `tests/api/test_capability_gating.py`

- [ ] **Step 1: Write the failing test**

```python
"""A disabled capability's endpoint must not exist. A broken one must say so."""

from csearch.capability.resolve import PipelineKey
from csearch.capability.store import TenantCapabilityStore

from tests.evidence import spec_assertion


@spec_assertion(
    requirement="R20",
    assertion="a route owned by a DISABLED capability answers 404, not 501",
)
def test_disabled_capability_route_is_404(services, engine, unprovisioned_client,
                                          observations):
    """🔴 404, never 501. A 501 confirms the software CONTAINS the feature, which
    tells an unauthenticated prober the codebase and the roadmap. 404 hides that the
    capability exists at all on this deployment."""
    r = unprovisioned_client.get("/rules")
    observations["status"] = r.status_code
    assert r.status_code == 404


@spec_assertion(
    requirement="R20",
    assertion="the same route answers normally once the capability is enabled",
)
def test_enabled_capability_route_works(client):
    """Without this the gate could be 404-ing everything -- trap #9."""
    assert client.get("/rules").status_code == 200


@spec_assertion(
    requirement="R21",
    assertion="an ENABLED capability whose runtime probe fails answers 503",
)
def test_runtime_unmet_is_503(services, engine, client, monkeypatch, observations):
    """404 says "not here"; 503 says "here and broken". Only the second is an
    operator's problem, and collapsing them would hide a missing model behind what
    looks like a deployment choice."""
    key = PipelineKey("acme")
    TenantCapabilityStore(engine).set(key, "signals", True, actor="test")
    # Enabled, acknowledged... but the pepper probe fails.
    monkeypatch.setattr(services.settings, "event_pepper", "")
    r = client.post("/events", json={"kind": "search", "consent": "granted"})
    observations["status"] = r.status_code
    assert r.status_code == 503


@spec_assertion(
    requirement="R20",
    assertion="a CORE route is never gated",
)
def test_core_routes_are_never_gated(unprovisioned_client):
    """/search and /health belong to core. A tenant with zero capabilities must
    still be able to search -- degradation, not denial."""
    assert unprovisioned_client.get("/health").status_code == 200
    r = unprovisioned_client.post("/search", json={"q": "shoe", "site_id": "US"})
    assert r.status_code == 200
```

Add to `tests/api/conftest.py`:

```python
@pytest.fixture()
def unprovisioned_client(services) -> TestClient:
    """A tenant with NO capability rows. The `client` fixture provisions
    rules+cms+semantic, so gating can only be observed through a tenant that has
    nothing."""
    return TestClient(
        app_module.create_app(),
        headers=_bearer(services, "bare", [AuthScope.SEARCH, AuthScope.ADMIN]),
    )
```

- [ ] **Step 2: Run — expect the 404 and 503 tests to fail (routes answer normally)**

- [ ] **Step 3: Implement `requires()` in `app.py`**

```python
def requires(capability: str):
    """Gate a route on a capability being EFFECTIVE for the caller's tenant.

    🔴 404 when the capability is off at the deployment, tenant or privacy gate:
    a 501 would confirm the software contains the feature, disclosing the codebase
    and the roadmap to an unauthenticated prober. 404 hides its existence here.

    🔴 503 when it is ON but its runtime probe or health gate failed: "here and
    broken" is an operator's problem and must not look like a deployment choice.
    """

    def dependency(who: Annotated[Principal, Depends(principal)]) -> None:
        resolution = services().capabilities(PipelineKey(who.tenant_id))
        if resolution.is_on(capability):
            return
        why = resolution.why_not(capability)
        if why is not None and why.reason in ("runtime", "health"):
            raise HTTPException(status_code=503, detail=f"{capability} unavailable")
        raise HTTPException(status_code=404)

    return dependency
```

⚠️ The 404 carries **no detail**. A body saying "capability `rules` is disabled"
would leak exactly what the 404 exists to hide.

- [ ] **Step 4: Attach it to the routes each capability declares**

`CAPABILITIES` already names them. For every route in a capability's `endpoints`,
add `Depends(requires("<name>"))`. Do NOT gate `/search`, `/suggest`, `/health`,
`/capabilities` or `/architecture` — those are core.

- [ ] **Step 5: Add the test that the wiring matches the declaration**

```python
@spec_assertion(
    requirement="R26",
    assertion="every route a capability declares is actually gated on it",
)
def test_declared_routes_are_gated(client, engine, observations):
    """R26's second half. Plan 1 proved the declared endpoints EXIST; this proves
    they are GATED. A declaration nothing enforces is decoration."""
    from csearch.capability.declare import CAPABILITIES

    ungated = []
    for cap in CAPABILITIES.values():
        for ep in cap.endpoints:
            ...  # assert a 404 for a tenant without `cap.name`
    assert not ungated, ungated
```

Fill this in against the real route table — some declared endpoints are `PUT`/`POST`
only, so the probe must use the right method.

- [ ] **Step 6: Run the whole suite. Expect failures where a test used a capability route on an unprovisioned tenant.**

---

## Task 2: `/capabilities` scoped by caller

**Requirements:** R22

- [ ] **Step 1: Write the failing test**

```python
@spec_assertion(
    requirement="R22", assertion="/capabilities reveals nothing to an unauthenticated caller"
)
def test_unauthenticated_gets_401(anonymous_client):
    assert anonymous_client.get("/capabilities").status_code == 401


@spec_assertion(
    requirement="R22",
    assertion="a search-scope caller sees capability NAMES but no gate reasons",
)
def test_search_scope_sees_names_only(search_only_client, observations):
    """🔴 Leaking "model not found at /opt/models/..." to a storefront key discloses
    the filesystem layout of the deployment."""
    body = search_only_client.get("/capabilities").json()
    observations["keys"] = sorted(body)
    assert "capabilities_effective" in body
    assert "capabilities_unavailable" not in body
    assert "/opt" not in str(body) and "model" not in str(body).lower()


@spec_assertion(
    requirement="R22", assertion="an admin caller sees the full gate resolution"
)
def test_admin_sees_reasons(client):
    body = client.get("/capabilities").json()
    assert "capabilities_unavailable" in body
    assert all({"name", "reason", "detail"} <= set(u) for u in
               body["capabilities_unavailable"])
```

- [ ] **Step 2-4:** implement, run, confirm.

---

## Task 3: `contract.py` derives from the Resolution

**Requirements:** R27

`QUERY_MODES` and `UNSUPPORTED` are hand-written while that module's own docstring
claims *"nothing here is hand-written, which is the entire claim"*. Plan 1 already
corrected one false entry in `UNSUPPORTED`; this makes the claim true.

- [ ] **Step 1: Write the failing test**

```python
@spec_assertion(
    requirement="R27",
    assertion="query modes are derived from the resolved capability set",
)
def test_query_modes_follow_the_resolution(services, engine, observations):
    """Turn `semantic` off and the semantic and hybrid modes must disappear. A
    hardcoded tuple cannot do that, and an agent composing a hybrid query from a
    stale contract gets a 400 and stops trying."""
    from csearch.capability.contract import query_modes_for

    on = query_modes_for(effective={"semantic", "rerank"})
    off = query_modes_for(effective=set())
    observations["on"] = sorted(on)
    observations["off"] = sorted(off)
    assert "semantic" in on and "hybrid" in on and "rerank" in on
    assert on != off
    assert "lexical" in off          # always available; it is core
    assert "semantic" not in off and "hybrid" not in off and "rerank" not in off
```

- [ ] **Step 2-4:** implement `query_modes_for(effective)`, wire it through
  `build_contract`, and make `UNSUPPORTED` include every DECLARED-but-not-effective
  capability with its gate reason.

---

## Task 4: `diag.capabilities` and `/architecture`

**Requirements:** R23, R24

- [ ] **Step 1: `diag` gains the effective set**

```python
@spec_assertion(
    requirement="R24",
    assertion="a search response names which capabilities were effective",
)
def test_diag_names_effective_capabilities(client, observations):
    """A support question -- "why did my pin not apply?" -- is answered from the
    RESPONSE rather than from the server."""
    body = client.post("/search", json={"q": "shoe", "site_id": "US"}).json()
    caps = body["diag"]["capabilities"]
    observations["effective"] = caps["effective"]
    assert "rules" in caps["effective"]
    assert any(u["name"] == "rerank" for u in caps["suppressed"])
```

- [ ] **Step 2: `GET /architecture`**

Machine-readable attestation, admin scope only. Contains: git commit, schema
migration state, the ordered pipeline topology with the concrete provider per slot,
the four gates' state, and **model provenance** (name, SHA-256, execution provider).

⚠️ Serve the evidence artifact from `artifacts/test_evidence.json` if present, and
say so honestly if absent — an attestation that invents a green result is worse than
no attestation.

- [ ] **Step 3-4:** run, close.

---

## Task 5: Close

- [ ] Full suite green, ruff clean, schema restored.
- [ ] Evidence artifact: R20-R24, R27 present, all passed.
- [ ] `CLAUDE.md`: the degradation contract, and that 404-not-501 is deliberate.
- [ ] Execution record appended.

---

## Self-review

**Coverage.** R20 → Task 1. R21 → Task 1. R22 → Task 2. R23 → Task 4. R24 → Task 4.
R27 → Task 3. R26's second half → Task 1 Step 5.

**Placeholders.** Task 1 Step 5 and Task 4 Step 2 are deliberately partial: the
route-method matrix and the exact attestation fields must be written against the
real route table and the real settings, not guessed. Both say what the artefact must
prove.

**Known risk.** Task 1 changes the status code of existing routes for an
unprovisioned tenant. Every api test using a merchandising route relies on the
`client` fixture, which Plan 3 provisions — so the blast radius should be small, but
if it is not, land `requires()` on ONE capability first and widen after.

---

## Execution record — 2026-08-18

**1301 → 1319 passed**, 10 skipped, exit 0, `ruff check .` clean.

### 🔴 The most important find: a latency regression caught by a THROTTLING test

`tests/api/test_rate_limit_and_telemetry.py::test_a_credential_over_its_allowance_gets_429`
failed with `never throttled: [200, 200, 200, 200]`.

Cause: `Services.capabilities()` ran `probe_model_dir()` on **every request**, and
that probe **loads the ONNX graph** — roughly 130MB per search. Four requests became
slow enough that the token bucket refilled between them, so the limiter never fired.

A test about rate limiting found a performance defect nothing else was looking for.
Probes are now cached per process, which is also what the spec's own gate table
said: runtime = "process start + on demand", health = "continuously". The health
gate is deliberately still live.

### Three guards fired, each correctly

| Guard | Caught | Fix |
|---|---|---|
| `test_no_dynamic_lookup` | `attest.py` imported `subprocess` to shell out to git | `git_commit()` moved to the composition root. The ban is worth more ABSOLUTE than with an exemption carved out for one convenience |
| `test_every_route_is_classified` | `/architecture` was unclassified for tenancy | Added to `ISOLATION_TESTED` with a real proof in that module — and the proof enables a capability for ONE tenant, because both fixtures provision the same set and a naive check would pass against a global answer |
| Four isolation tests | `/events`, `/privacy/*` and `/recommend` became 404 for the test tenant | The fixture now provisions `signals` and `recommend`, including the DPIA acknowledgement `signals` requires — consistent with it already setting `event_pepper` so the event tests do not skip silently |

### What is NOT done

R33 and R34 — cross-document attribute type-conflict detection and
`GET /schema/discovered`. That is Plan 5, and R33 is the one that can corrupt a 400k
push silently.
