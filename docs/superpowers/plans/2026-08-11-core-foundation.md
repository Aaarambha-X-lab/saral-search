# Core Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a working vertical slice of the commerce search core — fragments go in via a multi-source store, get assembled into canonical documents, get indexed into Solr, and come back out through a configurable query pipeline.

**Architecture:** Five core modules behind three contracts. The Fragment Store (Postgres) is the source of truth; Solr is a disposable projection rebuilt via blue/green alias swap. Every query-pipeline stage has the signature `(QueryContext) -> QueryContext`, so the pipeline is configuration rather than code. The `IndexAdapter` protocol is the engine boundary — it accepts a `RetrievalPlan` containing no engine syntax, which is what allows Solr to be swapped or supplemented later without touching planning, fusion, or presentation.

**Tech Stack:** Python 3.12 (uv-managed), pydantic v2, SQLAlchemy 2.0 + psycopg3, Alembic, httpx, pytest, ruff. Apache Solr 10.0.0 (SolrCloud single-node) on Java 21 — originally built against 9.10.1, migrated to 10.0.0 in Task 20 (spec §11.3). PostgreSQL 17.

**Scope:** This plan covers build-sequence steps 1, 2 and 4 from the design doc, plus the two architecture-determining spikes. **Out of scope, deferred to later plans:** Enrichment Orchestrator, Tenant/Attribute Registries, real source connectors, Querqy rules, the full 13-stage pipeline, storefront SDK, multimodal, Endeca Analyzer.

**Reference spec:** `docs/superpowers/specs/2026-08-11-commerce-search-core-design.md`

---

## Environment notes (verified 2026-08-11 on this machine)

| Finding | Consequence |
|---|---|
| System Python is **3.14.4** | Too new for several ML wheels. **Pin 3.12 via uv.** |
| System Java is **25** | Solr 9 is tested on Java 11/17/21. **Install `openjdk@21` and point Solr at it.** |
| **No container runtime** (no docker/podman/colima) | testcontainers is unavailable. Tests run against **native local Postgres + Solr**. This is not a compromise — it satisfies the "test the path prod runs, not an injected fake" rule. |
| PostgreSQL 17 present via brew | Use it directly. |
| Solr not installed | Install by tarball to pin the exact version. |

---

## File Structure

```
saral-search/
├── pyproject.toml                     # uv project, deps, ruff + pytest config
├── .python-version                    # 3.12
├── ops/
│   ├── bin/
│   │   ├── setup-solr.sh              # download + install Solr 10.0.0
│   │   ├── start-dev.sh               # start Postgres + Solr for dev/test
│   │   └── stop-dev.sh
│   ├── solr/configsets/catalog/conf/
│   │   ├── solrconfig.xml
│   │   └── managed-schema.xml         # the field layout from spec §6.4
│   └── sql/                           # alembic migrations land here
├── src/csearch/
│   ├── __init__.py
│   ├── model/
│   │   ├── __init__.py
│   │   ├── enums.py                   # RecordType, Domain, Availability
│   │   ├── document.py                # CPD + the 13 blocks
│   │   ├── hashing.py                 # content_hash / media_hash
│   │   ├── plan.py                    # RetrievalPlan  (contract 2)
│   │   └── context.py                 # QueryContext   (contract 3)
│   ├── fragments/
│   │   ├── __init__.py
│   │   ├── schema.py                  # SQLAlchemy table definition
│   │   ├── store.py                   # FragmentStore — monotonic guard
│   │   ├── precedence.py              # per-domain source precedence
│   │   └── assembler.py               # fragments -> CPD
│   ├── index/
│   │   ├── __init__.py
│   │   ├── adapter.py                 # IndexAdapter protocol
│   │   ├── mapping.py                 # CPD -> Solr doc
│   │   └── solr.py                    # SolrAdapter
│   └── query/
│       ├── __init__.py
│       ├── runner.py                  # PipelineRunner
│       └── stages/
│           ├── __init__.py
│           ├── parse.py
│           ├── retrieve.py
│           └── present.py
└── tests/
    ├── conftest.py                    # live Postgres + Solr fixtures
    ├── model/test_document.py
    ├── model/test_hashing.py
    ├── fragments/test_store.py
    ├── fragments/test_assembler.py
    ├── index/test_mapping.py
    ├── index/test_solr_adapter.py
    ├── query/test_runner.py
    ├── query/test_stages.py
    ├── test_end_to_end.py
    └── spikes/
        ├── test_spike_s1_querqy.py
        └── test_spike_s3_docvalues_price.py
```

**Responsibility boundaries:** `model/` is pure data with no I/O. `fragments/` owns Postgres only. `index/` owns Solr only and is the sole place Solr syntax appears. `query/` orchestrates and knows about neither Postgres nor Solr directly — it talks to protocols.

---

## Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`
- Create: `.python-version`
- Create: `src/csearch/__init__.py`
- Test: `tests/test_scaffold.py`

- [ ] **Step 1: Pin Python 3.12 and initialise the project**

```bash
cd ~/Documents/projects/saral-search
uv python install 3.12
echo "3.12" > .python-version
```

- [ ] **Step 2: Create `pyproject.toml`**

```toml
[project]
name = "csearch"
version = "0.1.0"
description = "Commerce search platform core"
requires-python = ">=3.12,<3.13"
dependencies = [
    "pydantic>=2.9",
    "sqlalchemy>=2.0.36",
    "psycopg[binary]>=3.2",
    "alembic>=1.14",
    "httpx>=0.28",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "pytest-asyncio>=0.24",
    "ruff>=0.8",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/csearch"]

[tool.pytest.ini_options]
testpaths = ["tests"]
# --strict-markers: a typo'd marker in any later task must fail collection,
# not silently stop being filtered.
addopts = "--strict-markers"
markers = [
    "live: requires local Postgres and/or Solr running",
    "spike: architecture spike, not part of the regression suite",
]

[tool.ruff]
line-length = 100
src = ["src", "tests"]
# docs/CONSULTS/scripts/ holds archived LLM-consult artifacts kept for provenance,
# not maintained project code. Scoped narrowly so future Python under docs/ IS linted.
extend-exclude = ["docs/CONSULTS/scripts"]
# extend-exclude only applies during directory discovery. force-exclude makes it
# apply to explicit file paths too, so IDEs and pre-commit hooks agree with CI.
force-exclude = true

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]
```

- [ ] **Step 3: Create the package marker**

```bash
mkdir -p src/csearch tests
touch src/csearch/__init__.py
```

Put this in `src/csearch/__init__.py`:

```python
__version__ = "0.1.0"
```

- [ ] **Step 4: Write the failing test**

Create `tests/test_scaffold.py`:

```python
import csearch


def test_package_imports_and_has_version():
    assert csearch.__version__ == "0.1.0"
```

- [ ] **Step 5: Install and run**

```bash
uv sync
uv run pytest tests/test_scaffold.py -v
```
Expected: `1 passed`

- [ ] **Step 6: Verify lint is clean**

```bash
uv run ruff check .
```
Expected: `All checks passed!`

- [ ] **Step 7: Commit**

`uv sync` generates `uv.lock`. Commit it — it is what makes the 3.12 pin reproducible.

```bash
git add pyproject.toml .python-version uv.lock .gitignore src tests
git commit -m "chore: project scaffold with uv, pytest, ruff"
```

---

## Task 2: Local Solr 10.0.0 on Java 21

> **2026-08-11 migration note:** this task originally installed Solr 9.10.1. Task 20
> migrated the project to Solr 10.0.0 (spec §11.3) once Spike S1 established that Querqy
> — the reason 9.10.1 was pinned over 10 — was already incompatible with 9.10.1 anyway.
> The code blocks below are updated to reflect the current (10.0.0) state; the 9.10.1
> install is kept on disk as the rollback path, not deleted.

**Files:**
- Create: `ops/bin/setup-solr.sh`
- Create: `ops/bin/start-dev.sh`
- Create: `ops/bin/stop-dev.sh`

- [ ] **Step 1: Install Java 21 (system Java 25 is untested with Solr 9)**

```bash
brew install openjdk@21
/opt/homebrew/opt/openjdk@21/bin/java -version
```
Expected: `openjdk version "21.x.x"`

- [ ] **Step 2: Create `ops/bin/setup-solr.sh`**

```bash
#!/usr/bin/env bash
set -euo pipefail

SOLR_VERSION="10.0.0"
INSTALL_DIR="${HOME}/opt"
SOLR_HOME="${INSTALL_DIR}/solr-${SOLR_VERSION}"

if [ -d "${SOLR_HOME}" ]; then
  echo "Solr ${SOLR_VERSION} already installed at ${SOLR_HOME}"
  exit 0
fi

mkdir -p "${INSTALL_DIR}"
cd "${INSTALL_DIR}"

URL="https://archive.apache.org/dist/solr/solr/${SOLR_VERSION}/solr-${SOLR_VERSION}.tgz"
echo "Downloading ${URL}"
curl -fSL -o "solr-${SOLR_VERSION}.tgz" "${URL}"
tar xzf "solr-${SOLR_VERSION}.tgz"
rm "solr-${SOLR_VERSION}.tgz"

echo "Installed Solr ${SOLR_VERSION} at ${SOLR_HOME}"
"${SOLR_HOME}/bin/solr" version
```

- [ ] **Step 3: Create `ops/bin/start-dev.sh`**

SolrCloud mode is required — collection **aliases**, which the blue/green rebuild depends
on, do not exist in standalone mode. On Solr 9 this meant passing `-c`; **on Solr 10,
SolrCloud (with embedded ZooKeeper in dev) is the default mode and `-c` is no longer a
recognized flag** — passing it now fails with `ERROR: -c is not supported by this
script`. The opt-out flag for the old standalone mode is `--user-managed`, so simply
omitting any cloud flag gets SolrCloud.

```bash
#!/usr/bin/env bash
set -euo pipefail

SOLR_VERSION="10.0.0"
SOLR_HOME="${HOME}/opt/solr-${SOLR_VERSION}"
export JAVA_HOME="/opt/homebrew/opt/openjdk@21"

brew services start postgresql@17 || true

until pg_isready -q; do echo "waiting for postgres..."; sleep 1; done
echo "postgres ready"

psql -d postgres -tc "SELECT 1 FROM pg_database WHERE datname='csearch_test'" \
  | grep -q 1 || psql -d postgres -c "CREATE DATABASE csearch_test"
echo "database csearch_test ready"

# Solr 10 runs SolrCloud by default (embedded ZooKeeper; dev only, prod uses external ZK).
"${SOLR_HOME}/bin/solr" start -p 8983 || echo "solr already running"

until curl -sf "http://localhost:8983/solr/admin/info/system" >/dev/null; do
  echo "waiting for solr..."; sleep 1
done
echo "solr ready at http://localhost:8983/solr"
```

- [ ] **Step 4: Create `ops/bin/stop-dev.sh`**

```bash
#!/usr/bin/env bash
set -euo pipefail
SOLR_HOME="${HOME}/opt/solr-10.0.0"
export JAVA_HOME="/opt/homebrew/opt/openjdk@21"
"${SOLR_HOME}/bin/solr" stop -p 8983 || true
echo "solr stopped (postgres left running)"
```

- [ ] **Step 5: Make executable and run**

```bash
chmod +x ops/bin/*.sh
./ops/bin/setup-solr.sh
./ops/bin/start-dev.sh
```
Expected: ends with `solr ready at http://localhost:8983/solr`

- [ ] **Step 6: Verify Solr is in cloud mode**

```bash
curl -s "http://localhost:8983/solr/admin/collections?action=CLUSTERSTATUS&wt=json" | head -c 200
```
Expected: JSON containing `"cluster"` — confirms SolrCloud, so aliases are available.

- [ ] **Step 7: Commit**

```bash
git add ops/bin
git commit -m "ops: local Solr 10.0.0 (SolrCloud) on Java 21 + Postgres dev scripts"
```

---

## Task 3: Document model — enums and identity

**Files:**
- Create: `src/csearch/model/__init__.py`
- Create: `src/csearch/model/enums.py`
- Test: `tests/model/test_document.py`

- [ ] **Step 1: Write the failing test**

