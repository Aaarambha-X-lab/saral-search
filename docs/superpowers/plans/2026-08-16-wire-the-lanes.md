# Wire the Lanes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the six modules built on 2026-08-16 reachable, so Lane A runs twelve steps instead of eight and Lanes B and C exist as running services rather than as tested classes with no callers.

**Architecture:** A `DocumentPreparer` in `enrich/` performs Lane A steps 6–9 on a canonical document and returns the resolved attribute policy alongside it; the Solr adapter accepts that policy so step 11 projects through the registry. Lanes B and C become thin services with HTTP entry points, and Lane B's high-water mark moves from a process-local dict into Postgres. A new layering test fails the build when a module has no caller outside its own tests, so the "built but unreachable" defect cannot recur silently.

**Tech Stack:** Python 3.13 / uv · pydantic v2 · FastAPI · SQLAlchemy Core · Solr 10 (local, no Docker) · Postgres 17 (brew) · pytest against live services, no mocks.

---

## Why this plan exists

Verified by grep on 2026-08-16, not from memory:

| Module | Callers outside its own tests |
|---|---|
| `enrich/normalise.py` | **0** |
| `enrich/derive.py` | **0** |
| `enrich/classify.py` | **0** |
| `feed/fast_lane.py` | **0** |
| `feed/relations.py` | **0** |
| `SolrAdapter.atomic_update` | **0** |
| `cpd_to_solr_doc(doc, policy=...)` | **0** — `IngestService` never passes a policy |

`grep -cE "policy|normalise|derive|classify" src/csearch/feed/service.py` returns **0**. Lane A runs its original eight steps. The pipeline document says twelve.

This is the same defect class the capability manifest exists to catch, one level up: the manifest proves a *field* reaches the index, and nothing proves a *module* reaches production.

## The layering constraint that shapes the design

`tests/test_layering.py` forbids `enrich/` from importing `sqlalchemy`, `csearch.index`, `csearch.fragments` and `csearch.query`.

So **`DocumentPreparer` cannot hold the registry store.** It takes an injected
`policy_resolver` callable, and the composition root (`api/deps.py`) is what
binds that callable to `AttributeRegistryStore`. This is the same arrangement
`enrichers` already uses, for the same reason.

🔴 **`registry/` is not yet in `FORBIDDEN`.** The layering test's own comment says
"Adding a module means adding it to FORBIDDEN", and the registry was added
without it — so nothing currently checks that the attribute model stays
engine-agnostic. Task 8 closes that.

---

## File Structure

**Created**

| File | Responsibility |
|---|---|
| `src/csearch/enrich/prepare.py` | `DocumentPreparer`: Lane A steps 6, 7, 8, 9 over one CPD. Returns `(CPD, AttributePolicy \| None)`. Knows nothing about SQL or Solr. |
| `src/csearch/feed/watermark.py` | `WatermarkStore`: durable per-document high-water marks for Lane B. |
| `src/csearch/feed/schema.py` | `fast_lane_watermarks` and `bundle_dependencies` tables, on fragments' MetaData. |
| `src/csearch/feed/bundles.py` | `BundleDependencyStore`: component → bundles, for Lane C. |
| `tests/enrich/test_prepare.py` | Preparer behaviour, no I/O. |
| `tests/feed/test_watermark.py` | Durable watermark, live Postgres. |
| `tests/feed/test_lane_wiring.py` | Lane A actually runs the new steps, end to end. |
| `tests/test_module_reachability.py` | Fails when a module has no caller outside its own tests. |

**Modified**

| File | Change |
|---|---|
| `src/csearch/index/solr.py` | `upsert()` accepts per-document policies so step 11 reaches Solr. |
| `src/csearch/feed/service.py` | `_project` and `reindex` run the preparer; `IngestService` takes one. |
| `src/csearch/feed/fast_lane.py` | Takes a `WatermarkStore` instead of an in-process dict. |
| `src/csearch/feed/relations.py` | Takes a `BundleDependencyStore` instead of an injected dict. |
| `src/csearch/api/deps.py` | Builds the preparer, the fast lane and the relation lane. |
| `src/csearch/api/app.py` | `POST /price/{domain}` and `POST /relations`. |
| `src/csearch/api/schemas.py` | `PriceBatch`, `PriceRecord`, `RelationEvent`. |
| `tests/test_layering.py` | `registry` added to `FORBIDDEN`. |
| `tests/conftest.py` · `ops/bin/init-db.sh` | Register `csearch.feed.schema`. |
| `docs/superpowers/specs/2026-08-15-indexing-steps.md` | Status: the lanes are wired. |

---

# PHASE 1 — Lane A runs twelve steps

### Task 1: `DocumentPreparer` — steps 6, 7, 8 and 9

**Files:**
- Create: `src/csearch/enrich/prepare.py`
- Test: `tests/enrich/test_prepare.py`

- [ ] **Step 1: Write the failing test**

Create `tests/enrich/test_prepare.py`:

```python
"""Lane A steps 6-9 over one document.

No SQL and no Solr here, deliberately: `tests/test_layering.py` forbids enrich/
from importing sqlalchemy, so the preparer takes an injected policy resolver and
the composition root is what binds it to the registry store.
"""

from csearch.enrich.prepare import DocumentPreparer
from csearch.model.document import CPD, Attribute, Content, Identity, Scope
from csearch.model.enums import RecordType
from csearch.registry.model import AttributeDef, AttributePolicy


def product(*attrs: Attribute) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id="P1",
                          sku="SKU1"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "A Title"}, brand="Acme"),
        attributes=list(attrs),
    )


def resolver(*defs: AttributeDef):
    policy = AttributePolicy(definitions={d.key: d for d in defs})
    return lambda tenant_id, product_type, category_paths: policy


def test_attribute_keys_are_normalised():
    """The concrete bug: a tenant sending `color` got a field nobody faceted,
    because the default facet set named `attr_s_color` and normalisation did not
    exist."""
    prep = DocumentPreparer(policy_resolver=resolver())
    doc, _ = prep.prepare(product(Attribute(key="Color", value="Navy")))
    assert doc.attributes[0].key == "colour"


def test_attribute_values_are_canonicalised():
    prep = DocumentPreparer(policy_resolver=resolver())
    doc, _ = prep.prepare(product(Attribute(key="capacity", value="16gb")))
    assert doc.attributes[0].value == "16 GB"


def test_a_colour_family_attribute_is_derived():
    """A swatch facet cannot offer 400 shades. The family is a NEW attribute,
    not a replacement: a shopper filtering 'navy' must still find navy."""
    prep = DocumentPreparer(policy_resolver=resolver())
    doc, _ = prep.prepare(product(Attribute(key="colour", value="navy")))
    keys = {a.key: a.value for a in doc.attributes}
    assert keys["colour"] == "navy"
    assert keys["colour_family"] == "blue"


def test_an_unknown_colour_derives_no_family():
    """None rather than a guess: a wrong family is invisible to everyone except
    the shopper who filtered by it."""
    prep = DocumentPreparer(policy_resolver=resolver())
    doc, _ = prep.prepare(product(Attribute(key="colour", value="chartreuse")))
    assert all(a.key != "colour_family" for a in doc.attributes)


def test_derived_keys_are_written_onto_the_document():
    prep = DocumentPreparer(policy_resolver=resolver())
    doc, _ = prep.prepare(product(Attribute(key="colour", value="navy")))
    assert doc.identity.rollup_key
    assert doc.derived.completeness_score > 0


def test_the_policy_is_resolved_and_returned():
    prep = DocumentPreparer(policy_resolver=resolver(
        AttributeDef(tenant_id="acme", key="colour")))
    _, policy = prep.prepare(product(Attribute(key="colour", value="navy")))
    assert policy is not None
    assert policy.for_key("colour") is not None


def test_without_a_resolver_the_policy_is_None_not_an_empty_one():
    """🔴 An empty policy means 'the registry governs nothing, project nothing'.
    None means 'there is no registry, use the pre-registry path'. Collapsing the
    two would empty every document's attributes the moment the registry is
    unreachable."""
    prep = DocumentPreparer(policy_resolver=None)
    _, policy = prep.prepare(product(Attribute(key="colour", value="navy")))
    assert policy is None


def test_a_failing_resolver_falls_back_rather_than_losing_the_document():
    """Ingestion must not stop because the registry is down. It must say so."""
    def boom(*args):
        raise RuntimeError("registry unreachable")

    prep = DocumentPreparer(policy_resolver=boom)
    doc, policy = prep.prepare(product(Attribute(key="colour", value="navy")))
    assert policy is None
    assert doc.meta.provenance.get("policy_error")


def test_classification_sets_a_product_type_when_confident():
    class Sure:
        def classify(self, text):
            from csearch.enrich.classify import Classification
            return Classification("appliances", 0.91, "electronics", 0.2)

    prep = DocumentPreparer(policy_resolver=resolver(), classifier=Sure())
    doc, _ = prep.prepare(product())
    assert doc.meta.enrichment["product_type"] == "appliances"


def test_an_unconfident_classification_records_the_refusal_not_a_guess():
    class Unsure:
        def classify(self, text):
            from csearch.enrich.classify import Classification
            return Classification(None, 0.71, "electronics", 0.01)

    prep = DocumentPreparer(policy_resolver=resolver(), classifier=Unsure())
    doc, _ = prep.prepare(product())
    assert "product_type" not in doc.meta.enrichment
    assert doc.meta.enrichment["product_type_refused"] == "electronics@0.710"


def test_preparation_does_not_mutate_the_document_it_was_given():
    """The caller may still hold the original -- reindex assembles once and
    could reasonably reuse it."""
    original = product(Attribute(key="Color", value="Navy"))
    prep = DocumentPreparer(policy_resolver=resolver())
    prep.prepare(original)
    assert original.attributes[0].key == "Color"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/enrich/test_prepare.py -v`

