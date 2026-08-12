# Phase 5 — HTTP API

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Put the pipeline behind HTTP so the platform is usable by something other than a test, and close the Phase 2 exit criterion properly — it says a merchandiser pins a product *through an API*, which we proved through the pipeline but never over the wire.

**Architecture:** `src/csearch/api/` is the **composition root** — the one module allowed to know about Postgres, Solr, rules and the pipeline at once, because wiring them together is its whole job. Everything expensive (the 448 MB ONNX session, the Solr client, the engine) is built once at startup and shared; a per-request embedder would add ~2 s to every search.

**Tech Stack:** FastAPI + uvicorn, pydantic v2 (already the model layer), pytest with `fastapi.testclient`.

---

## 🔴 Three things this must not get wrong

1. **`tenant_id` must never come from the request body.** A client that can name its own tenant can
   read another tenant's catalogue and write another tenant's merchandising rules. It comes from a
   header a gateway sets, and the code says plainly that this is a placeholder for real auth.
2. **The embedder is a singleton.** Loading `model.onnx` takes seconds. Per request it would be a
   self-inflicted outage.
3. **The API must not become a second source of truth.** It composes existing stages; it does not
   reimplement matching, ranking or rules. If an endpoint needs new search behaviour, that
   behaviour belongs in a stage.

---

## File Structure

```
src/csearch/api/
├── __init__.py
├── config.py     # env-driven settings, no I/O
├── deps.py       # process-wide singletons: adapter, stores, embedder, pipeline
├── schemas.py    # request/response shapes (NOT the internal model)
└── app.py        # FastAPI app factory + routes
tests/api/{__init__,test_search,test_merchandising_api,test_tenancy}.py
```

**Layering:** `api` is deliberately ABSENT from `tests/test_layering.py`'s `FORBIDDEN` map. It is
the composition root and must import everything. Task 1 adds a comment saying so, because an
unexplained absence looks like an oversight and someone will "fix" it.

---

## Task 1: Settings and the composition root

**Files:** Create `src/csearch/api/{__init__,config,deps}.py`; modify `tests/test_layering.py`

- [ ] **Step 1: Add dependencies**

```bash
uv add fastapi uvicorn
```

- [ ] **Step 2: Create `src/csearch/api/config.py`**

```python
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    """Environment-driven. No I/O here -- constructing settings must not fail."""

    dsn: str = field(default_factory=lambda: os.environ.get(
        "CSEARCH_DSN", "postgresql+psycopg://localhost/csearch_test"))
    solr_url: str = field(default_factory=lambda: os.environ.get(
        "CSEARCH_SOLR_URL", "http://localhost:8983/solr"))
    collection: str = field(default_factory=lambda: os.environ.get(
        "CSEARCH_COLLECTION", "catalog_test_v1"))
    model_dir: str = field(default_factory=lambda: os.environ.get(
        "CSEARCH_MODEL_DIR", "models/multilingual-e5-small-onnx"))
    # Semantic search needs the ONNX session. Off by default so the service can
    # start without the model present -- lexical search still works.
    semantic: bool = field(default_factory=lambda: os.environ.get(
        "CSEARCH_SEMANTIC", "1") != "0")
```

- [ ] **Step 3: Create `src/csearch/api/deps.py`** — see the implementation section in Task 2.

- [ ] **Step 4: Explain the layering omission**

In `tests/test_layering.py`, above `FORBIDDEN`, add:

```python
# NOTE: `api` is deliberately absent. It is the composition root -- the one
# module whose job is to know about Postgres, Solr, rules and the pipeline at
# once. Adding it here would forbid it from doing the only thing it does.
```

- [ ] **Step 5: Commit**

---

## Task 2: `GET /health` and the singleton wiring

**Files:** Create `src/csearch/api/{deps,app}.py`; Test: `tests/api/test_search.py`

- [ ] **Step 1: Write the failing test**

```python
def test_health_reports_every_dependency(client):
    body = client.get("/health").json()
    assert body["postgres"] is True
    assert body["solr"] is True
    assert set(body) >= {"postgres", "solr", "semantic"}


def test_health_is_not_a_liveness_lie(client):
    """A health check that returns 200 without touching its dependencies tells
    you the process is running, which you already knew."""
    body = client.get("/health").json()
    assert "collection" in body and body["collection"]
```

- [ ] **Step 2: Implement `deps.py`**

```python
import functools
import pathlib

from sqlalchemy import create_engine

from csearch.api.config import Settings
from csearch.index.solr import SolrAdapter
from csearch.query.runner import PipelineRunner
from csearch.query.spell import Vocabulary
from csearch.query.stages.navigate import NavigateStage
from csearch.query.stages.parse import ParseStage
from csearch.query.stages.present import PresentStage
from csearch.query.stages.retrieve import RetrieveStage
from csearch.query.stages.rules import RulesStage
from csearch.query.stages.spell import SpellStage
from csearch.query.stages.synonyms import SynonymStage
from csearch.rules.store import RuleStore, SynonymStore


class Services:
    """Process-wide singletons.

    The ONNX session is ~450 MB and takes seconds to load. Building it per
    request would turn every search into a timeout, so it is built once here
    and shared. Everything else is cheap but shares the same lifetime for
    consistency.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.engine = create_engine(settings.dsn, future=True, pool_pre_ping=True)
        self.adapter = SolrAdapter(settings.solr_url)
        self.rules = RuleStore(self.engine)
        self.synonyms = SynonymStore(self.engine)
        self.embedder = None
        if settings.semantic:
            model_dir = pathlib.Path(settings.model_dir)
            if (model_dir / "model.onnx").exists():
                from csearch.enrich.embedder import TextEmbedder

                self.embedder = TextEmbedder(model_dir)

    def vocabulary(self) -> Vocabulary:
        """Spelling vocabulary, read from the index.

        Deliberately NOT cached: a catalogue update changes the vocabulary, and
        a speller suggesting terms that no longer exist is worse than none.
        Revisit with an explicit TTL if the terms call shows up in latency.
        """
        return Vocabulary.from_terms(
            self.adapter.terms("title_en", self.settings.collection)
        )

    def pipeline(self) -> PipelineRunner:
        return PipelineRunner([
            ParseStage(),
            SynonymStage(self.synonyms),
            RulesStage(self.rules),
            RetrieveStage(self.adapter, self.settings.collection),
            NavigateStage(),
            SpellStage(self.vocabulary()),
            PresentStage(),
        ])
```