Create `tests/model/test_document.py`:

```python
from csearch.model.enums import Availability, Domain, RecordType


def test_record_types_cover_enterprise_catalog_shapes():
    assert RecordType.SIMPLE.value == "simple"
    assert RecordType.BUNDLE.value == "bundle"
    assert RecordType.CONFIGURABLE.value == "configurable"


def test_domains_match_fragment_store_partitions():
    assert {d.value for d in Domain} == {
        "catalog", "price", "inventory", "reviews", "content", "media", "entitlement",
    }


def test_availability_is_not_a_boolean():
    assert Availability.BACKORDER.value == "backorder"
    assert Availability.DISCONTINUED.value == "discontinued"
```

- [ ] **Step 2: Run it to verify it fails**

```bash
mkdir -p tests/model && touch tests/model/__init__.py
uv run pytest tests/model/test_document.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.model'`

- [ ] **Step 3: Implement**

Create `src/csearch/model/__init__.py` (empty file) and `src/csearch/model/enums.py`:

```python
from enum import StrEnum


class RecordType(StrEnum):
    SIMPLE = "simple"
    VARIANT = "variant"
    PARENT = "parent"
    BUNDLE = "bundle"
    KIT = "kit"
    CONFIGURABLE = "configurable"
    SUBSCRIPTION = "subscription"
    DIGITAL = "digital"
    SERVICE = "service"
    GIFT_CARD = "gift_card"


class Domain(StrEnum):
    """Fragment store partitions. One source owns one domain for one record."""

    CATALOG = "catalog"
    PRICE = "price"
    INVENTORY = "inventory"
    REVIEWS = "reviews"
    CONTENT = "content"
    MEDIA = "media"
    ENTITLEMENT = "entitlement"


class Availability(StrEnum):
    IN_STOCK = "in_stock"
    OUT_OF_STOCK = "out_of_stock"
    BACKORDER = "backorder"
    PREORDER = "preorder"
    DISCONTINUED = "discontinued"
    EOL = "eol"
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/model/test_document.py -v
```
Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add src/csearch/model tests/model
git commit -m "feat(model): record type, domain and availability enums"
```

---

## Task 4: Document model — the CPD

**Files:**
- Create: `src/csearch/model/document.py`
- Modify: `tests/model/test_document.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/model/test_document.py`:

```python
from csearch.model.document import CPD, Content, Identity, Price, Scope


def test_cpd_requires_identity_and_scope():
    doc = CPD(
        identity=Identity(record_type=RecordType.VARIANT, product_id="p1", variant_id="v1", sku="SKU1"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": "Running Shoe"}, brand="Nike"),
    )
    assert doc.identity.sku == "SKU1"
    assert doc.content.title["en-US"] == "Running Shoe"
    assert doc.availability.status == Availability.IN_STOCK


def test_price_is_scoped_not_scalar():
    p = Price(price_group="grp_default", currency="USD", list_price=99.0, sale_price=79.0)
    # 1 - 79/99 = 0.20202... -> 20.2 . Odd numbers deliberately exercise round(,2)
    assert p.discount_pct == 20.2


def test_discount_is_zero_when_no_sale_price():
    p = Price(price_group="grp_default", currency="USD", list_price=99.0)
    assert p.discount_pct == 0.0


def test_entitlement_defaults_to_public():
    doc = CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id="p2", sku="SKU2"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": "Widget"}),
    )
    assert doc.eligibility.entitlement_tokens == ["public"]
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/model/test_document.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.model.document'`

- [ ] **Step 3: Implement**

Create `src/csearch/model/document.py`:

```python
from datetime import datetime

from pydantic import BaseModel, Field

from csearch.model.enums import Availability, RecordType


class Identity(BaseModel):
    record_type: RecordType
    product_id: str
    variant_id: str | None = None
    sku: str
    rollup_key: str | None = None
    gtin: str | None = None
    upc: str | None = None
    mpn: str | None = None
    legacy_id: str | None = None


class Scope(BaseModel):
    tenant_id: str
    site_id: str
    catalog_id: str
    locale: str
    channel: str = "web"
    market: str = "US"
    effective_from: datetime | None = None
    effective_to: datetime | None = None


class Content(BaseModel):
    """Locale-keyed. Keys are locale codes such as 'en-US', 'es-US'."""

    title: dict[str, str]
    short_desc: dict[str, str] = Field(default_factory=dict)
    long_desc: dict[str, str] = Field(default_factory=dict)
    brand: str | None = None
    manufacturer: str | None = None
    features: list[str] = Field(default_factory=list)


class Attribute(BaseModel):
    key: str
    value: str | int | float | bool
    is_variant_axis: bool = False
    facetable: bool = True
    searchable: bool = False


class Taxonomy(BaseModel):
    primary_category: str | None = None
    category_paths: list[str] = Field(default_factory=list)
    position_in_category: dict[str, int] = Field(default_factory=dict)


class Price(BaseModel):
    price_group: str
    currency: str
    list_price: float
    sale_price: float | None = None

    @property
    def discount_pct(self) -> float:
        if self.sale_price is None or self.list_price <= 0:
            return 0.0
        return round((1 - self.sale_price / self.list_price) * 100, 2)


class AvailabilityBlock(BaseModel):
    status: Availability = Availability.IN_STOCK
    inventory_total: int = 0
    inventory_by_location: dict[str, int] = Field(default_factory=dict)
    lead_time_days: int | None = None


class Eligibility(BaseModel):
    entitlement_tokens: list[str] = Field(default_factory=lambda: ["public"])
    channel_visibility: list[str] = Field(default_factory=list)
    embargo_until: datetime | None = None
    state_restrictions: list[str] = Field(default_factory=list)
    country_of_origin: str | None = None


class Image(BaseModel):
    url: str
    role: str = "hero"
    variant_axis_value: str | None = None
    alt_text: str | None = None


class Merchandising(BaseModel):
    badges: list[str] = Field(default_factory=list)
    manual_boost: float = 1.0
    pinned_for_queries: list[str] = Field(default_factory=list)
    buried_for_queries: list[str] = Field(default_factory=list)
    exclude_from_search: bool = False


class Signals(BaseModel):
    views_30d: int = 0
    purchases_30d: int = 0
    rating_avg: float | None = None
    rating_bayesian: float | None = None
    rating_count: int = 0


class Relationships(BaseModel):
    parent_id: str | None = None
    children: list[str] = Field(default_factory=list)
    bundle_components: list[str] = Field(default_factory=list)
    accessories: list[str] = Field(default_factory=list)
    substitutes: list[str] = Field(default_factory=list)
    replaced_by: str | None = None


class Derived(BaseModel):
    text_vector: list[float] | None = None
    image_vector: list[float] | None = None
    auto_tags: list[str] = Field(default_factory=list)
    completeness_score: float = 0.0


class Meta(BaseModel):
    content_hash: str | None = None
    media_hash: str | None = None
    enrichment: dict[str, str] = Field(default_factory=dict)
    provenance: dict[str, str] = Field(default_factory=dict)


class CPD(BaseModel):
    """Canonical Product Document — the contract every module speaks."""

    identity: Identity
    scope: Scope
    content: Content
    attributes: list[Attribute] = Field(default_factory=list)
    taxonomy: Taxonomy = Field(default_factory=Taxonomy)
    prices: list[Price] = Field(default_factory=list)
    availability: AvailabilityBlock = Field(default_factory=AvailabilityBlock)
    eligibility: Eligibility = Field(default_factory=Eligibility)
    images: list[Image] = Field(default_factory=list)
    merchandising: Merchandising = Field(default_factory=Merchandising)
    signals: Signals = Field(default_factory=Signals)
    relationships: Relationships = Field(default_factory=Relationships)
    derived: Derived = Field(default_factory=Derived)
    meta: Meta = Field(default_factory=Meta)

    @property
    def doc_id(self) -> str:
        """Composite route key: {tenant}!{site}!{record}. The '!' enables Solr composite routing."""
        record = self.identity.variant_id or self.identity.product_id
        return f"{self.scope.tenant_id}!{self.scope.site_id}!{record}"
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/model/test_document.py -v
```
Expected: `7 passed`

- [ ] **Step 5: Commit**

```bash
git add src/csearch/model/document.py tests/model/test_document.py
git commit -m "feat(model): canonical product document with 13 blocks"
```

---

## Task 5: Content and media hashing

**Files:**
- Create: `src/csearch/model/hashing.py`
- Test: `tests/model/test_hashing.py`

This is the enrichment cost control — a price change must not alter either hash, so it triggers no re-embedding.

- [ ] **Step 1: Write the failing test**

Create `tests/model/test_hashing.py`:

```python
from csearch.model.document import CPD, AvailabilityBlock, Content, Identity, Price, Scope
from csearch.model.enums import RecordType
from csearch.model.hashing import compute_content_hash, compute_media_hash


def _doc() -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id="p1", sku="S1"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": "Running Shoe"}, brand="Nike"),
        prices=[Price(price_group="default", currency="USD", list_price=100.0)],
    )


def test_content_hash_is_stable():
    assert compute_content_hash(_doc()) == compute_content_hash(_doc())


def test_price_change_does_not_change_content_hash():
    """The whole point: a price webhook must not trigger re-embedding."""
    a = _doc()
    b = _doc()
    b.prices = [Price(price_group="default", currency="USD", list_price=59.0)]
    assert compute_content_hash(a) == compute_content_hash(b)


def test_inventory_change_does_not_change_content_hash():
    a = _doc()
    b = _doc()
    b.availability = AvailabilityBlock(inventory_total=0)
    assert compute_content_hash(a) == compute_content_hash(b)


def test_title_change_does_change_content_hash():
    a = _doc()
    b = _doc()
    b.content.title = {"en-US": "Trail Running Shoe"}
    assert compute_content_hash(a) != compute_content_hash(b)


def test_media_hash_tracks_image_urls_only():
    a = _doc()
    b = _doc()
    assert compute_media_hash(a) == compute_media_hash(b)
    b.content.title = {"en-US": "Different"}
    assert compute_media_hash(a) == compute_media_hash(b)
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/model/test_hashing.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.model.hashing'`

- [ ] **Step 3: Implement**

Create `src/csearch/model/hashing.py`:

```python
import hashlib
import json

from csearch.model.document import CPD


def _sha256(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def compute_content_hash(doc: CPD) -> str:
    """Covers only fields that enrichment reads.

    Deliberately excludes prices, availability and signals so high-velocity
    updates never invalidate embeddings.
    """
    return _sha256(
        {
            "title": doc.content.title,
            "short_desc": doc.content.short_desc,
            "long_desc": doc.content.long_desc,
            "brand": doc.content.brand,
            "features": doc.content.features,
            "attributes": sorted(
                ((a.key, str(a.value)) for a in doc.attributes), key=lambda x: x[0]
            ),
            "category_paths": sorted(doc.taxonomy.category_paths),
        }
    )


def compute_media_hash(doc: CPD) -> str:
    """Covers image identity only — drives the image_embedder."""
    return _sha256(sorted((i.url, i.role) for i in doc.images))
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/model/test_hashing.py -v
```
Expected: `5 passed`

- [ ] **Step 5: Commit**

```bash
git add src/csearch/model/hashing.py tests/model/test_hashing.py
git commit -m "feat(model): hash gating so price/inventory changes skip enrichment"
```

---

## Task 6: Fragment store schema

**Files:**
- Create: `src/csearch/fragments/__init__.py`
- Create: `src/csearch/fragments/schema.py`
- Create: `tests/conftest.py`
- Test: `tests/fragments/test_store.py`

- [ ] **Step 1: Write the live-Postgres fixture**

Create `tests/conftest.py`:

```python
import os

import pytest
from sqlalchemy import create_engine, text

TEST_DSN = os.environ.get(
    "CSEARCH_TEST_DSN", "postgresql+psycopg://localhost/csearch_test"
)
SOLR_URL = os.environ.get("CSEARCH_SOLR_URL", "http://localhost:8983/solr")


@pytest.fixture(scope="session")
def engine():
    """Live Postgres. Run ./ops/bin/start-dev.sh first."""
    eng = create_engine(TEST_DSN, future=True)
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"Postgres not available at {TEST_DSN}: {exc}")
    return eng


@pytest.fixture()
def db(engine):
    from csearch.fragments.schema import metadata

    metadata.drop_all(engine)
    metadata.create_all(engine)
    yield engine
    metadata.drop_all(engine)


@pytest.fixture(scope="session")
def solr_url():
    import httpx

    try:
        r = httpx.get(f"{SOLR_URL}/admin/info/system", timeout=5.0)
        r.raise_for_status()
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"Solr not available at {SOLR_URL}: {exc}")
    return SOLR_URL
```

- [ ] **Step 2: Write the failing test**

Create `tests/fragments/__init__.py` (empty) and `tests/fragments/test_store.py`:

```python
import pytest
from sqlalchemy import inspect

pytestmark = pytest.mark.live


def test_fragments_table_has_composite_primary_key(db):
    insp = inspect(db)
    pk = insp.get_pk_constraint("fragments")
    assert pk["constrained_columns"] == [
        "tenant_id", "resolution_key", "source_id", "domain",
    ]


def test_fragments_table_has_expected_columns(db):
    insp = inspect(db)
    cols = {c["name"] for c in insp.get_columns("fragments")}
    assert {
        "tenant_id", "resolution_key", "source_id", "domain",
        "payload", "source_version", "content_hash", "received_at",
    } <= cols
```

- [ ] **Step 3: Run to verify it fails**

```bash
mkdir -p tests/fragments && touch tests/fragments/__init__.py
uv run pytest tests/fragments/test_store.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.fragments'`

- [ ] **Step 4: Implement**

Create `src/csearch/fragments/__init__.py` (empty) and `src/csearch/fragments/schema.py`:

```python
from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()

fragments = Table(
    "fragments",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("resolution_key", String, primary_key=True),
    Column("source_id", String, primary_key=True),
    Column("domain", String, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("source_version", BigInteger, nullable=False),
    Column("content_hash", String, nullable=True),
    Column("received_at", DateTime(timezone=True), server_default=func.now()),
)

orphans = Table(
    "orphan_fragments",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("resolution_key", String, primary_key=True),
    Column("source_id", String, primary_key=True),
    Column("domain", String, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("source_version", BigInteger, nullable=False),
    Column("received_at", DateTime(timezone=True), server_default=func.now()),
)
```

- [ ] **Step 5: Run to verify it passes**

```bash
./ops/bin/start-dev.sh
uv run pytest tests/fragments/test_store.py -v
```
Expected: `2 passed`

- [ ] **Step 6: Commit**

```bash
git add src/csearch/fragments tests/conftest.py tests/fragments
git commit -m "feat(fragments): fragment and orphan table schema"
```

---

## Task 7: Fragment store with monotonic guard

**Files:**
- Create: `src/csearch/fragments/store.py`
- Modify: `tests/fragments/test_store.py`

This kills the silent out-of-order-event bug: a stale event must never overwrite fresher data.

- [ ] **Step 1: Write the failing test**

Append to `tests/fragments/test_store.py`:

```python
from csearch.fragments.store import Fragment, FragmentStore
from csearch.model.enums import Domain


def _frag(version: int, title: str) -> Fragment:
    return Fragment(
        tenant_id="acme",
        resolution_key="GTIN:001",
        source_id="atg",
        domain=Domain.CATALOG,
        payload={"title": title},
        source_version=version,
    )


def test_put_stores_a_fragment(db):
    store = FragmentStore(db)
    assert store.put(_frag(100, "Shoe")) is True
    got = store.get("acme", "GTIN:001", "atg", Domain.CATALOG)
    assert got.payload["title"] == "Shoe"


def test_newer_version_overwrites(db):
    store = FragmentStore(db)
    store.put(_frag(100, "Shoe"))
    assert store.put(_frag(200, "Trail Shoe")) is True
    assert store.get("acme", "GTIN:001", "atg", Domain.CATALOG).payload["title"] == "Trail Shoe"


def test_older_version_is_rejected(db):
    """Out-of-order delivery must not resurrect stale data."""
    store = FragmentStore(db)
    store.put(_frag(200, "Trail Shoe"))
    assert store.put(_frag(100, "Shoe")) is False
    assert store.get("acme", "GTIN:001", "atg", Domain.CATALOG).payload["title"] == "Trail Shoe"


def test_equal_version_is_rejected(db):
    store = FragmentStore(db)
    store.put(_frag(100, "Shoe"))
    assert store.put(_frag(100, "Shoe Again")) is False


def test_get_returns_none_when_absent(db):
    store = FragmentStore(db)
    assert store.get("acme", "NOPE", "atg", Domain.CATALOG) is None


def test_fragments_for_record_returns_all_domains(db):
    store = FragmentStore(db)
    store.put(_frag(1, "Shoe"))
    store.put(
        Fragment(
            tenant_id="acme", resolution_key="GTIN:001", source_id="erp",
            domain=Domain.PRICE, payload={"list_price": 99.0}, source_version=1,
        )
    )
    frags = store.fragments_for_record("acme", "GTIN:001")
    assert {f.domain for f in frags} == {Domain.CATALOG, Domain.PRICE}
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/fragments/test_store.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.fragments.store'`

- [ ] **Step 3: Implement**

Create `src/csearch/fragments/store.py`:

```python
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.fragments.schema import fragments
from csearch.model.enums import Domain


@dataclass
class Fragment:
    tenant_id: str
    resolution_key: str
    source_id: str
    domain: Domain
    payload: dict[str, Any]
    source_version: int
    content_hash: str | None = None


class FragmentStore:
    """Source of truth. Solr is a disposable projection of this."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def put(self, frag: Fragment) -> bool:
        """Insert or update. Returns False if rejected by the monotonic guard."""
        stmt = (
            insert(fragments)
            .values(
                tenant_id=frag.tenant_id,
                resolution_key=frag.resolution_key,
                source_id=frag.source_id,
                domain=frag.domain.value,
                payload=frag.payload,
                source_version=frag.source_version,
                content_hash=frag.content_hash,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "resolution_key", "source_id", "domain"],
                set_={
                    "payload": frag.payload,
                    "source_version": frag.source_version,
                    "content_hash": frag.content_hash,
                },
                # THE MONOTONIC GUARD — stale events are silently dropped
                where=fragments.c.source_version < frag.source_version,
            )
            # MUST use RETURNING to detect acceptance. Do NOT use result.rowcount:
            # measured on SQLAlchemy 2.0.52 + psycopg 3.3.4, rowcount is -1 for
            # insert, accepted update AND rejected update alike, so `rowcount > 0`
            # returns False on every successful write. Verified 2026-08-11.
            .returning(fragments.c.tenant_id)
        )
        with self._engine.begin() as conn:
            result = conn.execute(stmt)
            return result.first() is not None

    def get(
        self, tenant_id: str, resolution_key: str, source_id: str, domain: Domain
    ) -> Fragment | None:
        stmt = select(fragments).where(
            fragments.c.tenant_id == tenant_id,
            fragments.c.resolution_key == resolution_key,
            fragments.c.source_id == source_id,
            fragments.c.domain == domain.value,
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()
        return self._to_fragment(row) if row else None

    def fragments_for_record(self, tenant_id: str, resolution_key: str) -> list[Fragment]:
        """Returns all domain fragments for one record, deterministically ordered.

        The ORDER BY is load-bearing, not cosmetic: Assembler tie-breaks equally
        ranked sources by taking the first match, so an unordered read would let
        two rebuilds from identical fragments produce different documents —
        breaking the "Solr is a disposable projection" premise.
        """
        stmt = (
            select(fragments)
            .where(
                fragments.c.tenant_id == tenant_id,
                fragments.c.resolution_key == resolution_key,
            )
            .order_by(fragments.c.domain, fragments.c.source_id)
        )
        with self._engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        return [self._to_fragment(r) for r in rows]

    @staticmethod
    def _to_fragment(row: Any) -> Fragment:
        return Fragment(
            tenant_id=row["tenant_id"],
            resolution_key=row["resolution_key"],
            source_id=row["source_id"],
            domain=Domain(row["domain"]),
            payload=row["payload"],
            source_version=row["source_version"],
            content_hash=row["content_hash"],
        )
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/fragments/test_store.py -v
```
Expected: `8 passed`

- [ ] **Step 5: Commit**

```bash
git add src/csearch/fragments/store.py tests/fragments/test_store.py
git commit -m "feat(fragments): store with monotonic guard against out-of-order events"
```

---

## Task 8: Precedence and the Assembler

**Files:**
- Create: `src/csearch/fragments/precedence.py`
- Create: `src/csearch/fragments/assembler.py`
- Test: `tests/fragments/test_assembler.py`

- [ ] **Step 1: Write the failing test**

Create `tests/fragments/test_assembler.py`:

```python
import pytest

from csearch.fragments.assembler import Assembler
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import Fragment
from csearch.model.enums import Domain, RecordType

pytestmark = pytest.mark.live


PRECEDENCE = PrecedenceConfig(
    order={
        Domain.CATALOG: ["atg", "csv"],
        Domain.PRICE: ["erp", "atg"],      # ERP wins over ATG for price
        Domain.INVENTORY: ["erp"],
        Domain.REVIEWS: ["bazaarvoice"],
    }
)


def _catalog(source: str, title: str) -> Fragment:
    return Fragment(
        tenant_id="acme", resolution_key="GTIN:001", source_id=source,
        domain=Domain.CATALOG, source_version=1,
        payload={
            "record_type": "simple", "product_id": "p1", "sku": "S1",
            "site_id": "US", "catalog_id": "master", "locale": "en-US",
            "title": {"en-US": title}, "brand": "Nike",
        },
    )


def _price(source: str, amount: float) -> Fragment:
    return Fragment(
        tenant_id="acme", resolution_key="GTIN:001", source_id=source,
        domain=Domain.PRICE, source_version=1,
        payload={"prices": [
            {"price_group": "default", "currency": "USD", "list_price": amount}
        ]},
    )


def test_assembles_a_cpd_from_multiple_domains():
    doc = Assembler(PRECEDENCE).assemble(
        "acme", "GTIN:001", [_catalog("atg", "Shoe"), _price("erp", 99.0)]
    )
    assert doc.identity.sku == "S1"
    assert doc.identity.record_type == RecordType.SIMPLE
    assert doc.prices[0].list_price == 99.0


def test_precedence_decides_the_winner():
    """ERP outranks ATG for price."""
    doc = Assembler(PRECEDENCE).assemble(
        "acme", "GTIN:001",
        [_catalog("atg", "Shoe"), _price("atg", 120.0), _price("erp", 99.0)],
    )
    assert doc.prices[0].list_price == 99.0


def test_unknown_source_loses_to_configured_source():
    doc = Assembler(PRECEDENCE).assemble(
        "acme", "GTIN:001", [_catalog("atg", "Shoe"), _catalog("mystery", "Wrong")]
    )
    assert doc.content.title["en-US"] == "Shoe"


def test_returns_none_without_a_catalog_fragment():
    """Price without catalog is an orphan, not a document."""
    assert Assembler(PRECEDENCE).assemble("acme", "GTIN:001", [_price("erp", 99.0)]) is None


def test_assembler_sets_hashes():
    doc = Assembler(PRECEDENCE).assemble("acme", "GTIN:001", [_catalog("atg", "Shoe")])
    assert doc.meta.content_hash is not None
    assert doc.meta.media_hash is not None


def test_provenance_records_which_source_supplied_each_domain():
    doc = Assembler(PRECEDENCE).assemble(
        "acme", "GTIN:001", [_catalog("atg", "Shoe"), _price("erp", 99.0)]
    )
    assert doc.meta.provenance["price"] == "erp"
    assert doc.meta.provenance["catalog"] == "atg"
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/fragments/test_assembler.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.fragments.assembler'`

- [ ] **Step 3: Implement precedence**

Create `src/csearch/fragments/precedence.py`:

```python
from dataclasses import dataclass, field

from csearch.fragments.store import Fragment
from csearch.model.enums import Domain


@dataclass
class PrecedenceConfig:
    """Which source wins when several claim the same domain. Earlier = higher rank."""

    order: dict[Domain, list[str]] = field(default_factory=dict)

    def rank(self, domain: Domain, source_id: str) -> int:
        sources = self.order.get(domain, [])
        return sources.index(source_id) if source_id in sources else len(sources) + 1

    def winner(self, domain: Domain, frags: list[Fragment]) -> Fragment | None:
        candidates = [f for f in frags if f.domain == domain]
        if not candidates:
            return None
        return min(candidates, key=lambda f: self.rank(domain, f.source_id))
```

- [ ] **Step 4: Implement the assembler**

Create `src/csearch/fragments/assembler.py`:

```python
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import Fragment
from csearch.model.document import (
    CPD,
    AvailabilityBlock,
    Content,
    Eligibility,
    Identity,
    Price,
    Scope,
)
from csearch.model.enums import Availability, Domain, RecordType
from csearch.model.hashing import compute_content_hash, compute_media_hash


class Assembler:
    """Merges domain fragments into one canonical document."""

    def __init__(self, precedence: PrecedenceConfig) -> None:
        self._precedence = precedence

    def assemble(
        self, tenant_id: str, resolution_key: str, frags: list[Fragment]
    ) -> CPD | None:
        catalog = self._precedence.winner(Domain.CATALOG, frags)
        if catalog is None:
            return None  # orphan — no catalog fragment, no document

        p = catalog.payload
        doc = CPD(
            identity=Identity(
                record_type=RecordType(p["record_type"]),
                product_id=p["product_id"],
                variant_id=p.get("variant_id"),
                sku=p["sku"],
                rollup_key=p.get("rollup_key"),
                gtin=p.get("gtin"),
            ),
            scope=Scope(
                tenant_id=tenant_id,
                site_id=p["site_id"],
                catalog_id=p["catalog_id"],
                locale=p["locale"],
            ),
            content=Content(
                title=p["title"],
                brand=p.get("brand"),
                short_desc=p.get("short_desc", {}),
                long_desc=p.get("long_desc", {}),
            ),
        )
        provenance = {Domain.CATALOG.value: catalog.source_id}

        price_frag = self._precedence.winner(Domain.PRICE, frags)
        if price_frag:
            doc.prices = [Price(**pr) for pr in price_frag.payload.get("prices", [])]
            provenance[Domain.PRICE.value] = price_frag.source_id

        inv_frag = self._precedence.winner(Domain.INVENTORY, frags)
        if inv_frag:
            ip = inv_frag.payload
            doc.availability = AvailabilityBlock(
                status=Availability(ip.get("status", "in_stock")),
                inventory_total=ip.get("inventory_total", 0),
                inventory_by_location=ip.get("inventory_by_location", {}),
            )
            provenance[Domain.INVENTORY.value] = inv_frag.source_id

        ent_frag = self._precedence.winner(Domain.ENTITLEMENT, frags)
        if ent_frag:
            doc.eligibility = Eligibility(
                entitlement_tokens=ent_frag.payload.get("entitlement_tokens", ["public"])
            )
            provenance[Domain.ENTITLEMENT.value] = ent_frag.source_id

        doc.meta.provenance = provenance
        doc.meta.content_hash = compute_content_hash(doc)
        doc.meta.media_hash = compute_media_hash(doc)
        return doc
```

- [ ] **Step 5: Run to verify it passes**

```bash
uv run pytest tests/fragments/test_assembler.py -v
```
Expected: `6 passed`

- [ ] **Step 6: Commit**

```bash
git add src/csearch/fragments/precedence.py src/csearch/fragments/assembler.py tests/fragments/test_assembler.py
git commit -m "feat(fragments): precedence-based assembler with provenance"
```

---

## Task 9: RetrievalPlan and IndexAdapter protocol

**Files:**
- Create: `src/csearch/model/plan.py`
- Create: `src/csearch/index/__init__.py`
- Create: `src/csearch/index/adapter.py`
- Test: `tests/model/test_plan.py`

- [ ] **Step 1: Write the failing test**

Create `tests/model/test_plan.py`:

```python
from csearch.model.plan import Facet, Filter, LexicalStrategy, RetrievalPlan, VectorStrategy


def test_plan_carries_no_engine_syntax():
    """The engine boundary: strategies and weights, never Solr query strings."""
    plan = RetrievalPlan(
        strategies=[
            LexicalStrategy(fields={"title_en": 3.0, "brand_text": 1.5}, query="running shoe"),
            VectorStrategy(field="text_vector", topk=100, weight=0.4, vector=[0.1, 0.2]),
        ],
        filters=[Filter(field="site_id", eq="US")],
        facets=[Facet(field="category_paths", type="hierarchical", prefix="1/")],
        collapse="rollup_key",
    )
    serialized = plan.model_dump_json()
    assert "{!" not in serialized       # no Solr local params
    assert "fq=" not in serialized      # no Solr parameter names
    assert plan.strategies[0].type == "lexical"
    assert plan.strategies[1].type == "vector"


def test_filter_supports_any_for_entitlement_tokens():
    f = Filter(field="entitlement_tokens", any=["public", "segA"])
    assert f.any == ["public", "segA"]
    assert f.eq is None


def test_plan_defaults_to_lexical_only_fusion():
    plan = RetrievalPlan(strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="x")])
    assert plan.fusion.mode == "weighted"
    assert plan.rerank is None
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/model/test_plan.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.model.plan'`

- [ ] **Step 3: Implement the plan model**

Create `src/csearch/model/plan.py`:

```python
from typing import Literal

from pydantic import BaseModel, Field


class LexicalStrategy(BaseModel):
    type: Literal["lexical"] = "lexical"
    fields: dict[str, float]
    query: str


class VectorStrategy(BaseModel):
    type: Literal["vector"] = "vector"
    field: str
    topk: int = 100
    weight: float = 0.4
    vector: list[float] = Field(default_factory=list)


class Filter(BaseModel):
    field: str
    eq: str | None = None
    any: list[str] | None = None
    gte: float | None = None
    lte: float | None = None


class Facet(BaseModel):
    field: str
    type: Literal["terms", "range", "hierarchical"] = "terms"
    limit: int = 20
    prefix: str | None = None


class Fusion(BaseModel):
    mode: Literal["weighted", "rrf"] = "weighted"
    lexical: float = 1.0
    vector: float = 0.4


class RetrievalPlan(BaseModel):
    """Engine-agnostic. Contains strategy and intent, never engine syntax."""

    strategies: list[LexicalStrategy | VectorStrategy] = Field(default_factory=list)
    filters: list[Filter] = Field(default_factory=list)
    facets: list[Facet] = Field(default_factory=list)
    collapse: str | None = None
    fusion: Fusion = Field(default_factory=Fusion)
    rerank: str | None = None
    start: int = 0
    rows: int = 24
```

- [ ] **Step 4: Implement the adapter protocol**

Create `src/csearch/index/__init__.py` (empty) and `src/csearch/index/adapter.py`:

```python
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from csearch.model.document import CPD
from csearch.model.plan import RetrievalPlan


class Hit(BaseModel):
    doc_id: str
    score: float
    fields: dict[str, Any] = Field(default_factory=dict)


class ResultSet(BaseModel):
    hits: list[Hit] = Field(default_factory=list)
    total: int = 0
    facets: dict[str, Any] = Field(default_factory=dict)


@runtime_checkable
class IndexAdapter(Protocol):
    """The engine boundary. The only interface that knows an engine exists.

    Every method is collection-scoped: one adapter serves many collections,
    which is what makes blue/green rebuilds possible (build catalog_v2 while
    catalog_v1 still serves). The signatures MUST match SolrAdapter --
    tests/index/test_adapter_contract.py enforces this, because a protocol
    nothing checks is just a comment.
    """

    def upsert(self, docs: list[CPD], collection: str) -> None:
        """Slow lane: full document write. Triggered by content changes."""
        ...

    def patch(self, doc_id: str, fields: dict[str, Any], collection: str) -> None:
        """Fast lane: in-place docValues update. Never re-enriches."""
        ...

    def delete(self, doc_ids: list[str], collection: str) -> None: ...

    def commit(self, collection: str) -> None: ...

    def build_projection(self, collection: str, configset: str) -> None:
        """Create a new collection for a blue/green rebuild."""
        ...

    def swap_alias(self, alias: str, target_collection: str) -> None:
        """Atomically repoint an alias. The zero-downtime reindex mechanism."""
        ...

    def delete_alias(self, alias: str) -> None:
        """Remove an alias. REQUIRED before dropping a collection it points at --
        Solr refuses DELETE on a collection still referenced by an alias."""
        ...

    def query(self, plan: RetrievalPlan, collection: str) -> ResultSet: ...
```

- [ ] **Step 5: Run to verify it passes**

```bash
uv run pytest tests/model/test_plan.py -v
```
Expected: `3 passed`

- [ ] **Step 6: Commit**

```bash
git add src/csearch/model/plan.py src/csearch/index tests/model/test_plan.py
git commit -m "feat(index): RetrievalPlan contract and IndexAdapter protocol"
```

---

## Task 10: Solr configset

**Files:**
- Create: `ops/solr/configsets/catalog/conf/managed-schema.xml`
- Create: `ops/solr/configsets/catalog/conf/solrconfig.xml`

Implements the field layout from spec §6.4. Three rules encoded here, each derived from a
verified consult finding:
1. Vectors are `stored="true"` — otherwise an atomic update destroys them.
2. Fast-lane fields are `indexed="false" stored="false" docValues="true"` — the only
   configuration that permits true in-place update.
3. `brand_text` is unstemmed and `title_en`/`title_es` are separate fields so BM25 IDF is
   computed independently per language.

- [ ] **Step 1: Create the schema**