Expected: collection error — `ModuleNotFoundError: No module named 'csearch.enrich.prepare'`

- [ ] **Step 3: Write the implementation**

Create `src/csearch/enrich/prepare.py`:

```python
"""Lane A steps 6 to 9, over one canonical document.

    6  normalisation   attribute keys and values made canonical
    7  classification  product_type, when the model is confident
    8  policy          the registry's answer for THIS product
    9  derivation      rollup_key, dedup_key, completeness

Step 11 (policy-driven mapping) is not here: it belongs to the projection, and
this module may not import csearch.index. What it does is RETURN the policy so
the caller can hand it to the adapter.

Why an injected resolver
------------------------
`tests/test_layering.py` forbids enrich/ from importing sqlalchemy, so this
cannot hold `AttributeRegistryStore`. The composition root binds the callable,
exactly as it already does for `enrichers`. That is not a workaround: a document
transform that could reach the database would be a document transform nobody
could run offline.
"""

from __future__ import annotations

from collections.abc import Callable

from csearch.enrich.derive import completeness_score, dedup_key, rollup_key
from csearch.enrich.normalise import colour_family, normalise_key, normalise_value
from csearch.model.document import CPD, Attribute
from csearch.registry.model import AttributePolicy

PolicyResolver = Callable[[str, str | None, list[str]], AttributePolicy]

_COLOUR_KEYS = ("colour",)


class DocumentPreparer:
    def __init__(self, policy_resolver: PolicyResolver | None = None,
                 classifier=None) -> None:
        self._resolve = policy_resolver
        self._classifier = classifier

    def prepare(self, doc: CPD) -> tuple[CPD, AttributePolicy | None]:
        # Copy first. The caller may still hold the original -- reindex()
        # assembles once and could reasonably reuse it -- and a transform that
        # mutates its input makes that a bug nobody would look for.
        prepared = doc.model_copy(deep=True)

        prepared.attributes = self._normalise_attributes(prepared.attributes)
        product_type = self._classify(prepared)
        policy = self._policy(prepared, product_type)
        self._derive(prepared, policy)
        return prepared, policy

    # ---------- step 6 ----------

    def _normalise_attributes(self, attributes: list[Attribute]) -> list[Attribute]:
        out: list[Attribute] = []
        seen: set[str] = set()
        for attr in attributes:
            key = normalise_key(attr.key)
            out.append(attr.model_copy(update={
                "key": key, "value": normalise_value(attr.value),
            }))
            seen.add(key)

        # colour_family is ADDED, never substituted. A shopper filtering "navy"
        # must still find navy; the family is what a swatch facet groups by.
        for attr in list(out):
            if attr.key in _COLOUR_KEYS and attr.key + "_family" not in seen:
                family = colour_family(str(attr.value))
                if family:
                    out.append(Attribute(key=f"{attr.key}_family", value=family,
                                         facetable=True))
        return out

    # ---------- step 7 ----------

    def _classify(self, doc: CPD) -> str | None:
        if self._classifier is None:
            return None
        title = next(iter(doc.content.title.values()), "")
        text = f"{title} {doc.content.brand or ''}".strip()
        result = self._classifier.classify(text)
        if result.product_type:
            doc.meta.enrichment["product_type"] = result.product_type
            return result.product_type
        if result.runner_up:
            # The refusal is recorded WITH its numbers. "Not confident, and here
            # is how close it was" is actionable; a silent absence is not.
            doc.meta.enrichment["product_type_refused"] = (
                f"{result.runner_up}@{result.score:.3f}"
            )
        return None

    # ---------- step 8 ----------

    def _policy(self, doc: CPD, product_type: str | None) -> AttributePolicy | None:
        if self._resolve is None:
            # 🔴 None, not an empty policy. An empty one means "the registry
            # governs nothing, so project nothing", which would empty every
            # document's attributes. None means "there is no registry".
            return None
        try:
            return self._resolve(doc.scope.tenant_id, product_type,
                                 list(doc.taxonomy.category_paths))
        except Exception as exc:  # noqa: BLE001 -- a registry outage must not stop ingestion
            doc.meta.provenance["policy_error"] = str(exc)
            return None

    # ---------- step 9 ----------

    @staticmethod
    def _derive(doc: CPD, policy: AttributePolicy | None) -> None:
        axes = policy.variant_axes if policy else []
        doc.identity.rollup_key = rollup_key(doc, axes)
        doc.meta.provenance["dedup_key"] = dedup_key(doc)
        doc.derived.completeness_score = completeness_score(doc)
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `uv run pytest tests/enrich/test_prepare.py -v`

Expected: 11 passed

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff check src/csearch/enrich/prepare.py tests/enrich/test_prepare.py
git add src/csearch/enrich/prepare.py tests/enrich/test_prepare.py
git commit -m "feat(enrich): DocumentPreparer -- Lane A steps 6 to 9 over one document

normalise, classify, resolve policy, derive. Takes an injected policy resolver
because tests/test_layering.py forbids enrich/ from importing sqlalchemy, and a
document transform that could reach the database is one nobody can run offline.

A missing registry yields None, never an empty policy: an empty one means
'govern nothing, project nothing' and would empty every document."
```

---

### Task 2: The adapter carries a policy into the projection (step 11)

**Files:**
- Modify: `src/csearch/index/solr.py` — `upsert`
- Test: `tests/index/test_upsert_policy.py`

- [ ] **Step 1: Write the failing test**

Create `tests/index/test_upsert_policy.py`:

```python
"""Step 11 has to REACH Solr. cpd_to_solr_doc has accepted a policy since it was
written; nothing ever passed one, so the registry governed nothing in practice.
"""

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Attribute, Content, Identity, Scope
from csearch.model.enums import RecordType
from csearch.registry.model import AttributeDef, AttributePolicy


def product(sku: str) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=f"P-{sku}",
                          sku=sku),
        scope=Scope(tenant_id="upsertpol", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "A Title"}),
        attributes=[Attribute(key="colour", value="red"),
                    Attribute(key="ungoverned", value="x")],
    )


@pytest.fixture
def adapter():
    return SolrAdapter("http://localhost:8983/solr")


def _sent(adapter, monkeypatch):
    captured = {}

    def fake_post(url, json):
        captured["body"] = json

        class R:
            def raise_for_status(self):
                return None

        return R()

    monkeypatch.setattr(adapter._client, "post", fake_post)
    return captured


def test_without_a_policy_every_attribute_is_projected(adapter, monkeypatch):
    captured = _sent(adapter, monkeypatch)
    adapter.upsert([product("U1")], "catalog")
    doc = captured["body"][0]
    assert doc["attr_s_colour"] == "red"
    assert doc["attr_s_ungoverned"] == "x"
    assert doc["attributes_projected_by"] == "value_type"


def test_a_policy_is_applied_per_document(adapter, monkeypatch):
    captured = _sent(adapter, monkeypatch)
    doc = product("U2")
    policy = AttributePolicy(definitions={
        "colour": AttributeDef(tenant_id="upsertpol", key="colour")})
    adapter.upsert([doc], "catalog", policies={doc.doc_id: policy})
    sent = captured["body"][0]
    assert sent["attr_s_colour"] == "red"
    assert "attr_s_ungoverned" not in sent
    assert sent["attributes_projected_by"] == "registry"


def test_a_document_with_no_entry_in_the_map_uses_the_fallback_path(
        adapter, monkeypatch):
    """A partial policy map must not silently empty the documents it omits."""
    captured = _sent(adapter, monkeypatch)
    governed, ungoverned = product("U3"), product("U4")
    policy = AttributePolicy(definitions={
        "colour": AttributeDef(tenant_id="upsertpol", key="colour")})
    adapter.upsert([governed, ungoverned], "catalog",
                   policies={governed.doc_id: policy})
    by_id = {d["id"]: d for d in captured["body"]}
    assert by_id[governed.doc_id]["attributes_projected_by"] == "registry"
    assert by_id[ungoverned.doc_id]["attributes_projected_by"] == "value_type"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/index/test_upsert_policy.py -v`

Expected: FAIL — `TypeError: upsert() got an unexpected keyword argument 'policies'`

- [ ] **Step 3: Change `upsert`**

In `src/csearch/index/solr.py`, replace:

```python
    def upsert(self, docs: list[CPD], collection: str) -> None:
        payload = [cpd_to_solr_doc(d) for d in docs]
        r = self._client.post(f"{self._base}/{collection}/update", json=payload)
        r.raise_for_status()
```

with:

```python
    def upsert(self, docs: list[CPD], collection: str,
               policies: dict[str, AttributePolicy] | None = None) -> None:
        """`policies` is Lane A step 11: the registry's answer per document.

        Keyed by doc_id rather than passed alongside, because a list-position
        pairing silently mis-assigns policies the moment a caller filters the
        batch. A document missing from the map projects by value type -- the
        pre-registry path -- rather than projecting nothing.
        """
        policies = policies or {}
        payload = [cpd_to_solr_doc(d, policies.get(d.doc_id)) for d in docs]
        r = self._client.post(f"{self._base}/{collection}/update", json=payload)
        r.raise_for_status()
```

Add the import beside the others:

```python
from csearch.registry.model import AttributePolicy
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `uv run pytest tests/index/test_upsert_policy.py -v`

Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add src/csearch/index/solr.py tests/index/test_upsert_policy.py
git commit -m "feat(index): upsert carries a per-document attribute policy

cpd_to_solr_doc has accepted a policy since it was written and nothing ever
passed one, so the registry governed nothing in practice. Keyed by doc_id, not
by list position, which silently mis-assigns the moment a caller filters."
```

---

### Task 3: `IngestService` runs the preparer

**Files:**
- Modify: `src/csearch/feed/service.py` — `__init__`, `_project`, `reindex`
- Test: `tests/feed/test_lane_wiring.py`

- [ ] **Step 1: Write the failing test**

Create `tests/feed/test_lane_wiring.py`:

```python
"""Lane A runs TWELVE steps, proven through the service rather than asserted.

`grep -cE "policy|normalise|derive|classify" src/csearch/feed/service.py`
returned 0 on 2026-08-16: every module built that day had zero callers, and the
pipeline document said twelve while the code ran eight.
"""

import pytest

from csearch.enrich.prepare import DocumentPreparer
from csearch.feed.service import IngestService
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import FragmentStore
from csearch.index.solr import SolrAdapter
from csearch.model.enums import Domain
from csearch.registry.model import AttributeDef, AttributePolicy

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"
TENANT = "lanewiring"


def catalog_record(sku: str, colour: str = "Navy") -> dict:
    return {
        "resolution_key": sku,
        "source_version": 1,
        "payload": {
            "record_type": "simple", "product_id": f"P-{sku}", "sku": sku,
            "site_id": "US", "catalog_id": "master", "locale": "en-US",
            "title": {"en-US": f"Product {sku}"}, "brand": "Acme",
            "attributes": [{"key": "Color", "value": colour}],
        },
    }


@pytest.fixture
def service(db, solr_url):
    adapter = SolrAdapter(solr_url)
    try:
        adapter.build_projection(COLLECTION, "catalog")
    except Exception:
        pass
    policy = AttributePolicy(definitions={
        "colour": AttributeDef(tenant_id=TENANT, key="colour"),
        "colour_family": AttributeDef(tenant_id=TENANT, key="colour_family"),
    })
    svc = IngestService(
        store=FragmentStore(db),
        adapter=adapter,
        collection=COLLECTION,
        precedence=PrecedenceConfig(order={d: ["pim"] for d in Domain}),
        preparer=DocumentPreparer(policy_resolver=lambda *a: policy),
    )
    yield svc, adapter
    adapter.delete_by_query(COLLECTION, f"tenant_id:{TENANT}")


def _doc(adapter, sku: str) -> dict:
    import httpx
    r = httpx.get(f"{adapter._base}/{COLLECTION}/select", params={
        "q": f'sku:"{sku}"',
        "fl": "sku,attr_s_colour,attr_s_colour_family,attributes_projected_by,rollup_key",
        "wt": "json",
    }, timeout=30.0)
    r.raise_for_status()
    docs = r.json()["response"]["docs"]
    return docs[0] if docs else {}


def test_step_6_normalisation_reaches_the_index(service):
    """The feed sends `Color`; the index must hold `attr_s_colour`."""
    svc, adapter = service
    svc.ingest(TENANT, "pim", Domain.CATALOG, "b1", [catalog_record("LW1")])
    adapter.commit(COLLECTION)
    assert _doc(adapter, "LW1").get("attr_s_colour") == "Navy"


def test_step_6_derives_a_colour_family(service):
    svc, adapter = service
    svc.ingest(TENANT, "pim", Domain.CATALOG, "b2", [catalog_record("LW2")])
    adapter.commit(COLLECTION)
    assert _doc(adapter, "LW2").get("attr_s_colour_family") == "blue"


def test_step_11_projects_through_the_registry(service):
    svc, adapter = service
    svc.ingest(TENANT, "pim", Domain.CATALOG, "b3", [catalog_record("LW3")])
    adapter.commit(COLLECTION)
    assert _doc(adapter, "LW3").get("attributes_projected_by") == "registry"


def test_step_9_writes_a_rollup_key(service):
    svc, adapter = service
    svc.ingest(TENANT, "pim", Domain.CATALOG, "b4", [catalog_record("LW4")])
    adapter.commit(COLLECTION)
    assert _doc(adapter, "LW4").get("rollup_key")


def test_a_service_with_no_preparer_still_ingests(service, db, solr_url):
    """The pre-registry path must keep working, or every existing deployment
    breaks on upgrade."""
    adapter = SolrAdapter(solr_url)
    svc = IngestService(
        store=FragmentStore(db), adapter=adapter, collection=COLLECTION,
        precedence=PrecedenceConfig(order={d: ["pim"] for d in Domain}),
    )
    report = svc.ingest(TENANT, "pim", Domain.CATALOG, "b5",
                        [catalog_record("LW5")])
    adapter.commit(COLLECTION)
    assert report.projected == 1
    assert _doc(adapter, "LW5").get("attributes_projected_by") == "value_type"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/feed/test_lane_wiring.py -v`