- [ ] **Step 3: Implement `app.py`** with a `/health` route that actually probes Postgres and Solr.

- [ ] **Step 4: Run, verify, commit**

---

## Task 3: `POST /search`

**Files:** Modify `src/csearch/api/{app,schemas}.py`; Test: `tests/api/test_search.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_search_returns_the_layout(client, seeded):
    body = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert body["layout"][0]["slot"] == "main"
    assert body["total"] >= 1


def test_search_reports_which_rules_fired(client, seeded):
    """diag is the explainability payload, not a debug afterthought."""
    body = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert "rules_fired" in body["diag"] and "stages" in body["diag"]


def test_a_stage_error_does_not_return_a_500(client, seeded):
    """PipelineRunner records stage errors in diag and keeps going. The API
    must surface that, not convert a partial result into a blank 500."""
    body = client.post("/search", json={"q": "x" * 5000}, headers=TENANT)
    assert body.status_code == 200


def test_semantic_flag_adds_the_vector_branch(client, seeded):
    body = client.post(
        "/search", json={"q": "sneakers", "semantic": True}, headers=TENANT
    ).json()
    assert body["diag"]["notes"].get("fusion") == "rrf"


def test_match_mode_is_accepted_and_applied(client, seeded):
    strict = client.post(
        "/search", json={"q": "running sandal", "match_mode": "all"}, headers=TENANT
    ).json()
    loose = client.post(
        "/search", json={"q": "running sandal", "match_mode": "any"}, headers=TENANT
    ).json()
    assert strict["total"] < loose["total"]


def test_an_unknown_match_mode_is_a_422_not_a_500(client):
    assert client.post(
        "/search", json={"q": "x", "match_mode": "fuzzy"}, headers=TENANT
    ).status_code == 422
```

- [ ] **Step 2–4: Implement, verify, commit**

---

## Task 4: Merchandiser API — the Phase 2 exit criterion over HTTP

**Files:** Modify `src/csearch/api/app.py`; Test: `tests/api/test_merchandising_api.py`

- [ ] **Step 1: Write the failing test**

The headline test, end to end over HTTP:

```python
def test_a_pin_created_over_http_changes_the_results(client, seeded):
    baseline = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    first = baseline["layout"][0]["results"][0]["doc_id"]
    other = baseline["layout"][0]["results"][1]["doc_id"]

    client.put(f"/rules/pin-it", json={
        "conditions": [{"kind": "query_is", "value": "running"}],
        "effects": [{"kind": "pin", "doc_ids": [other]}],
    }, headers=TENANT)

    after = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert after["layout"][0]["results"][0]["doc_id"] == other
    assert after["diag"]["rules_fired"] == ["pin-it"]

    client.delete("/rules/pin-it", headers=TENANT)
    restored = client.post("/search", json={"q": "running"}, headers=TENANT).json()
    assert restored["layout"][0]["results"][0]["doc_id"] == first
```

Plus: listing rules, creating a synonym set and seeing it expand a query, and an invalid effect
returning 422 rather than being stored and failing silently at query time.

- [ ] **Step 2–4: Implement, verify, commit**

---

## Task 5: Tenancy

**Files:** Modify `src/csearch/api/app.py`; Test: `tests/api/test_tenancy.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_tenant_comes_from_the_header_not_the_body():
    """A client that can name its own tenant can read another tenant's
    catalogue and write another tenant's rules."""
    body = client.post(
        "/search", json={"q": "x", "tenant_id": "victim"}, headers={"X-Tenant-Id": "acme"}
    ).json()
    assert body["diag"]["tenant"] == "acme"


def test_a_missing_tenant_header_is_rejected():
    assert client.post("/search", json={"q": "x"}).status_code == 400


def test_a_rule_written_by_one_tenant_is_invisible_to_another(client):
    ...
```

- [ ] **Step 2–4: Implement, verify, commit**

---

## Task 6: Run it for real

- [ ] Start the service, hit it with curl, and paste the actual output — not a claim that it works.

```bash
uv run uvicorn csearch.api.app:app --port 8080
curl -s localhost:8080/health
curl -s -X POST localhost:8080/search -H 'X-Tenant-Id: acme' \
     -H 'content-type: application/json' -d '{"q":"running"}'
```

---

## Self-Review

**Coverage:** §4 Phase 2 exit criterion ("a merchandiser can pin a product for a query **through an
API**") is closed by Task 4 — previously proven only through the pipeline.

**Known risks:**
- `X-Tenant-Id` is a placeholder for real authentication. It must be set by a gateway and never
  accepted from the public internet. The code says so; say it again in any deployment doc.
- `vocabulary()` hits Solr's terms endpoint on every search. Measured at 0.9 ms on 40 documents;
  at catalogue scale this needs a TTL cache. Not premature to note, premature to build.