Create `ops/solr/configsets/catalog/conf/managed-schema.xml`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<schema name="catalog" version="1.6">

  <uniqueKey>id</uniqueKey>

  <!-- ===== types ===== -->
  <fieldType name="string" class="solr.StrField" sortMissingLast="true" docValues="true"/>
  <fieldType name="boolean" class="solr.BoolField"/>
  <fieldType name="pint"   class="solr.IntPointField"   docValues="true"/>
  <fieldType name="pfloat" class="solr.FloatPointField" docValues="true"/>
  <fieldType name="pdate"  class="solr.DatePointField"  docValues="true"/>

  <fieldType name="text_en" class="solr.TextField" positionIncrementGap="100">
    <analyzer>
      <tokenizer class="solr.StandardTokenizerFactory"/>
      <filter class="solr.LowerCaseFilterFactory"/>
      <filter class="solr.EnglishPossessiveFilterFactory"/>
      <filter class="solr.EnglishMinimalStemFilterFactory"/>
    </analyzer>
  </fieldType>

  <!-- Spanish: light stemming only. Aggressive stemming destroys brand names. -->
  <fieldType name="text_es" class="solr.TextField" positionIncrementGap="100">
    <analyzer>
      <tokenizer class="solr.StandardTokenizerFactory"/>
      <filter class="solr.LowerCaseFilterFactory"/>
      <filter class="solr.SpanishLightStemFilterFactory"/>
    </analyzer>
  </fieldType>

  <!-- Unstemmed: brands and model numbers must never be stemmed -->
  <fieldType name="text_exact" class="solr.TextField" positionIncrementGap="100">
    <analyzer>
      <tokenizer class="solr.StandardTokenizerFactory"/>
      <filter class="solr.LowerCaseFilterFactory"/>
    </analyzer>
  </fieldType>

  <fieldType name="knn_384" class="solr.DenseVectorField"
             vectorDimension="384" similarityFunction="cosine"/>

  <!-- ===== identity and scope ===== -->
  <field name="id"             type="string" indexed="true" stored="true" required="true"/>
  <field name="_version_"      type="plong"  indexed="false" stored="false"/>
  <fieldType name="plong" class="solr.LongPointField" docValues="true"/>

  <field name="tenant_id"      type="string" indexed="true" stored="true"/>
  <field name="site_id"        type="string" indexed="true" stored="true"/>
  <field name="catalog_id"     type="string" indexed="true" stored="true"/>
  <field name="channel"        type="string" indexed="true" stored="true"/>
  <field name="market"         type="string" indexed="true" stored="true"/>
  <field name="record_type"    type="string" indexed="true" stored="true"/>
  <field name="product_id"     type="string" indexed="true" stored="true"/>
  <field name="variant_id"     type="string" indexed="true" stored="true"/>
  <field name="rollup_key"     type="string" indexed="true" stored="true"/>

  <!-- alternate keys: never stemmed, never folded -->
  <field name="sku"  type="string" indexed="true" stored="true"/>
  <field name="gtin" type="string" indexed="true" stored="true"/>
  <field name="upc"  type="string" indexed="true" stored="true"/>
  <field name="mpn"  type="string" indexed="true" stored="true"/>

  <field name="entitlement_tokens" type="string" indexed="true" stored="true" multiValued="true"/>
  <field name="effective_from" type="pdate" indexed="true" stored="true"/>
  <field name="effective_to"   type="pdate" indexed="true" stored="true"/>

  <!-- ===== searchable text (independent IDF per locale) ===== -->
  <field name="title_en"    type="text_en"    indexed="true" stored="true"/>
  <field name="title_es"    type="text_es"    indexed="true" stored="false"/>
  <field name="brand_exact" type="string"     indexed="true" stored="true"/>
  <field name="brand_text"  type="text_exact" indexed="true" stored="false"/>

  <field name="category_paths"   type="string" indexed="true" stored="true" multiValued="true"/>
  <field name="primary_category" type="string" indexed="true" stored="true"/>

  <!-- ===== registry-driven dynamic attributes ===== -->
  <dynamicField name="attr_s_*"  type="string"     indexed="true" stored="true"/>
  <dynamicField name="attr_ms_*" type="string"     indexed="true" stored="true" multiValued="true"/>
  <dynamicField name="attr_i_*"  type="pint"       indexed="true" stored="true"/>
  <dynamicField name="attr_f_*"  type="pfloat"     indexed="true" stored="true"/>
  <dynamicField name="attr_b_*"  type="boolean"    indexed="true" stored="true"/>
  <dynamicField name="attr_t_*"  type="text_en"    indexed="true" stored="false"/>
  <dynamicField name="pos_i_*"   type="pint"       indexed="true" stored="true"/>

  <!-- ===== FAST LANE: in-place docValues update requires all three flags ===== -->
  <!-- price_grp_f_* not price_grp_*_f: Solr allows exactly ONE wildcard, leading
       or trailing. A middle wildcard fails CREATE. -->
  <dynamicField name="price_grp_f_*" type="pfloat" indexed="false" stored="false" docValues="true"/>
  <field name="inv_total_i"   type="pint"   indexed="false" stored="false" docValues="true"/>
  <field name="rating_bayes_f" type="pfloat" indexed="false" stored="false" docValues="true"/>
  <field name="views_30d_i"   type="pint"   indexed="false" stored="false" docValues="true"/>
  <field name="availability_s" type="string" indexed="true" stored="true"/>

  <!-- ===== vectors: MUST be stored, or atomic updates destroy them ===== -->
  <field name="text_vector"  type="knn_384" indexed="true" stored="true"/>
  <field name="image_vector" type="knn_384" indexed="true" stored="true"/>

  <!-- degraded-mode display fallback -->
  <field name="display_min_s" type="string" indexed="false" stored="true"/>
  <field name="content_hash"  type="string" indexed="true"  stored="true"/>

  <!-- No copyField into brand_text: the mapper populates brand_exact and brand_text
       explicitly, and a copyField would append a second value to a single-valued
       field, failing every write. An earlier version copied from title_en, which
       made brand_text a duplicate of the title so brand_text:<brand> never matched. -->
</schema>
```

- [ ] **Step 2: Create a minimal solrconfig**

Create `ops/solr/configsets/catalog/conf/solrconfig.xml`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<config>
  <luceneMatchVersion>10.0.0</luceneMatchVersion>
  <dataDir>${solr.data.dir:}</dataDir>
  <directoryFactory name="DirectoryFactory"
                    class="${solr.directoryFactory:solr.NRTCachingDirectoryFactory}"/>
  <!-- Managed, not Classic: ClassicIndexSchemaFactory looks for a file literally
       named schema.xml and fails CREATE with "Can't find resource 'schema.xml'". -->
  <schemaFactory class="ManagedIndexSchemaFactory">
    <bool name="mutable">false</bool>
    <str name="managedSchemaResourceName">managed-schema.xml</str>
  </schemaFactory>

  <updateHandler class="solr.DirectUpdateHandler2">
    <updateLog><str name="dir">${solr.ulog.dir:}</str></updateLog>
    <!-- never commit per document: a commit invalidates every cache -->
    <autoCommit><maxTime>15000</maxTime><openSearcher>false</openSearcher></autoCommit>
    <autoSoftCommit><maxTime>10000</maxTime></autoSoftCommit>
  </updateHandler>

  <query>
    <filterCache class="solr.CaffeineCache" size="512" initialSize="512" autowarmCount="128"/>
    <queryResultCache class="solr.CaffeineCache" size="512" initialSize="512" autowarmCount="64"/>
    <documentCache class="solr.CaffeineCache" size="512" initialSize="512"/>
  </query>

  <requestHandler name="/select" class="solr.SearchHandler">
    <lst name="defaults">
      <str name="echoParams">explicit</str>
      <int name="rows">24</int>
      <str name="df">title_en</str>
    </lst>
  </requestHandler>

  <requestHandler name="/update" class="solr.UpdateRequestHandler"/>
</config>
```

- [ ] **Step 3: Upload the configset and create a collection**

```bash
export JAVA_HOME=/opt/homebrew/opt/openjdk@21
~/opt/solr-10.0.0/bin/solr zk upconfig -n catalog \
  -d ops/solr/configsets/catalog -z localhost:9983
curl -s "http://localhost:8983/solr/admin/collections?action=CREATE&name=catalog_test_v1&numShards=1&replicationFactor=1&collection.configName=catalog"
```
Expected: JSON with `"status":0`. If the schema has an error, Solr reports it here — fix and re-upload.

- [ ] **Step 4: Verify the fast-lane fields are configured correctly**

```bash
curl -s "http://localhost:8983/solr/catalog_test_v1/schema/fields/inv_total_i" | python3 -m json.tool
```
Expected: `"indexed": false, "stored": false, "docValues": true` — the only combination permitting in-place update.

- [ ] **Step 5: Commit**

```bash
git add ops/solr
git commit -m "ops(solr): catalog configset with fast-lane docValues and stored vectors"
```

---

## Task 11: CPD to Solr document mapping

**Files:**
- Create: `src/csearch/index/mapping.py`
- Test: `tests/index/test_mapping.py`

- [ ] **Step 1: Write the failing test**

Create `tests/index/__init__.py` (empty) and `tests/index/test_mapping.py`:

```python
import json

from csearch.index.mapping import cpd_to_solr_doc
from csearch.model.document import (
    CPD, Attribute, AvailabilityBlock, Content, Identity, Image, Price, Scope, Taxonomy,
)
from csearch.model.enums import Availability, RecordType


def _doc() -> CPD:
    return CPD(
        identity=Identity(
            record_type=RecordType.VARIANT, product_id="p1", variant_id="v1",
            sku="S1", rollup_key="p1", gtin="0001",
        ),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": "Running Shoe", "es-US": "Zapato"}, brand="Nike"),
        attributes=[
            Attribute(key="color", value="red", is_variant_axis=True),
            Attribute(key="weight_g", value=320),
        ],
        taxonomy=Taxonomy(category_paths=["0/Apparel", "1/Apparel/Shoes"]),
        prices=[Price(price_group="default", currency="USD", list_price=100.0)],
        availability=AvailabilityBlock(status=Availability.IN_STOCK, inventory_total=7),
        images=[Image(url="https://x/1.jpg", role="hero")],
    )


def test_doc_id_uses_composite_route_key():
    assert cpd_to_solr_doc(_doc())["id"] == "acme!US!v1"


def test_locale_fields_are_separate():
    d = cpd_to_solr_doc(_doc())
    assert d["title_en"] == "Running Shoe"
    assert d["title_es"] == "Zapato"


def test_attributes_map_to_typed_dynamic_fields():
    d = cpd_to_solr_doc(_doc())
    assert d["attr_s_color"] == "red"
    assert d["attr_i_weight_g"] == 320


def test_price_maps_to_price_group_field():
    assert cpd_to_solr_doc(_doc())["price_grp_f_default"] == 100.0


def test_fast_lane_fields_are_present():
    d = cpd_to_solr_doc(_doc())
    assert d["inv_total_i"] == 7
    assert d["availability_s"] == "in_stock"


def test_display_min_is_json_for_degraded_mode():
    payload = json.loads(cpd_to_solr_doc(_doc())["display_min_s"])
    assert payload["title"] == "Running Shoe"
    assert payload["image"] == "https://x/1.jpg"


def test_long_description_is_not_indexed():
    """Strategy D: display-only content is hydrated at read, never indexed."""
    doc = _doc()
    doc.content.long_desc = {"en-US": "x" * 5000}
    assert "long_desc" not in cpd_to_solr_doc(doc)
```

- [ ] **Step 2: Run to verify it fails**

```bash
mkdir -p tests/index && touch tests/index/__init__.py
uv run pytest tests/index/test_mapping.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.index.mapping'`

- [ ] **Step 3: Implement**

Create `src/csearch/index/mapping.py`:

```python
import json
from typing import Any

from csearch.model.document import CPD

_LOCALE_SUFFIX = {"en-US": "en", "en": "en", "es-US": "es", "es": "es"}


def _attr_field(key: str, value: Any) -> str:
    if isinstance(value, bool):
        return f"attr_b_{key}"
    if isinstance(value, int):
        return f"attr_i_{key}"
    if isinstance(value, float):
        return f"attr_f_{key}"
    return f"attr_s_{key}"


def cpd_to_solr_doc(doc: CPD) -> dict[str, Any]:
    """Strategy D: only fields used to filter, facet, sort or match are indexed.

    Display-only content (long_desc, marketing copy, per-currency display prices)
    is deliberately excluded and hydrated at read time.
    """
    out: dict[str, Any] = {
        "id": doc.doc_id,
        "tenant_id": doc.scope.tenant_id,
        "site_id": doc.scope.site_id,
        "catalog_id": doc.scope.catalog_id,
        "channel": doc.scope.channel,
        "market": doc.scope.market,
        "record_type": doc.identity.record_type.value,
        "product_id": doc.identity.product_id,
        "sku": doc.identity.sku,
        "entitlement_tokens": doc.eligibility.entitlement_tokens,
        "availability_s": doc.availability.status.value,
        "inv_total_i": doc.availability.inventory_total,
        "views_30d_i": doc.signals.views_30d,
        "content_hash": doc.meta.content_hash,
    }
    if doc.identity.variant_id:
        out["variant_id"] = doc.identity.variant_id
    if doc.identity.rollup_key:
        out["rollup_key"] = doc.identity.rollup_key
    if doc.identity.gtin:
        out["gtin"] = doc.identity.gtin

    for locale, title in doc.content.title.items():
        suffix = _LOCALE_SUFFIX.get(locale)
        if suffix:
            out[f"title_{suffix}"] = title

    if doc.content.brand:
        out["brand_exact"] = doc.content.brand
        out["brand_text"] = doc.content.brand

    if doc.taxonomy.category_paths:
        out["category_paths"] = doc.taxonomy.category_paths
    if doc.taxonomy.primary_category:
        out["primary_category"] = doc.taxonomy.primary_category
    for cat_id, position in doc.taxonomy.position_in_category.items():
        out[f"pos_i_{cat_id}"] = position

    for attr in doc.attributes:
        out[_attr_field(attr.key, attr.value)] = attr.value

    for price in doc.prices:
        out[f"price_grp_f_{price.price_group}"] = price.sale_price or price.list_price

    if doc.signals.rating_bayesian is not None:
        out["rating_bayes_f"] = doc.signals.rating_bayesian

    if doc.derived.text_vector:
        out["text_vector"] = doc.derived.text_vector
    if doc.derived.image_vector:
        out["image_vector"] = doc.derived.image_vector

    hero = next((i.url for i in doc.images if i.role == "hero"), None)
    base_price = doc.prices[0].list_price if doc.prices else None
    out["display_min_s"] = json.dumps(
        {
            "title": next(iter(doc.content.title.values()), None),
            "image": hero,
            "price": base_price,
        }
    )
    return out
```