Expected: FAIL — `TypeError: IngestService.__init__() got an unexpected keyword argument 'preparer'`

- [ ] **Step 3: Accept and run the preparer**

In `src/csearch/feed/service.py`, change `__init__` — replace:

```python
        precedence: PrecedenceConfig,
        enrichers: list | None = None,
    ) -> None:
        self._store = store
        self._engine = store._engine
        self._adapter = adapter
        self._collection = collection
        self._precedence = precedence
        self._assembler = Assembler(precedence)
        self._enrichers = enrichers or []
        self._reports: dict[str, IngestReport] = {}
```

with:

```python
        precedence: PrecedenceConfig,
        enrichers: list | None = None,
        preparer=None,
    ) -> None:
        self._store = store
        self._engine = store._engine
        self._adapter = adapter
        self._collection = collection
        self._precedence = precedence
        self._assembler = Assembler(precedence)
        self._enrichers = enrichers or []
        # Lane A steps 6-9. Injected rather than constructed here for the same
        # reason `enrichers` is: this module may not import sqlalchemy-bound
        # stores, and the composition root is what knows about the registry.
        # None keeps the pre-registry path, so an existing deployment upgrades
        # without its attributes changing shape.
        self._preparer = preparer
        self._reports: dict[str, IngestReport] = {}
```

Then replace `_project`:

```python
    def _project(self, tenant_id: str, keys: list[str]) -> int:
        docs = [d for k in keys if (d := self.assemble_one(tenant_id, k)) is not None]
        if not docs:
            return 0
        for enricher in self._enrichers:
            enricher.run(docs)
        self._adapter.upsert(docs, self._collection)
        self._adapter.commit(self._collection)
        return len(docs)
```

with:

```python
    def _project(self, tenant_id: str, keys: list[str]) -> int:
        docs = [d for k in keys if (d := self.assemble_one(tenant_id, k)) is not None]
        if not docs:
            return 0
        docs, policies = self._prepare(docs)
        # Enrichment AFTER preparation: the embedder reads title and brand, and
        # step 6 may have rewritten what it is about to encode. Encoding the
        # un-normalised text would cache a hash for a document that no longer
        # exists.
        for enricher in self._enrichers:
            enricher.run(docs)
        self._adapter.upsert(docs, self._collection, policies=policies)
        self._adapter.commit(self._collection)
        return len(docs)

    def _prepare(self, docs: list[CPD]) -> tuple[list[CPD], dict]:
        """Lane A steps 6 to 9, per document."""
        if self._preparer is None:
            return docs, {}
        prepared, policies = [], {}
        for doc in docs:
            ready, policy = self._preparer.prepare(doc)
            prepared.append(ready)
            if policy is not None:
                policies[ready.doc_id] = policy
        return prepared, policies
```

And in `reindex`, replace:

```python
            docs = [d for k in chunk if (d := self.assemble_one(tenant_id, k)) is not None]
            if not docs:
                continue
            for enricher in self._enrichers:
                enricher.run(docs)
            self._adapter.upsert(docs, target)
```

with:

```python
            docs = [d for k in chunk if (d := self.assemble_one(tenant_id, k)) is not None]
            if not docs:
                continue
            docs, policies = self._prepare(docs)
            for enricher in self._enrichers:
                enricher.run(docs)
            self._adapter.upsert(docs, target, policies=policies)
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `uv run pytest tests/feed/test_lane_wiring.py -v`

Expected: 5 passed

- [ ] **Step 5: Run the whole suite**

Run: `uv run pytest 2>&1 | tail -3`

Expected: all pass. Then `./ops/bin/init-db.sh && ./ops/bin/init-workbench.sh`.

- [ ] **Step 6: Commit**

```bash
git add src/csearch/feed/service.py tests/feed/test_lane_wiring.py
git commit -m "feat(feed): Lane A runs twelve steps instead of eight

The preparer runs BEFORE enrichment: the embedder reads title and brand, and
normalisation may have rewritten what it is about to encode.

reindex() gets the same treatment as ingest(), because a rebuild that projected
differently from a feed would be a defect nobody could reproduce."
```

---

### Task 4: The composition root builds the preparer

**Files:**
- Modify: `src/csearch/api/deps.py` — `ingest()`

- [ ] **Step 1: Bind the resolver to the registry store**

In `src/csearch/api/deps.py`, inside `ingest()`, replace:

```python
        self._ingest = IngestService(
            store=FragmentStore(self.engine),
            adapter=self.adapter,
            collection=self.settings.collection,
            precedence=precedence,
            enrichers=enrichers,
        )
```

with:

```python
        # The ONE place that knows both the registry store and the preparer.
        # enrich/ may not import sqlalchemy, so this callable is the seam.
        from csearch.enrich.prepare import DocumentPreparer

        classifier = None
        if self.embedder is not None:
            from csearch.enrich.classify import ZeroShotClassifier

            classifier = ZeroShotClassifier(self.embedder)

        preparer = DocumentPreparer(
            policy_resolver=lambda tenant_id, product_type, category_paths:
                self.registry.policy_for(tenant_id, product_type, category_paths),
            classifier=classifier,
        )
        self._ingest = IngestService(
            store=FragmentStore(self.engine),
            adapter=self.adapter,
            collection=self.settings.collection,
            precedence=precedence,
            enrichers=enrichers,
            preparer=preparer,
        )
```

- [ ] **Step 2: Verify the wiring end to end**

Run:

```bash
uv run pytest tests/api/test_feed_api.py -q
```

Expected: all pass — the feed endpoint now runs twelve steps.

- [ ] **Step 3: Commit**

```bash
git add src/csearch/api/deps.py
git commit -m "feat(api): wire the preparer into the running ingest service

Classification is enabled only when an embedder is present: it reuses the model
already loaded for text_vector, and a deployment without one must not fail to
ingest."
```

---

# PHASE 2 — Lane B becomes a service

### Task 5: A durable high-water mark

`FastLane` keeps its high-water marks in a process-local dict. N uvicorn workers
means N marks, so a stale replay lands through a different worker — the module
says so and does not fix it.

**Files:**
- Create: `src/csearch/feed/schema.py`, `src/csearch/feed/watermark.py`
- Test: `tests/feed/test_watermark.py`
- Modify: `tests/conftest.py`, `ops/bin/init-db.sh`

- [ ] **Step 1: Write the failing test**

Create `tests/feed/test_watermark.py`:

```python
"""Lane B's monotonic guard, made durable.

In-process marks mean N workers keep N marks, so a stale replay lands through
whichever worker has not seen the newer version. The guard looked correct in a
single-process test and was wrong in every real deployment.
"""

import pytest

from csearch.feed.watermark import WatermarkStore


@pytest.fixture
def marks(db):
    return WatermarkStore(db)


def test_an_unseen_document_admits_any_version(marks):
    assert marks.admit("acme", "acme!US!S1", 1) is True


def test_a_newer_version_is_admitted(marks):
    marks.admit("acme", "acme!US!S1", 1)
    assert marks.admit("acme", "acme!US!S1", 2) is True


def test_an_older_version_is_refused(marks):
    marks.admit("acme", "acme!US!S1", 5)
    assert marks.admit("acme", "acme!US!S1", 2) is False


def test_the_same_version_is_refused_as_a_replay(marks):
    """`<=`, not `<`. A source resending the version it already sent is a
    replay, and treating it as new re-applies whatever that payload said."""
    marks.admit("acme", "acme!US!S1", 3)
    assert marks.admit("acme", "acme!US!S1", 3) is False


def test_a_refused_version_does_not_lower_the_mark(marks):
    marks.admit("acme", "acme!US!S1", 5)
    marks.admit("acme", "acme!US!S1", 2)
    assert marks.admit("acme", "acme!US!S1", 4) is False
    assert marks.admit("acme", "acme!US!S1", 6) is True


def test_marks_are_scoped_per_tenant(marks):
    """Two tenants sharing a doc_id shape must not share a watermark."""
    marks.admit("acme", "x!US!S1", 5)
    assert marks.admit("globex", "x!US!S1", 1) is True


def test_a_second_store_on_the_same_database_sees_the_same_marks(db):
    """The point of the whole task: this is what an in-process dict cannot do,
    and what a second uvicorn worker is."""
    WatermarkStore(db).admit("acme", "acme!US!S1", 7)
    assert WatermarkStore(db).admit("acme", "acme!US!S1", 6) is False
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/feed/test_watermark.py -v`

Expected: collection error — `ModuleNotFoundError: No module named 'csearch.feed.watermark'`

- [ ] **Step 3: Write the schema and the store**

Create `src/csearch/feed/schema.py`:

```python
from sqlalchemy import BigInteger, Column, DateTime, String, Table, func

from csearch.fragments.schema import metadata