- [ ] **Step 4: Run to verify it passes**

```bash
uv run pytest tests/index/test_mapping.py -v
```
Expected: `7 passed`

- [ ] **Step 5: Commit**

```bash
git add src/csearch/index/mapping.py tests/index/test_mapping.py
git commit -m "feat(index): CPD to Solr mapping following scope strategy D"
```

---

## Task 12: SolrAdapter — upsert, delete, query

**Files:**
- Create: `src/csearch/index/solr.py`
- Test: `tests/index/test_solr_adapter.py`

- [ ] **Step 1: Write the failing test**

Create `tests/index/test_solr_adapter.py`:

```python
import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Price, Scope
from csearch.model.enums import RecordType
from csearch.model.plan import Facet, Filter, LexicalStrategy, RetrievalPlan

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


def _doc(sku: str, title: str, brand: str = "Nike") -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": title}, brand=brand),
        prices=[Price(price_group="default", currency="USD", list_price=100.0)],
    )


@pytest.fixture()
def adapter(solr_url):
    a = SolrAdapter(solr_url)
    a.delete_by_query(COLLECTION, "*:*")
    yield a
    a.delete_by_query(COLLECTION, "*:*")


def test_upsert_then_query_returns_the_document(adapter):
    adapter.upsert([_doc("S1", "Running Shoe")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 3.0}, query="running")]
    )
    rs = adapter.query(plan, COLLECTION)
    assert rs.total == 1
    assert rs.hits[0].doc_id == "acme!US!S1"


def test_filter_narrows_results(adapter):
    adapter.upsert([_doc("S1", "Running Shoe"), _doc("S2", "Trail Shoe", "Asics")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")],
        filters=[Filter(field="brand_exact", eq="Asics")],
    )
    assert adapter.query(plan, COLLECTION).total == 1


def test_entitlement_filter_uses_any(adapter):
    d = _doc("S3", "Restricted Item")
    d.eligibility.entitlement_tokens = ["segA"]
    adapter.upsert([_doc("S1", "Public Shoe"), d], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="*")],
        filters=[Filter(field="entitlement_tokens", any=["public"])],
    )
    rs = adapter.query(plan, COLLECTION)
    assert all(h.doc_id != "acme!US!S3" for h in rs.hits)


def test_facets_are_returned(adapter):
    adapter.upsert([_doc("S1", "Running Shoe"), _doc("S2", "Trail Shoe", "Asics")], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")],
        facets=[Facet(field="brand_exact", type="terms")],
    )
    rs = adapter.query(plan, COLLECTION)
    assert set(rs.facets["brand_exact"]) == {"Nike", "Asics"}


def test_delete_removes_the_document(adapter):
    adapter.upsert([_doc("S1", "Running Shoe")], COLLECTION)
    adapter.commit(COLLECTION)
    adapter.delete(["acme!US!S1"], COLLECTION)
    adapter.commit(COLLECTION)
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="running")]
    )
    assert adapter.query(plan, COLLECTION).total == 0
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/index/test_solr_adapter.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.index.solr'`

- [ ] **Step 3: Implement**

Create `src/csearch/index/solr.py`:

```python
from typing import Any

import httpx

from csearch.index.adapter import Hit, ResultSet
from csearch.index.mapping import cpd_to_solr_doc
from csearch.model.document import CPD
from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan, VectorStrategy


class SolrAdapter:
    """The only module that knows Solr syntax exists."""

    def __init__(self, base_url: str, timeout: float = 30.0) -> None:
        self._base = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout)

    # ---------- write ----------

    def upsert(self, docs: list[CPD], collection: str) -> None:
        payload = [cpd_to_solr_doc(d) for d in docs]
        r = self._client.post(f"{self._base}/{collection}/update", json=payload)
        r.raise_for_status()

    def patch(self, doc_id: str, fields: dict[str, Any], collection: str) -> None:
        """Fast lane. Uses Solr atomic 'set' on docValues-only fields."""
        atomic = {"id": doc_id, **{k: {"set": v} for k, v in fields.items()}}
        r = self._client.post(f"{self._base}/{collection}/update", json=[atomic])
        r.raise_for_status()

    def delete(self, doc_ids: list[str], collection: str) -> None:
        r = self._client.post(
            f"{self._base}/{collection}/update", json={"delete": doc_ids}
        )
        r.raise_for_status()

    def delete_by_query(self, collection: str, query: str) -> None:
        r = self._client.post(
            f"{self._base}/{collection}/update?commit=true",
            json={"delete": {"query": query}},
        )
        r.raise_for_status()

    def commit(self, collection: str) -> None:
        r = self._client.get(f"{self._base}/{collection}/update?commit=true")
        r.raise_for_status()

    # ---------- lifecycle ----------

    def build_projection(self, collection: str, configset: str) -> None:
        r = self._client.get(
            f"{self._base}/admin/collections",
            params={
                "action": "CREATE", "name": collection, "numShards": 1,
                "replicationFactor": 1, "collection.configName": configset,
            },
        )
        r.raise_for_status()

    def swap_alias(self, alias: str, target_collection: str) -> None:
        r = self._client.get(
            f"{self._base}/admin/collections",
            params={"action": "CREATEALIAS", "name": alias, "collections": target_collection},
        )
        r.raise_for_status()

    def drop_collection(self, collection: str) -> None:
        r = self._client.get(
            f"{self._base}/admin/collections",
            params={"action": "DELETE", "name": collection},
        )
        r.raise_for_status()

    # ---------- read ----------

    @staticmethod
    def _filter_to_fq(f: Filter) -> str:
        if f.eq is not None:
            return f'{f.field}:"{f.eq}"'
        if f.any:
            joined = " OR ".join(f'"{v}"' for v in f.any)
            return f"{f.field}:({joined})"
        lo = f.gte if f.gte is not None else "*"
        hi = f.lte if f.lte is not None else "*"
        return f"{f.field}:[{lo} TO {hi}]"

    def query(self, plan: RetrievalPlan, collection: str) -> ResultSet:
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

        r = self._client.get(f"{self._base}/{collection}/select", params=params)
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
Expected: `5 passed`

- [ ] **Step 5: Commit**

```bash
git add src/csearch/index/solr.py tests/index/test_solr_adapter.py
git commit -m "feat(index): SolrAdapter with kNN as reranker to preserve facet domain"
```

---

## Task 13: Blue/green rebuild

**Files:**
- Modify: `tests/index/test_solr_adapter.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/index/test_solr_adapter.py`:

```python
def test_blue_green_alias_swap(adapter):
    """Zero-downtime reindex: build v2, verify, repoint alias, drop v1."""
    alias = "catalog_bg_test"
    v1, v2 = "catalog_bg_v1", "catalog_bg_v2"

    for c in (v1, v2):
        try:
            adapter.drop_collection(c)
        except Exception:
            pass

    adapter.build_projection(v1, "catalog")
    adapter.upsert([_doc("OLD", "Old Shoe")], v1)
    adapter.commit(v1)
    adapter.swap_alias(alias, v1)

    plan = RetrievalPlan(strategies=[LexicalStrategy(fields={"title_en": 1.0}, query="shoe")])
    assert adapter.query(plan, alias).hits[0].doc_id == "acme!US!OLD"

    adapter.build_projection(v2, "catalog")
    adapter.upsert([_doc("NEW", "New Shoe")], v2)
    adapter.commit(v2)
    adapter.swap_alias(alias, v2)

    assert adapter.query(plan, alias).hits[0].doc_id == "acme!US!NEW"

    adapter.drop_collection(v1)
    assert adapter.query(plan, alias).total == 1

    adapter.drop_collection(v2)
```

- [ ] **Step 2: Run to verify it fails, then passes**

```bash
uv run pytest tests/index/test_solr_adapter.py::test_blue_green_alias_swap -v
```
Expected: PASS — `build_projection` and `swap_alias` were implemented in Task 12.
If it fails with a collection-exists error, the cleanup block did not run; drop the
collections manually and re-run.

- [ ] **Step 3: Commit**

```bash
git add tests/index/test_solr_adapter.py
git commit -m "test(index): blue/green alias swap for zero-downtime reindex"
```

---

## Task 14: Query pipeline runner

**Files:**
- Create: `src/csearch/model/context.py`
- Create: `src/csearch/query/__init__.py`
- Create: `src/csearch/query/runner.py`
- Test: `tests/query/test_runner.py`

- [ ] **Step 1: Write the failing test**

Create `tests/query/__init__.py` (empty) and `tests/query/test_runner.py`:

```python
from csearch.model.context import QueryContext
from csearch.query.runner import PipelineRunner, Stage


class AppendStage:
    def __init__(self, name: str) -> None:
        self.name = name

    def run(self, ctx: QueryContext) -> QueryContext:
        ctx.derived.corrected = (ctx.derived.corrected or "") + self.name
        return ctx


class BoomStage:
    name = "boom"

    def run(self, ctx: QueryContext) -> QueryContext:
        raise RuntimeError("stage exploded")


def _ctx() -> QueryContext:
    return QueryContext.new(raw="shoes", tenant_id="acme", site_id="US", locale="en-US")


def test_stages_run_in_order():
    runner = PipelineRunner([AppendStage("a"), AppendStage("b"), AppendStage("c")])
    assert runner.run(_ctx()).derived.corrected == "abc"


def test_pipeline_is_configuration_not_code():
    """Reordering stages requires no code change — this enables degraded mode."""
    runner = PipelineRunner([AppendStage("c"), AppendStage("a")])
    assert runner.run(_ctx()).derived.corrected == "ca"


def test_diagnostics_record_every_stage():
    runner = PipelineRunner([AppendStage("a"), AppendStage("b")])
    ctx = runner.run(_ctx())
    assert [s["name"] for s in ctx.diag.stages] == ["a", "b"]
    assert all("ms" in s for s in ctx.diag.stages)


def test_a_failing_stage_is_recorded_and_does_not_abort_the_pipeline():
    runner = PipelineRunner([AppendStage("a"), BoomStage(), AppendStage("b")])
    ctx = runner.run(_ctx())
    assert ctx.derived.corrected == "ab"
    boom = next(s for s in ctx.diag.stages if s["name"] == "boom")
    assert "stage exploded" in boom["error"]


def test_stage_protocol_is_satisfied_by_duck_typing():
    stage: Stage = AppendStage("a")
    assert stage.name == "a"
```

- [ ] **Step 2: Run to verify it fails**

```bash
mkdir -p tests/query && touch tests/query/__init__.py
uv run pytest tests/query/test_runner.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.model.context'`

- [ ] **Step 3: Implement the context**

Create `src/csearch/model/context.py`:

```python
from typing import Any

from pydantic import BaseModel, Field

from csearch.index.adapter import ResultSet
from csearch.model.plan import RetrievalPlan


class QueryInput(BaseModel):
    raw: str
    modality: str = "text"
    tenant_id: str
    site_id: str
    locale: str
    channel: str = "web"
    entitlement_tokens: list[str] = Field(default_factory=lambda: ["public"])


class QueryDerived(BaseModel):
    corrected: str | None = None
    language: str | None = None
    intent: str | None = None
    entities: dict[str, str] = Field(default_factory=dict)


class QueryOutput(BaseModel):
    results: ResultSet | None = None
    layout: list[dict[str, Any]] = Field(default_factory=list)
    redirect: str | None = None


class Diagnostics(BaseModel):
    """Not a debug afterthought — this is the explainability payload."""

    stages: list[dict[str, Any]] = Field(default_factory=list)
    rules_fired: list[str] = Field(default_factory=list)


class QueryContext(BaseModel):
    input: QueryInput
    derived: QueryDerived = Field(default_factory=QueryDerived)
    plan: RetrievalPlan | None = None
    output: QueryOutput = Field(default_factory=QueryOutput)
    diag: Diagnostics = Field(default_factory=Diagnostics)

    @classmethod
    def new(cls, raw: str, tenant_id: str, site_id: str, locale: str) -> "QueryContext":
        return cls(
            input=QueryInput(raw=raw, tenant_id=tenant_id, site_id=site_id, locale=locale)
        )
```

- [ ] **Step 4: Implement the runner**

Create `src/csearch/query/__init__.py` (empty) and `src/csearch/query/runner.py`:

```python
import time
from typing import Protocol

from csearch.model.context import QueryContext


class Stage(Protocol):
    """Every stage has the same signature. That is what makes the pipeline
    configuration rather than code."""

    name: str

    def run(self, ctx: QueryContext) -> QueryContext: ...


class PipelineRunner:
    def __init__(self, stages: list[Stage]) -> None:
        self._stages = stages

    def run(self, ctx: QueryContext) -> QueryContext:
        for stage in self._stages:
            started = time.perf_counter()
            entry: dict[str, object] = {"name": stage.name}
            try:
                result = stage.run(ctx)
                if result is None:
                    # A stage that mutates ctx but forgets `return ctx` is a far more
                    # common bug than one that raises. Without this guard the append
                    # below would raise AttributeError OUTSIDE the try, killing the
                    # whole pipeline -- the exact failure this runner exists to prevent.
                    raise TypeError(f"stage {stage.name!r} returned None, expected QueryContext")
                ctx = result
            except Exception as exc:
                entry["error"] = str(exc)
            entry["ms"] = round((time.perf_counter() - started) * 1000, 2)
            ctx.diag.stages.append(entry)
        return ctx
```

- [ ] **Step 5: Run to verify it passes**

```bash
uv run pytest tests/query/test_runner.py -v
```
Expected: `5 passed`

- [ ] **Step 6: Commit**

```bash
git add src/csearch/model/context.py src/csearch/query tests/query
git commit -m "feat(query): pipeline runner with per-stage diagnostics"
```

---

## Task 15: The three core stages

**Files:**
- Create: `src/csearch/query/stages/__init__.py`
- Create: `src/csearch/query/stages/parse.py`
- Create: `src/csearch/query/stages/retrieve.py`
- Create: `src/csearch/query/stages/present.py`
- Test: `tests/query/test_stages.py`

- [ ] **Step 1: Write the failing test**

Create `tests/query/test_stages.py`:

```python
import json

import pytest

from csearch.index.adapter import Hit, ResultSet
from csearch.model.context import QueryContext
from csearch.query.stages.parse import ParseStage
from csearch.query.stages.present import PresentStage
from csearch.query.stages.retrieve import RetrieveStage


class FakeAdapter:
    def __init__(self) -> None:
        self.last_plan = None

    def query(self, plan, collection):
        self.last_plan = plan
        return ResultSet(
            hits=[Hit(doc_id="acme!US!S1", score=1.0,
                      fields={"display_min_s": json.dumps({"title": "Shoe", "price": 99.0})})],
            total=1,
        )


def _ctx(raw: str = "  Running   SHOES  ") -> QueryContext:
    return QueryContext.new(raw=raw, tenant_id="acme", site_id="US", locale="en-US")


def test_parse_normalises_whitespace_and_case():
    ctx = ParseStage().run(_ctx())
    assert ctx.derived.corrected == "running shoes"


def test_parse_strips_accents_via_nfkd():
    ctx = ParseStage().run(_ctx("audífonos"))
    assert ctx.derived.corrected == "audifonos"


def test_parse_sets_language_from_locale():
    ctx = ParseStage().run(_ctx())
    assert ctx.derived.language == "en"


def test_retrieve_builds_a_plan_with_scope_filters():
    ctx = ParseStage().run(_ctx())
    adapter = FakeAdapter()
    ctx = RetrieveStage(adapter, collection="catalog").run(ctx)
    fields = {f.field for f in adapter.last_plan.filters}
    assert {"site_id", "entitlement_tokens"} <= fields


def test_retrieve_targets_the_locale_specific_title_field():
    ctx = ParseStage().run(_ctx())
    adapter = FakeAdapter()
    RetrieveStage(adapter, collection="catalog").run(ctx)
    assert "title_en" in adapter.last_plan.strategies[0].fields


def test_present_hydrates_from_display_min_fallback():
    ctx = ParseStage().run(_ctx())
    ctx = RetrieveStage(FakeAdapter(), collection="catalog").run(ctx)
    ctx = PresentStage().run(ctx)
    grid = next(s for s in ctx.output.layout if s["slot"] == "main")
    assert grid["results"][0]["title"] == "Shoe"


def test_present_emits_a_layout_not_a_bare_list():
    """The response is a composed page — the Experience Manager equivalent."""
    ctx = ParseStage().run(_ctx())
    ctx = RetrieveStage(FakeAdapter(), collection="catalog").run(ctx)
    ctx = PresentStage().run(ctx)
    assert [s["slot"] for s in ctx.output.layout] == ["main"]
    assert ctx.output.layout[0]["type"] == "product_grid"
```

- [ ] **Step 2: Run to verify it fails**

```bash
uv run pytest tests/query/test_stages.py -v
```
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.query.stages'`

- [ ] **Step 3: Implement ParseStage**

Create `src/csearch/query/stages/__init__.py` (empty) and `src/csearch/query/stages/parse.py`:

```python
import re
import unicodedata

from csearch.model.context import QueryContext

_WS = re.compile(r"\s+")


def strip_accents(text: str) -> str:
    """NFKD then drop combining marks.

    NOTE: this folds 'ñ' to 'n'. Spec §6.4 requires a MappingCharFilterFactory in
    Solr that folds Spanish accents but preserves ñ. This query-side helper is
    deliberately simple; the ñ-safe mapping is an index-side concern handled in a
    later plan when the Spanish analyzer is added.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


class ParseStage:
    name = "parse"

    def run(self, ctx: QueryContext) -> QueryContext:
        normalized = _WS.sub(" ", ctx.input.raw.strip()).lower()
        ctx.derived.corrected = strip_accents(normalized)
        ctx.derived.language = ctx.input.locale.split("-")[0]
        return ctx
```

- [ ] **Step 4: Implement RetrieveStage**

Create `src/csearch/query/stages/retrieve.py`:

```python
from csearch.model.context import QueryContext
from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan

_TITLE_FIELD = {"en": "title_en", "es": "title_es"}


class RetrieveStage:
    """Builds a RetrievalPlan and hands it to whichever engine is configured."""

    name = "retrieve"

    def __init__(self, adapter, collection: str) -> None:
        self._adapter = adapter
        self._collection = collection

    def run(self, ctx: QueryContext) -> QueryContext:
        lang = ctx.derived.language or "en"
        title_field = _TITLE_FIELD.get(lang, "title_en")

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
        )
        ctx.plan = plan
        ctx.output.results = self._adapter.query(plan, self._collection)
        return ctx
```

- [ ] **Step 5: Implement PresentStage**

Create `src/csearch/query/stages/present.py`:

```python
import json

from csearch.model.context import QueryContext


class PresentStage:
    """Hydrates display data and emits layout slots rather than a bare result list."""

    name = "present"

    def run(self, ctx: QueryContext) -> QueryContext:
        results = ctx.output.results
        if results is None:
            return ctx

        rows = []
        for hit in results.hits:
            row = {"doc_id": hit.doc_id, "score": hit.score}
            raw = hit.fields.get("display_min_s")
            if raw:
                try:
                    display = json.loads(raw)
                except (ValueError, TypeError):
                    display = None
                # A corrupt or non-object payload on ONE document must not blank the
                # whole results page. Degrade that row to id+score and keep going.
                if isinstance(display, dict):
                    row.update(display)
            rows.append(row)

        ctx.output.layout = [
            {
                "slot": "main",
                "type": "product_grid",
                "results": rows,
                "total": results.total,
                "facets": results.facets,
            }
        ]
        return ctx
```

- [ ] **Step 6: Run to verify it passes**

```bash
uv run pytest tests/query/test_stages.py -v
```
Expected: `7 passed`

- [ ] **Step 7: Commit**

```bash
git add src/csearch/query/stages tests/query/test_stages.py
git commit -m "feat(query): parse, retrieve and present stages with layout output"
```

---

## Task 16: End-to-end vertical slice

**Files:**
- Test: `tests/test_end_to_end.py`

Proves the whole core: fragments in → assembled → indexed → queried → layout out.

- [ ] **Step 1: Write the failing test**

Create `tests/test_end_to_end.py`:

```python
import pytest

from csearch.fragments.assembler import Assembler
from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import Fragment, FragmentStore
from csearch.index.solr import SolrAdapter
from csearch.model.context import QueryContext
from csearch.model.enums import Domain
from csearch.query.runner import PipelineRunner
from csearch.query.stages.parse import ParseStage
from csearch.query.stages.present import PresentStage
from csearch.query.stages.retrieve import RetrieveStage

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"

PRECEDENCE = PrecedenceConfig(
    order={Domain.CATALOG: ["atg"], Domain.PRICE: ["erp", "atg"]}
)


def test_fragments_to_search_results(db, solr_url):
    store = FragmentStore(db)
    store.put(Fragment(
        tenant_id="acme", resolution_key="GTIN:900", source_id="atg",
        domain=Domain.CATALOG, source_version=1,
        payload={
            "record_type": "simple", "product_id": "p900", "sku": "S900",
            "site_id": "US", "catalog_id": "master", "locale": "en-US",
            "title": {"en-US": "Zoom Running Shoe"}, "brand": "Nike",
        },
    ))
    store.put(Fragment(
        tenant_id="acme", resolution_key="GTIN:900", source_id="erp",
        domain=Domain.PRICE, source_version=1,
        payload={"prices": [
            {"price_group": "default", "currency": "USD", "list_price": 149.0}
        ]},
    ))

    frags = store.fragments_for_record("acme", "GTIN:900")
    doc = Assembler(PRECEDENCE).assemble("acme", "GTIN:900", frags)
    assert doc is not None

    adapter = SolrAdapter(solr_url)
    adapter.delete_by_query(COLLECTION, "*:*")
    adapter.upsert([doc], COLLECTION)
    adapter.commit(COLLECTION)

    runner = PipelineRunner([
        ParseStage(),
        RetrieveStage(adapter, collection=COLLECTION),
        PresentStage(),
    ])
    ctx = runner.run(
        QueryContext.new(raw="Running Shoe", tenant_id="acme", site_id="US", locale="en-US")
    )

    grid = ctx.output.layout[0]
    assert grid["total"] == 1
    assert grid["results"][0]["title"] == "Zoom Running Shoe"
    assert grid["results"][0]["price"] == 149.0
    assert [s["name"] for s in ctx.diag.stages] == ["parse", "retrieve", "present"]
    assert all("error" not in s for s in ctx.diag.stages)

    adapter.delete_by_query(COLLECTION, "*:*")


def test_stale_event_cannot_corrupt_the_index(db, solr_url):
    """The monotonic guard, proven end to end."""
    store = FragmentStore(db)
    base = {
        "record_type": "simple", "product_id": "p901", "sku": "S901",
        "site_id": "US", "catalog_id": "master", "locale": "en-US", "brand": "Nike",
    }
    store.put(Fragment(
        tenant_id="acme", resolution_key="GTIN:901", source_id="atg", domain=Domain.CATALOG,
        source_version=200, payload={**base, "title": {"en-US": "Correct Title"}},
    ))
    store.put(Fragment(
        tenant_id="acme", resolution_key="GTIN:901", source_id="atg", domain=Domain.CATALOG,
        source_version=100, payload={**base, "title": {"en-US": "Stale Title"}},
    ))

    frags = store.fragments_for_record("acme", "GTIN:901")
    doc = Assembler(PRECEDENCE).assemble("acme", "GTIN:901", frags)
    assert doc.content.title["en-US"] == "Correct Title"
```

- [ ] **Step 2: Run to verify it passes**

```bash
./ops/bin/start-dev.sh
uv run pytest tests/test_end_to_end.py -v
```
Expected: `2 passed`

- [ ] **Step 3: Run the whole suite**

```bash
uv run pytest -v
uv run ruff check .
```
Expected: all tests pass, `All checks passed!`

- [ ] **Step 4: Commit**

```bash
git add tests/test_end_to_end.py
git commit -m "test: end-to-end vertical slice from fragments to layout"
```