# Reusing fragments' MetaData is DELIBERATE, as rules/schema.py and
# registry/schema.py both do: the `db` fixture calls create_all on that one
# object, and a second MetaData leaves this table uncreated with no error until
# the first query.
fast_lane_watermarks = Table(
    "fast_lane_watermarks",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("doc_id", String, primary_key=True),
    Column("source_version", BigInteger, nullable=False),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

bundle_dependencies = Table(
    "bundle_dependencies",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("component_id", String, primary_key=True),
    Column("bundle_id", String, primary_key=True),
)

__all__ = ["bundle_dependencies", "fast_lane_watermarks", "metadata"]
```

Create `src/csearch/feed/watermark.py`:

```python
"""Per-document high-water marks for Lane B, in Postgres.

The guard is enforced by the DATABASE, not by a read-then-write in Python: two
workers processing the same document concurrently would both read the old mark
and both admit. `ON CONFLICT DO UPDATE ... WHERE excluded.source_version >
fast_lane_watermarks.source_version` makes the comparison atomic, and the row
count tells the caller whether it won.
"""

from __future__ import annotations

from sqlalchemy import Engine
from sqlalchemy.dialects.postgresql import insert

from csearch.feed.schema import fast_lane_watermarks


class WatermarkStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def admit(self, tenant_id: str, doc_id: str, source_version: int) -> bool:
        """True when this version is newer than anything seen for the document.

        A refused version leaves the stored mark untouched, so a burst of stale
        replays cannot walk the watermark backwards.
        """
        stmt = (
            insert(fast_lane_watermarks)
            .values(tenant_id=tenant_id, doc_id=doc_id,
                    source_version=source_version)
            .on_conflict_do_update(
                index_elements=["tenant_id", "doc_id"],
                set_={"source_version": source_version},
                where=fast_lane_watermarks.c.source_version < source_version,
            )
        )
        with self._engine.begin() as conn:
            return conn.execute(stmt).rowcount > 0
```

- [ ] **Step 4: Register the tables**

In `tests/conftest.py`, beside the other schema imports, add:

```python
    import csearch.feed.schema  # noqa: F401 -- registers fast_lane_watermarks + bundle_dependencies
```

In `ops/bin/init-db.sh`, beside the other imports, add:

```python
import csearch.feed.schema  # noqa: F401  -- registers fast_lane_watermarks + bundle_dependencies
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `./ops/bin/init-db.sh && uv run pytest tests/feed/test_watermark.py -v`

Expected: 7 passed

- [ ] **Step 6: Commit**

```bash
git add src/csearch/feed/schema.py src/csearch/feed/watermark.py tests/feed/test_watermark.py tests/conftest.py ops/bin/init-db.sh
git commit -m "feat(feed): durable high-water marks for Lane B

In-process marks meant N workers kept N marks, so a stale replay landed through
whichever worker had not seen the newer version -- correct in a single-process
test and wrong in every real deployment.

The comparison is done by Postgres, not by a read-then-write in Python: two
workers on the same document would both read the old mark and both admit."
```

---

### Task 6: `FastLane` uses the durable store, and gets an endpoint

**Files:**
- Modify: `src/csearch/feed/fast_lane.py`, `src/csearch/api/deps.py`, `src/csearch/api/app.py`, `src/csearch/api/schemas.py`
- Test: `tests/api/test_price_api.py`

- [ ] **Step 1: Write the failing test**

Create `tests/api/test_price_api.py`:

```python
"""Lane B over HTTP. The tenant comes from the KEY, exactly as it does for
search and for the catalogue feed: a price feed that can name its own tenant can
reprice another tenant's catalogue.
"""

import pytest

pytestmark = pytest.mark.live


def _batch(batch_id: str, doc_id: str, version: int, fields: dict) -> dict:
    return {"source_id": "erp", "batch_id": batch_id, "records": [
        {"doc_id": doc_id, "source_version": version, "fields": fields}]}


def test_a_price_update_is_accepted(client):
    r = client.post("/price/inventory",
                    json=_batch("p1", "acme!US!SKU1", 1, {"inv_total_i": 12}))
    assert r.status_code == 200
    assert r.json()["applied"] == 1


def test_a_stale_replay_is_reported_over_http(client):
    """The response ALWAYS carries dropped_stale, for the same reason the
    catalogue feed's does: a source replaying an old export would otherwise read
    'applied' and believe it had updated everything."""
    client.post("/price/inventory",
                json=_batch("p2a", "acme!US!SKU2", 5, {"inv_total_i": 50}))
    r = client.post("/price/inventory",
                    json=_batch("p2b", "acme!US!SKU2", 2, {"inv_total_i": 0}))
    assert r.json()["dropped_stale"] == 1
    assert r.json()["applied"] == 0


def test_a_non_fast_lane_field_is_rejected_with_a_reason(client):
    r = client.post("/price/inventory", json=_batch(
        "p3", "acme!US!SKU3", 1, {"availability_s": "out_of_stock"}))
    assert r.json()["applied"] == 0
    assert "not a fast-lane field" in r.json()["rejected"][0]["reason"]


def test_the_endpoint_requires_authentication(anonymous_client):
    r = anonymous_client.post("/price/inventory", json=_batch(
        "p4", "acme!US!SKU4", 1, {"inv_total_i": 1}))
    assert r.status_code == 401


def test_a_search_only_key_cannot_reprice(search_only_client):
    """`admin` does not imply `search` and `search` does not imply `admin`: a
    storefront key must not be able to rewrite prices."""
    r = search_only_client.post("/price/inventory", json=_batch(
        "p5", "acme!US!SKU5", 1, {"inv_total_i": 1}))
    assert r.status_code == 403
```

Fixtures are the ones `tests/api/conftest.py` already provides: `client` is
pre-authenticated as tenant `acme` with both scopes, `anonymous_client` carries
no credential, and `search_only_client` holds `search` alone.

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/api/test_price_api.py -v`

Expected: FAIL with 404 — the route does not exist.

- [ ] **Step 3: Make `FastLane` take the durable store**

In `src/csearch/feed/fast_lane.py`, replace the constructor:

```python
    def __init__(self, adapter: SolrAdapter, collection: str) -> None:
        self._adapter = adapter
        self._collection = collection
        # doc_id -> highest source_version applied. In-process, which is a real
        # limitation: N workers keep N high-water marks, so a stale replay can
        # still land through a different worker. Postgres-backed is the correct
        # home; this is honest about being a single-process guard.
        self._high_water: dict[str, int] = {}
```

with:

```python
    def __init__(self, adapter: SolrAdapter, collection: str,
                 watermarks, tenant_id: str) -> None:
        self._adapter = adapter
        self._collection = collection
        # Postgres-backed, so the guard holds across workers. An in-process dict
        # meant N workers kept N marks and a stale replay landed through
        # whichever one had not seen the newer version.
        self._watermarks = watermarks
        self._tenant_id = tenant_id
```

Replace the guard in `apply`:

```python
            # Step 2. `<=` not `<`: replaying the SAME version is a replay.
            if version <= self._high_water.get(doc_id, -1):
                report.dropped_stale += 1
                continue
```

with:

```python
            # Step 2, decided by Postgres so two workers cannot both admit.
            if not self._watermarks.admit(self._tenant_id, doc_id, version):
                report.dropped_stale += 1
                continue
```

And delete the two lines that maintained the dict:

```python
            self._high_water[doc_id] = version
```

⚠️ The mark is now claimed BEFORE the write. A patch that then fails leaves the
mark advanced, so that version will not be retried. That is the correct trade
for a fast lane — the next tick supersedes it in seconds — but it must be
written down rather than discovered. Add this to the class docstring:

```python
    🔴 The watermark is claimed BEFORE the Solr write, so a failed patch leaves
    that version un-retryable. For stock and price that is right: the next tick
    supersedes it within seconds, and holding the mark back would let a
    concurrent worker apply an older value. It would be wrong for any field
    where a missed update is permanent.
```

- [ ] **Step 4: Update the existing Lane B tests for the new constructor**

In `tests/feed/test_fast_lane.py`, change the fixture — replace:

```python
@pytest.fixture
def lane(solr_url):
    adapter = SolrAdapter(solr_url)
    try:
        adapter.build_projection(COLLECTION, "catalog")
    except Exception:
        pass  # already exists
    yield FastLane(adapter, COLLECTION), adapter
    adapter.delete_by_query(COLLECTION, "tenant_id:fastlane")
```

with:

```python
@pytest.fixture
def lane(solr_url, db):
    from csearch.feed.watermark import WatermarkStore

    adapter = SolrAdapter(solr_url)
    try:
        adapter.build_projection(COLLECTION, "catalog")
    except Exception:
        pass  # already exists
    yield FastLane(adapter, COLLECTION, WatermarkStore(db), "fastlane"), adapter
    adapter.delete_by_query(COLLECTION, "tenant_id:fastlane")
```

- [ ] **Step 5: Add the request schemas**

In `src/csearch/api/schemas.py`, after `FeedBatch`, add:

```python
class PriceRecord(BaseModel):
    """One fast-lane update. `fields` is validated by FastLane against the
    allow-list, not here: the API must not carry a second copy of a rule that
    would then drift from the one that matters."""

    model_config = {"extra": "forbid"}

    doc_id: str
    source_version: int
    fields: dict[str, float | int]


class PriceBatch(BaseModel):
    """`tenant_id` is absent on purpose, exactly as on FeedBatch: it comes from
    the authenticated caller. A price feed that can name its own tenant can
    reprice another tenant's catalogue."""

    model_config = {"extra": "forbid"}

    source_id: str
    batch_id: str
    records: list[PriceRecord]
```

- [ ] **Step 6: Build the lane in `Services`**

In `src/csearch/api/deps.py`, add a method beside `ingest()`:

```python
    def fast_lane(self, tenant_id: str):
        """Lane B, per tenant.

        Built per request rather than cached, because the watermark namespace is
        the tenant and a cached lane would carry another tenant's. The
        underlying store and adapter are shared, so this costs an object.
        """
        from csearch.feed.fast_lane import FastLane
        from csearch.feed.watermark import WatermarkStore

        return FastLane(self.adapter, self.settings.collection,
                        WatermarkStore(self.engine), tenant_id)
```

- [ ] **Step 7: Add the endpoint**

In `src/csearch/api/app.py`, after the `/feed/orphans` route, add:

```python
    @app.post("/price/{domain}")
    def price(
        domain: Domain, batch: PriceBatch,
        who: Annotated[Principal, Depends(administrator)],
    ) -> dict:
        """Lane B: stock and price, in place, no reprojection.

        The response ALWAYS carries dropped_stale, for the same reason the
        catalogue feed's does: a source replaying an old export would otherwise
        read "applied" and believe it had updated everything.
        """
        report = services().fast_lane(who.tenant_id).apply(
            [r.model_dump() for r in batch.records]
        )
        return {
            "batch_id": batch.batch_id,
            "applied": report.applied,
            "dropped_stale": report.dropped_stale,
            "rejected": report.rejected,
        }
```

Add `PriceBatch` to the schemas import at the top of the file.

- [ ] **Step 8: Run the tests**

Run: `uv run pytest tests/api/test_price_api.py tests/feed/test_fast_lane.py -v`

Expected: all pass.

- [ ] **Step 9: Commit**

```bash
git add src/csearch/feed/fast_lane.py src/csearch/api/deps.py src/csearch/api/app.py src/csearch/api/schemas.py tests/api/test_price_api.py tests/feed/test_fast_lane.py
git commit -m "feat(api): Lane B reachable at POST /price/{domain}

The tenant comes from the key, as it does everywhere else: a price feed that can
name its own tenant can reprice another tenant's catalogue.

The watermark is claimed BEFORE the Solr write, so a failed patch leaves that
version un-retryable. Correct for stock and price -- the next tick supersedes it
in seconds -- and written down rather than left to be discovered."
```

---

# PHASE 3 — Lane C becomes a service

### Task 7: Bundle dependencies from Postgres, and an endpoint

**Files:**
- Create: `src/csearch/feed/bundles.py`
- Modify: `src/csearch/feed/relations.py`, `src/csearch/api/deps.py`, `src/csearch/api/app.py`, `src/csearch/api/schemas.py`
- Test: `tests/feed/test_bundles.py`

- [ ] **Step 1: Write the failing test**

Create `tests/feed/test_bundles.py`:

```python
"""Which bundles a component belongs to. Postgres, because Lane C is
dependency-driven and the dependencies outlive any process."""

import pytest

from csearch.feed.bundles import BundleDependencyStore


@pytest.fixture
def bundles(db):
    return BundleDependencyStore(db)


def test_a_component_with_no_bundles_returns_empty(bundles):
    assert bundles.bundles_for("acme", "comp-1") == []


def test_a_dependency_round_trips(bundles):
    bundles.link("acme", "comp-1", "bundle-1")
    assert bundles.bundles_for("acme", "comp-1") == ["bundle-1"]


def test_a_component_can_belong_to_several_bundles(bundles):
    bundles.link("acme", "comp-1", "bundle-2")
    bundles.link("acme", "comp-1", "bundle-1")
    assert bundles.bundles_for("acme", "comp-1") == ["bundle-1", "bundle-2"]


def test_linking_twice_does_not_duplicate(bundles):
    bundles.link("acme", "comp-1", "bundle-1")
    bundles.link("acme", "comp-1", "bundle-1")
    assert bundles.bundles_for("acme", "comp-1") == ["bundle-1"]


def test_dependencies_are_scoped_per_tenant(bundles):
    bundles.link("acme", "comp-1", "bundle-1")
    assert bundles.bundles_for("globex", "comp-1") == []
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/feed/test_bundles.py -v`

Expected: collection error — `ModuleNotFoundError: No module named 'csearch.feed.bundles'`

- [ ] **Step 3: Write the store**

Create `src/csearch/feed/bundles.py`:

```python
"""component -> bundles, for Lane C.

Ordered by bundle_id so a report of what was patched is stable between runs;
an unordered result makes two identical rebuilds look different.
"""

from __future__ import annotations

from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.feed.schema import bundle_dependencies


class BundleDependencyStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def link(self, tenant_id: str, component_id: str, bundle_id: str) -> None:
        stmt = (
            insert(bundle_dependencies)
            .values(tenant_id=tenant_id, component_id=component_id,
                    bundle_id=bundle_id)
            .on_conflict_do_nothing()
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def bundles_for(self, tenant_id: str, component_id: str) -> list[str]:
        stmt = (
            select(bundle_dependencies.c.bundle_id)
            .where(bundle_dependencies.c.tenant_id == tenant_id,
                   bundle_dependencies.c.component_id == component_id)
            .order_by(bundle_dependencies.c.bundle_id)
        )
        with self._engine.connect() as conn:
            return list(conn.execute(stmt).scalars())
```

- [ ] **Step 4: Point `RelationLane` at the store**

In `src/csearch/feed/relations.py`, replace the constructor:

```python
    def __init__(self, adapter: SolrAdapter, collection: str,
                 dependencies: dict[str, list[str]] | None = None) -> None:
        self._adapter = adapter
        self._collection = collection
        # component doc_id -> bundle doc_ids. Postgres in production; injected
        # here so the lane's logic is testable without a bundle catalogue.
        self._dependencies = dependencies or {}
```

with:

```python
    def __init__(self, adapter: SolrAdapter, collection: str,
                 dependencies, tenant_id: str) -> None:
        self._adapter = adapter
        self._collection = collection
        # A BundleDependencyStore. Postgres, because the dependencies outlive
        # any process and a restart must not forget which bundles a component
        # belongs to.
        self._dependencies = dependencies
        self._tenant_id = tenant_id
```

And replace the lookup:

```python
        for bundle_id in self._dependencies.get(component_id, []):
```

with:

```python
        for bundle_id in self._dependencies.bundles_for(self._tenant_id, component_id):
```

⚠️ `seed()` and `_in_stock` stay in-process deliberately. The boundary rule needs
the PREVIOUS side of the boundary, and after a restart there is no previous
side — which is exactly why an unseeded component does not patch. Persisting it
would make a cold start patch the whole bundle catalogue.

- [ ] **Step 5: Update the existing Lane C tests**

In `tests/feed/test_relations.py`, change the fixture — replace:

```python
    rl = RelationLane(adapter, COLLECTION,
                      dependencies={"comp-1": [bundle.doc_id]})
    yield rl, adapter, bundle
```

with:

```python
    from csearch.feed.bundles import BundleDependencyStore

    deps = BundleDependencyStore(db)
    deps.link("relations", "comp-1", bundle.doc_id)
    rl = RelationLane(adapter, COLLECTION, deps, "relations")
    yield rl, adapter, bundle
```

and add `db` to the fixture signature: `def lane(solr_url, db):`.

In the same file, replace the body of
`test_a_failed_bundle_patch_is_reported_not_swallowed` — the line
`rl._dependencies["comp-1"] = ["does-not-exist!!!"]` no longer applies. Use:

```python
def test_a_failed_bundle_patch_is_reported_not_swallowed(lane):
    """A relation lane that silently drops a write leaves a bundle buyable when
    its component is gone -- an oversell nobody can trace."""
    rl, adapter, _ = lane
    rl.seed("comp-1", in_stock=True)

    def boom(*args, **kwargs):
        raise RuntimeError("solr said no")

    adapter.atomic_update = boom
    report = rl.on_stock_change("comp-1", 0)

    assert report.bundles_patched == 0
    assert report.rejected and "solr said no" in report.rejected[0]["reason"]
```

- [ ] **Step 6: Add the schema, the factory and the endpoint**

In `src/csearch/api/schemas.py`, after `PriceBatch`, add:

```python
class RelationEvent(BaseModel):
    """A component's stock changed. Lane C decides whether that CROSSED the zero
    boundary; the caller does not, because the caller cannot know the previous
    side."""

    model_config = {"extra": "forbid"}

    component_id: str
    quantity: int
```

🔴 **`RelationLane` holds the boundary state in memory, so it must NOT be rebuilt
per request** — a fresh lane sees every component as unseeded and patches
nothing. Add this to `src/csearch/api/deps.py`, beside `fast_lane()`:

```python
    def relation_lane(self, tenant_id: str):
        """Cached per tenant: the boundary rule needs the PREVIOUS side of the
        boundary, and a lane rebuilt per request is permanently unseeded, so it
        would never patch anything."""
        from csearch.feed.bundles import BundleDependencyStore
        from csearch.feed.relations import RelationLane

        if not hasattr(self, "_relation_lanes"):
            self._relation_lanes: dict = {}
        if tenant_id not in self._relation_lanes:
            self._relation_lanes[tenant_id] = RelationLane(
                self.adapter, self.settings.collection,
                BundleDependencyStore(self.engine), tenant_id)
        return self._relation_lanes[tenant_id]
```

In `src/csearch/api/app.py`, after the `/price/{domain}` route:

```python
    @app.post("/relations")
    def relations(
        event: RelationEvent,
        who: Annotated[Principal, Depends(administrator)],
    ) -> dict:
        """Lane C: dependency-driven, and deliberately NOT scheduled.

        `ticks_ignored` is in the response on purpose. A caller sending every
        stock tick should be able to see that almost none of them crossed the
        boundary, rather than assuming the lane is broken because nothing
        changed.
        """
        report = services().relation_lane(who.tenant_id).on_stock_change(
            event.component_id, event.quantity
        )
        return {
            "boundary_crossings": report.boundary_crossings,
            "bundles_patched": report.bundles_patched,
            "ticks_ignored": report.ticks_ignored,
            "rejected": report.rejected,
        }
```

Add `RelationEvent` to the schemas import.

- [ ] **Step 7: Run the tests**

Run: `uv run pytest tests/feed/test_bundles.py tests/feed/test_relations.py -v`

Expected: all pass.

- [ ] **Step 8: Commit**

```bash
git add src/csearch/feed/bundles.py src/csearch/feed/relations.py src/csearch/api/ tests/feed/test_bundles.py tests/feed/test_relations.py
git commit -m "feat(api): Lane C reachable at POST /relations

Dependencies move to Postgres because they outlive any process. The BOUNDARY
state stays in memory on purpose: after a restart there is no previous side of
the boundary, which is exactly why an unseeded component does not patch.
Persisting it would make a cold start patch the whole bundle catalogue.

The lane is cached per tenant rather than built per request -- a fresh lane is
permanently unseeded and would never patch anything."
```

---

# PHASE 4 — Make the defect impossible to repeat

### Task 8: Fail the build when a module has no caller

**Files:**
- Create: `tests/test_module_reachability.py`
- Modify: `tests/test_layering.py`

- [ ] **Step 1: Write the test**

Create `tests/test_module_reachability.py`:

```python
"""A module with no caller outside its own tests is not a feature.

On 2026-08-16 six modules were written, tested and committed, and every one had
ZERO callers in production code: normalise, derive, classify, fast_lane,
relations and SolrAdapter.atomic_update. Lane A ran eight steps while the
pipeline document said twelve.

That is the capability manifest's defect one level up. The manifest proves a
FIELD reaches the index; this proves a MODULE reaches production.
"""

import ast
import pathlib

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "csearch"

# Reached by import machinery, framework dispatch or a shell script rather than
# by a Python caller. Each needs a reason, exactly like KNOWN_UNINDEXED.
NO_CALLER_EXPECTED = {
    "__init__",       # package markers
    "schema",         # table definitions, imported for their side effect
    "app",            # the ASGI entry point; uvicorn imports it
    "settings",       # read through Services
    "enums",          # pure data
}


def _module_name(path: pathlib.Path) -> str:
    return path.stem


def _imported_names(tree: ast.AST) -> set[str]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[-1])
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.Import):
            for a in node.names:
                found.add(a.name.split(".")[-1])
    return found


def test_every_module_is_reachable_from_production_code():
    modules = {_module_name(p): p for p in SRC.rglob("*.py")}
    referenced: set[str] = set()
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text())
        for name in _imported_names(tree):
            if name != _module_name(path):
                referenced.add(name)

    orphans = sorted(
        name for name in modules
        if name not in referenced and name not in NO_CALLER_EXPECTED
    )
    assert not orphans, (
        f"these modules have no importer in src/: {orphans}. A module that only "
        "its own tests reach is not a feature -- the code exists, the tests "
        "pass, and production never runs it. Either wire it up, or add it to "
        "NO_CALLER_EXPECTED with the reason it is reached another way."
    )


def test_the_check_can_actually_fail():
    """A guard on the guard. If the walk found no modules, the assertion above
    would pass vacuously."""
    modules = list(SRC.rglob("*.py"))
    assert len(modules) > 20, f"only {len(modules)} modules scanned"
```

- [ ] **Step 2: Run it**

Run: `uv run pytest tests/test_module_reachability.py -v`

Expected: 2 passed — Tasks 1–7 wired every orphan. **If it fails, the named
module is genuinely unreachable; wire it rather than adding it to the list.**

- [ ] **Step 3: Add `registry` to the layering rules**

`tests/test_layering.py`'s own comment says "Adding a module means adding it to
FORBIDDEN", and `registry/` was added without one. In `FORBIDDEN`, after the
`rules` entry, add:

```python
    # The attribute registry must be ENGINE-AGNOSTIC for the same reason rules/
    # is: attribute policy that imported Solr would die on an engine swap. Only
    # its store and table may speak SQL.
    "registry": ("csearch.index", "csearch.query", "httpx", "sqlalchemy"),