---

## Task 17: Spike S1 — Querqy on Solr 9.10.1

**Files:**
- Create: `tests/spikes/test_spike_s1_querqy.py`

Architecture-determining: if Querqy has no Solr 9.10.1 build, the merchandising rule layer
must be designed differently. Find out now, not in month three.

- [ ] **Step 1: Find the Querqy release matching Solr 9.10.1**

```bash
curl -s "https://api.github.com/repos/querqy/querqy/releases?per_page=20" \
  | python3 -c "
import json,sys
for r in json.load(sys.stdin):
    assets=[a['name'] for a in r.get('assets',[])]
    print(r['tag_name'], r['published_at'][:10], assets[:4])
"
```
Record which tag mentions Solr 9.10 or 9.x. If none exists, **stop and report** — this
invalidates spec assumption A4.

- [ ] **Step 2: Write the spike test**

Create `tests/spikes/__init__.py` (empty) and `tests/spikes/test_spike_s1_querqy.py`:

```python
import httpx
import pytest

pytestmark = [pytest.mark.spike, pytest.mark.live]


def test_querqy_queryparser_is_registered(solr_url):
    """Passes only after the Querqy JAR is installed and solrconfig declares the parser.

    Failure here is a FINDING, not a defect: it means Querqy has no build for
    Solr 9.10.1 and spec assumption A4 must be revisited.
    """
    r = httpx.get(
        f"{solr_url}/catalog_test_v1/select",
        params={"q": "shoe", "defType": "querqy", "rows": 0},
        timeout=15.0,
    )
    assert r.status_code == 200, (
        f"querqy parser not available: HTTP {r.status_code} — {r.text[:300]}"
    )
```

- [ ] **Step 3: Run it and record the outcome**

```bash
uv run pytest tests/spikes/test_spike_s1_querqy.py -v -m spike
```
Expected on a clean install: FAIL with `unknown query parser 'querqy'`.
That is the pre-installation baseline. Install the JAR into
`~/opt/solr-9.10.1/server/solr-webapp/webapp/WEB-INF/lib/`, declare the parser in
`solrconfig.xml`, restart Solr, and re-run.

- [ ] **Step 4: Write the finding into the spec**

Append the result to `docs/superpowers/specs/2026-08-11-commerce-search-core-design.md`
under §11, recording: Querqy version tested, Solr version, PASS or FAIL, and the decision.

- [ ] **Step 5: Commit**

```bash
git add tests/spikes docs/superpowers/specs
git commit -m "spike(S1): Querqy compatibility with Solr 9.10.1"
```

---

## Task 18: Spike S3 — price filtering on docValues-only fields

**Files:**
- Create: `tests/spikes/test_spike_s3_docvalues_price.py`

Architecture-determining: in-place update requires `indexed=false`, which may make price
range filtering fall back to a docValues scan. If that scan is too slow, a third path is
needed — a separate indexed price field updated on the slow lane, accepting staleness.

- [ ] **Step 1: Write the spike**

Create `tests/spikes/test_spike_s3_docvalues_price.py`:

```python
import random
import time

import httpx
import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Price, Scope
from csearch.model.enums import RecordType

pytestmark = [pytest.mark.spike, pytest.mark.live]

COLLECTION = "catalog_test_v1"
N_DOCS = 50_000
BUDGET_MS = 50.0


def _doc(i: int) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=f"p{i}", sku=f"S{i}"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": f"Product {i}"}, brand="Nike"),
        prices=[Price(price_group="default", currency="USD",
                      list_price=round(random.uniform(5, 500), 2))],
    )


def test_price_range_filter_latency_on_docvalues_only_field(solr_url):
    adapter = SolrAdapter(solr_url, timeout=300.0)
    adapter.delete_by_query(COLLECTION, "*:*")

    for start in range(0, N_DOCS, 5000):
        adapter.upsert([_doc(i) for i in range(start, start + 5000)], COLLECTION)
    adapter.commit(COLLECTION)

    client = httpx.Client(timeout=60.0)
    timings = []
    for _ in range(20):
        t0 = time.perf_counter()
        r = client.get(
            f"{solr_url}/{COLLECTION}/select",
            params={"q": "*:*", "fq": "price_grp_f_default:[50 TO 150]", "rows": 24},
        )
        r.raise_for_status()
        timings.append((time.perf_counter() - t0) * 1000)

    timings.sort()
    p50, p95 = timings[len(timings) // 2], timings[int(len(timings) * 0.95)]
    print(f"\nSPIKE S3 — {N_DOCS} docs: p50={p50:.1f}ms  p95={p95:.1f}ms")

    adapter.delete_by_query(COLLECTION, "*:*")
    assert p95 < BUDGET_MS, (
        f"FINDING: docValues-only price range filter p95={p95:.1f}ms exceeds "
        f"{BUDGET_MS}ms. Spec §6.4 needs a separate indexed price field."
    )


def test_in_place_update_does_not_destroy_the_vector(solr_url):
    """Guards the trap: a non-stored vector is silently lost on atomic update."""
    adapter = SolrAdapter(solr_url)
    adapter.delete_by_query(COLLECTION, "*:*")

    doc = _doc(1)
    doc.derived.text_vector = [0.1] * 384
    adapter.upsert([doc], COLLECTION)
    adapter.commit(COLLECTION)

    adapter.patch(doc.doc_id, {"inv_total_i": 0}, COLLECTION)
    adapter.commit(COLLECTION)

    r = httpx.get(
        f"{solr_url}/{COLLECTION}/select",
        params={"q": f'id:"{doc.doc_id}"', "fl": "id,text_vector"},
        timeout=30.0,
    )
    docs = r.json()["response"]["docs"]
    assert docs, "document disappeared after atomic update"
    assert len(docs[0].get("text_vector", [])) == 384, (
        "FINDING: vector lost on atomic update — text_vector must be stored=true"
    )

    adapter.delete_by_query(COLLECTION, "*:*")
```

- [ ] **Step 2: Run the spike**

```bash
uv run pytest tests/spikes/test_spike_s3_docvalues_price.py -v -m spike -s
```
Expected: printed p50/p95 figures. The indexing step takes a few minutes.
**Both outcomes are valid results** — record whichever occurs.

- [ ] **Step 3: Record the measurement in the spec**

Append actual p50/p95 numbers to §11 of the design doc, and state the decision:
keep the docValues-only price field, or add a separate indexed price field.

- [ ] **Step 4: Commit**

```bash
git add tests/spikes/test_spike_s3_docvalues_price.py docs/superpowers/specs
git commit -m "spike(S3): measure docValues price filter latency and vector survival"
```

---

## Task 19: Test ergonomics and README

**Files:**
- Create: `README.md`
- Modify: `pyproject.toml`

- [ ] **Step 1: Make the default test run exclude spikes**

Modify the `[tool.pytest.ini_options]` block in `pyproject.toml`:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-m 'not spike' --strict-markers"
markers = [
    "live: requires local Postgres and/or Solr running",
    "spike: architecture spike, not part of the regression suite",
]
```

- [ ] **Step 2: Create `README.md`**

```markdown
# csearch — commerce search platform core

Core of a commerce search platform. The Fragment Store (Postgres) is the source of
truth; Solr is a disposable projection rebuilt via blue/green alias swap.

## Design documents

- Spec: `docs/superpowers/specs/2026-08-11-commerce-search-core-design.md`
- Plan: `docs/superpowers/plans/2026-08-11-core-foundation.md`
- LLM consults (with corrections applied): `docs/CONSULTS/`

## Prerequisites

- Python 3.12 via `uv` (system Python 3.14 is too new for several ML wheels)
- Java 21 via `brew install openjdk@21` (Solr's minimum for 10.x; also what Solr 9 was tested on — system Java 25 is untested)
- PostgreSQL 17 via `brew install postgresql@17`
- Apache Solr 10.0.0 — installed by `ops/bin/setup-solr.sh`

## Getting started

```bash
uv sync
./ops/bin/setup-solr.sh
./ops/bin/start-dev.sh

# create the test collection (first run only)
export JAVA_HOME=/opt/homebrew/opt/openjdk@21
~/opt/solr-10.0.0/bin/solr zk upconfig -n catalog -d ops/solr/configsets/catalog -z localhost:9983
curl -s "http://localhost:8983/solr/admin/collections?action=CREATE&name=catalog_test_v1&numShards=1&replicationFactor=1&collection.configName=catalog"

uv run pytest -v          # regression suite (spikes excluded)
uv run pytest -m spike -s # architecture spikes, with output
uv run ruff check .
```

Tests run against **live local Postgres and Solr**, not mocks. No container runtime is
required or used.

## Module boundaries

| Module | Owns | Knows nothing about |
|---|---|---|
| `model/` | Data contracts, pure | I/O of any kind |
| `fragments/` | Postgres | Solr |
| `index/` | Solr — the only place Solr syntax appears | Postgres |
| `query/` | Orchestration | Either datastore directly |
```

- [ ] **Step 3: Verify the default run skips spikes**

```bash
uv run pytest -v 2>&1 | tail -5
```
Expected: summary shows deselected spike tests and all others passing.

- [ ] **Step 4: Commit**

```bash
git add README.md pyproject.toml
git commit -m "docs: README and pytest marker configuration"
```

---

## Self-review

**Spec coverage:**

| Spec section | Task |
|---|---|
| §4.1 Document Model | 3, 4, 5 |
| §4.2 RetrievalPlan | 9 |
| §4.3 QueryContext | 14 |
| §5.3 Fragment Store + monotonic guard | 6, 7 |
| §5.4 Assembler + precedence + provenance | 8 |
| §6.1 13 blocks | 4 |
| §6.2 Strategy D | 11 (`test_long_description_is_not_indexed`) |
| §6.4 Field layout | 10 |
| §7 Enrichment Orchestrator | **Deferred — Plan 2** (hash gating built in Task 5) |
| §8 Blue/green rebuild | 12, 13 |
| §9 Query pipeline | 14, 15 (3 of 13 stages; rest in Plan 3) |
| §9.1 kNN as reranker | 12 |
| §9.2 Layout contract | 15 |
| §11 Spikes S1, S3 | 17, 18 |
| §11 Spikes S2, S4, S5, S6 | **Deferred — Plan 2** (need embedding infrastructure) |
| §5.3 Orphan parking | **Deferred — Plan 2** (table created in Task 6) |
| Registries | **Deferred — Plan 2** |
| §6.1 Assembler domain coverage | Task 8 — **CATALOG/PRICE/INVENTORY/ENTITLEMENT only.** REVIEWS, CONTENT, MEDIA **deferred to Plan 2/3**; pinned by `test_assembler_consumes_domains_explicitly`. Consequence: `doc.images` is always empty so `media_hash` is currently constant. |

**Type consistency:** `Domain`, `RecordType` and `Availability` are defined once in Task 3
and imported everywhere. `Fragment` is defined in Task 7 and used by Tasks 8 and 16.
`RetrievalPlan`, `Filter`, `Facet`, `LexicalStrategy` and `VectorStrategy` are defined in
Task 9 and used in Tasks 12 and 15. `ResultSet`/`Hit` are defined in Task 9 and used in
Tasks 12, 14 and 15. `SolrAdapter.query(plan, collection)` has a consistent two-argument
signature in Tasks 12, 13, 15 and 16.

**Known deviation:** `ParseStage.strip_accents` folds `ñ` to `n`. This is documented in the
code with a pointer to the ñ-safe `MappingCharFilterFactory` requirement, which is
index-side and lands with the Spanish analyzer in a later plan.

---

## Follow-on plans

- **Plan 2 — Enrichment & Registries:** Enrichment Orchestrator DAG, Tenant and Attribute
  Registries, orphan replay, spikes S2/S4/S5/S6, embedding integration.
- **Plan 3 — Connectors:** ATG or WCS connector, feed patterns, fair scheduling, drift detection.
- **Plan 4 — Full query pipeline:** the remaining 10 stages, Querqy rules, federation, composition.
- **Plan 5 — Storefront SDK & Admin Console.**
- **Plan 6 — Multimodal:** voice, image, cross-lingual.
- **Parked — Endeca Application Analyzer.**