```

And in `EXEMPT`, add:

```python
    ("registry/store.py", "sqlalchemy"),
    ("registry/schema.py", "sqlalchemy"),
    ("registry/schema.py", "csearch.fragments"),
```

- [ ] **Step 4: Run the layering test**

Run: `uv run pytest tests/test_layering.py -v`

Expected: all pass. If `registry/model.py` is reported, something in it imports
a forbidden module and the design has drifted — fix the import, not the rule.

- [ ] **Step 5: Commit**

```bash
git add tests/test_module_reachability.py tests/test_layering.py
git commit -m "test: fail the build when a module has no caller in src/

Six modules were written, tested and committed on 2026-08-16 with ZERO callers
in production code. The capability manifest catches this for fields; nothing
caught it for modules.

Also adds registry/ to the layering rules -- the file's own comment says adding
a module means adding it to FORBIDDEN, and the registry was added without one,
so nothing checked that attribute policy stays engine-agnostic."
```

---

### Task 9: Verify end to end and update the documents

**Files:**
- Modify: `docs/superpowers/specs/2026-08-15-indexing-steps.md`
- Modify: `docs/CAPABILITIES.md` (regenerated)

- [ ] **Step 1: Full suite, lint, manifest**

```bash
uv run pytest > /tmp/final.log 2>&1; echo "EXIT=$?"; tail -2 /tmp/final.log
uv run ruff check .
uv run python tools/gen_capability_manifest.py
```

Expected: all pass, `All checks passed!`, and the manifest's counts unchanged —
this plan wires existing fields up, it does not add any.

- [ ] **Step 2: Restore the dev environment**

```bash
./ops/bin/init-db.sh
./ops/bin/init-workbench.sh
uv run python tools/load_esci.py --products 5000 2>&1 | grep -E "^ingested"
```

Expected: `ingested 4,998 products, 0 dropped as stale, 0 rejected`.

🔴 The suite drops every table at teardown, so Postgres — the source of truth for
the Solr projection — is empty until this reload. A rebuild run before it
projects zero documents and reports success.

- [ ] **Step 3: Correct the status line**

In `docs/superpowers/specs/2026-08-15-indexing-steps.md`, replace:

```markdown
**Status 2026-08-16:** still one lane and eight steps. What has changed: the
measurements are true, the write path refuses to destroy data silently, every
field carries a decision, and the schema those decisions require has shipped.
No lane has been built.
```

with:

```markdown
**Status 2026-08-16:** three lanes, wired and reachable. Lane A runs twelve
steps through `DocumentPreparer`; Lane B is `POST /price/{domain}` with a
Postgres-backed watermark; Lane C is `POST /relations`, dependency-driven and
still deliberately unscheduled.

`tests/test_module_reachability.py` now fails the build when a module has no
caller in `src/`, because for one day every module above had none.

Still open: the registry has no HTTP surface and no workbench screen, so only
Python can configure one; the facet recommender is unbuilt; Lane C does variant
groups not at all; and the model gaps in the field audit's section E remain
unowned.
```

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/specs/2026-08-15-indexing-steps.md docs/CAPABILITIES.md
git commit -m "docs: the lanes are wired -- three lanes, twelve steps, two endpoints

And what is still not: no registry HTTP surface, no workbench screen, no facet
recommender, no variant-group membership in Lane C."
```

---

## Not in this plan

Each is a separate subsystem and needs its own plan. Stated so the boundary is
deliberate rather than an omission:

- **Registry HTTP surface and workbench screen S9.** Today only Python can
  configure a registry. `PUT/GET/DELETE /attributes/{key}` plus the ninth
  screen, with the recommendation, its reasoning, and the merchandiser's
  overrides in one place.
- **The facet recommender.** The four-term statistical scorer — coverage,
  cardinality, balance, selectivity — and the explanation that is the actual
  differentiator. Auto-faceting exists elsewhere as a black box.
- **Lane C variant-group membership.** Bundle availability is done; recomputing
  a group's swatch set when a variant arrives is not.
- **Field-audit section E, the model gaps.** UoM's seven fields, review text,
  contract pricing, cost, margin, tax, compliance, marketplace, dimensions.
  Sequenced by which vertical sells first, which is a commercial call.
- **`load_esci.py` still rebuilds through `ingest()`**, so the monotonic guard
  under-fills the index whenever a schema change forces a rebuild. The audit
  says use `reindex()`.
- **Two measurements nobody has taken:** the cost of `{!frange}` over docValues
  at 1M documents, which is half the argument for keeping the availability
  split; and the dedup-URP question, still 1–1 with `[UNSURE]` on the pro side.
