# Experience Layer Phase 1 — Typed Cartridges and Page Model

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give merchandisers authored pages built from typed cartridges, so a malformed cartridge is rejected when it is written instead of rendering broken in front of a shopper — and make every seam pluggable, so a cartridge type or a page store can be added later without editing core.

**Architecture:** A new `experience/` module holds cartridge schemas (pure data), a `CartridgeRegistry` **instance** with `register()` as the extension point, a `PageRepository` **Protocol** with a Postgres implementation, and a `Page` model. A new `PageStage` writes cartridges into `ctx.output.zones` in the shape `PresentStage` already renders, so no rendering code changes.

**Tech Stack:** Python 3.12, Pydantic v2, `typing.Protocol`, SQLAlchemy Core, FastAPI, pytest against live Postgres (no mocks).

---

## Standing rules for whoever executes this

Read `CLAUDE.md` at the repo root first. Three things bite immediately:

1. 🔴 **Run `./ops/bin/init-db.sh` after every `pytest` run.** The `db` fixture drops its tables at teardown, so a green suite leaves the dev database with no schema. The API then serves HTTP 200 with merchandising silently doing nothing.
2. 🔴 **Do not commit until Ajay asks.** Every task ends staged and reviewable, not committed.
3. **No mocks.** Tests run against live Postgres (`./ops/bin/start-dev.sh`). DB tests carry `pytestmark = pytest.mark.live`, which is *not* excluded from the default run.

Verify before starting:

```bash
./ops/bin/start-dev.sh && ./ops/bin/init-db.sh && uv run pytest -q
```

Expected: the existing suite passes.

---

## Module tree

Spec D2a requires every seam to be a Protocol. This is what that means here.

```
src/csearch/experience/
    __init__.py       package marker
    model.py          cartridge schemas + Page. PURE DATA. imports pydantic only.
    registry.py       CartridgeRegistry (instance, with register()) + validate_page().
                      THE extension point: a new cartridge type is a register() call.
    repository.py     PageRepository Protocol. No sqlalchemy, no I/O.
    store.py          PostgresPageStore — one implementation of PageRepository.
    schema.py         the pages table.
src/csearch/query/stages/page.py   PageStage, depends on PageRepository not on the store.
```

**Why `Page` does not validate itself.** The repository's other models (`Effect`, `SynonymSet`) self-validate, and that is right for them because their rules are fixed. Cartridge types are *pluggable*, so validity depends on which registry you ask — a model cannot self-validate against a registry it was never given. Validation therefore lives in `validate_page(page, registry)` and is called at the boundaries that have a registry: the API and the store. `Page` stays pure data, which is also what keeps `model.py` importable by anything.

---

## Task 1: Cartridge schemas

**Files:**
- Create: `src/csearch/experience/__init__.py`
- Create: `src/csearch/experience/model.py`
- Test: `tests/experience/__init__.py`, `tests/experience/test_model.py`

- [ ] **Step 1: Write the failing test**

Create `tests/experience/__init__.py` (empty) and `tests/experience/test_model.py`:

```python
import pytest
from pydantic import ValidationError

from csearch.experience.model import (
    BannerCartridge,
    ProductCarouselCartridge,
    RichTextCartridge,
)


def test_banner_requires_a_headline():
    with pytest.raises(ValidationError):
        BannerCartridge(headline="")


def test_banner_round_trips_with_its_type_tag():
    assert BannerCartridge(headline="Winter sale").model_dump()["type"] == "banner"


def test_carousel_rejects_an_empty_doc_list():
    """A carousel with no products renders an empty box. That looks like a
    styling bug, so nobody reports it. Fail at write time instead."""
    with pytest.raises(ValidationError):
        ProductCarouselCartridge(title="Top picks", doc_ids=[])


def test_rich_text_requires_content():
    with pytest.raises(ValidationError):
        RichTextCartridge(html="")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/experience/test_model.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'csearch.experience'`

- [ ] **Step 3: Write minimal implementation**

Create `src/csearch/experience/__init__.py` (empty file).

Create `src/csearch/experience/model.py`:

```python
from typing import Any, Literal

from pydantic import BaseModel, Field


class BannerCartridge(BaseModel):
    """A promotional banner placed in a zone.

    `type` is a Literal with a default rather than a plain string: it makes the
    class self-describing when dumped to JSONB, and it is what the registry
    dispatches on when the payload is read back.
    """

    type: Literal["banner"] = "banner"
    headline: str = Field(min_length=1)
    image_url: str | None = None
    cta_url: str | None = None
    cta_label: str | None = None


class RichTextCartridge(BaseModel):
    type: Literal["rich_text"] = "rich_text"
    html: str = Field(min_length=1)


class ProductCarouselCartridge(BaseModel):
    type: Literal["product_carousel"] = "product_carousel"
    title: str = Field(min_length=1)
    doc_ids: list[str] = Field(min_length=1)


class Page(BaseModel):
    """An authored page: named zones, each an ORDERED list of cartridges.

    Cartridges are plain dicts, not typed instances, so a page round-trips
    through JSONB unchanged and so this module stays free of any registry
    import. They are still checked -- by `registry.validate_page` at every
    boundary that writes one -- so "stored as a dict" never means "unchecked".

    Deliberately NOT self-validating, unlike Effect and SynonymSet. Cartridge
    types are pluggable, so validity depends on which registry is asked, and a
    model cannot self-validate against a registry it was never handed.

    Order WITHIN a zone is the merchandiser's intent and is preserved. Order
    ACROSS zones is decided by _ZONE_ORDER in PresentStage, so a page cannot
    rearrange the page furniture by accident.
    """

    page_id: str
    tenant_id: str
    site_id: str
    zones: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    enabled: bool = True
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/experience/test_model.py -v`
Expected: PASS, 4 passed

- [ ] **Step 5: Lint and stage**

```bash
uv run ruff check src/csearch/experience tests/experience
git add src/csearch/experience/__init__.py src/csearch/experience/model.py tests/experience/
```

Commit message when Ajay approves: `feat(experience): typed cartridge schemas and page model`

---

## Task 2: Cartridge registry — the extension point

**Files:**
- Create: `src/csearch/experience/registry.py`
- Test: `tests/experience/test_registry.py`

- [ ] **Step 1: Write the failing test**

Create `tests/experience/test_registry.py`:

```python
import pytest
from pydantic import BaseModel

from csearch.experience.model import Page
from csearch.experience.registry import (
    CartridgeRegistry,
    DuplicateCartridgeError,
    UnknownCartridgeError,
    default_registry,
    validate_page,
)


def test_default_registry_knows_the_built_ins():
    got = default_registry().validate({"type": "banner", "headline": "Winter sale"})
    assert got.headline == "Winter sale"


def test_a_new_cartridge_type_needs_no_core_edit():
    """This is the whole point of the registry being an instance: integrating a
    new cartridge type is a register() call, not a change to a shared dict."""

    class VideoCartridge(BaseModel):
        type: str = "video"
        url: str

    registry = CartridgeRegistry()
    registry.register("video", VideoCartridge)
    assert registry.validate({"type": "video", "url": "/v.mp4"}).url == "/v.mp4"


def test_registering_a_name_twice_is_an_error():
    """Silent overwrite would let a plugin hijack 'banner' and change what every
    existing page renders."""

    class Other(BaseModel):
        type: str = "banner"

    registry = CartridgeRegistry()
    registry.register("banner", Other)
    with pytest.raises(DuplicateCartridgeError):
        registry.register("banner", Other)


def test_registries_are_isolated_from_each_other():
    """A custom registry must not leak into the default one, or a test would
    change production behaviour."""

    class VideoCartridge(BaseModel):
        type: str = "video"
        url: str

    CartridgeRegistry().register("video", VideoCartridge)
    with pytest.raises(UnknownCartridgeError):
        default_registry().validate({"type": "video", "url": "/v.mp4"})


def test_unknown_type_names_the_valid_ones():
    with pytest.raises(UnknownCartridgeError) as exc:
        default_registry().validate({"type": "bannner", "headline": "x"})
    assert "banner" in str(exc.value)


def test_missing_type_is_an_unknown_cartridge_not_a_crash():
    with pytest.raises(UnknownCartridgeError):
        default_registry().validate({"headline": "x"})


def test_validate_page_reports_zone_and_index():
    """'a cartridge is invalid' is not actionable on a page with twenty of
    them. The error must say which one."""
    page = Page(
        page_id="p",
        tenant_id="acme",
        site_id="US",
        zones={"top": [{"type": "banner", "headline": "ok"}, {"type": "bannner"}]},
    )
    with pytest.raises(UnknownCartridgeError) as exc:
        validate_page(page, default_registry())
    assert "top" in str(exc.value) and "1" in str(exc.value)


def test_validate_page_accepts_a_valid_page():
    page = Page(
        page_id="p",
        tenant_id="acme",
        site_id="US",
        zones={"top": [{"type": "banner", "headline": "ok"}]},
    )
    assert validate_page(page, default_registry()) is page
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/experience/test_registry.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'csearch.experience.registry'`

- [ ] **Step 3: Write minimal implementation**

Create `src/csearch/experience/registry.py`:

```python
from pydantic import BaseModel

from csearch.experience.model import (
    BannerCartridge,
    Page,
    ProductCarouselCartridge,
    RichTextCartridge,
)


class UnknownCartridgeError(ValueError):
    """A cartridge type nothing can render.

    A distinct type, not a bare ValueError, so the API can turn it into a 422
    without also swallowing pydantic's validation errors and reporting the
    wrong cause.
    """


class DuplicateCartridgeError(ValueError):
    """A cartridge name was registered twice."""


class CartridgeRegistry:
    """Cartridge types, as an INSTANCE rather than a module-level dict.

    This is the extension point of the whole layer (spec D2a): adding a
    cartridge type -- from a plugin, a CMS, or a customer build -- is a
    register() call, not an edit to shared core state.

    An instance rather than a global for two reasons. A global is process-wide,
    so a test that registers a type changes production behaviour for everything
    else in the process. And a per-tenant or per-deployment registry becomes
    possible without redesigning anything.
    """

    def __init__(self) -> None:
        self._types: dict[str, type[BaseModel]] = {}

    def register(self, name: str, model: type[BaseModel]) -> None:
        """Add a cartridge type.

        Refuses to overwrite. A silent overwrite would let a late-loading plugin
        redefine 'banner' and change what every existing page renders, with
        nothing in any log to say so.
        """
        if name in self._types:
            raise DuplicateCartridgeError(f"cartridge {name!r} is already registered")
        self._types[name] = model

    def names(self) -> list[str]:
        return sorted(self._types)

    def validate(self, payload: dict) -> BaseModel:
        """The ONE place a cartridge payload becomes a typed object.

        Every write path comes through here. A second parsing path is how a
        cartridge ends up valid on one endpoint and invalid on another.
        """
        kind = payload.get("type")
        model = self._types.get(kind) if isinstance(kind, str) else None
        if model is None:
            known = ", ".join(self.names())
            raise UnknownCartridgeError(
                f"unknown cartridge type {kind!r}; known types: {known}"
            )
        return model.model_validate(payload)


def _build_default() -> CartridgeRegistry:
    registry = CartridgeRegistry()
    registry.register("banner", BannerCartridge)
    registry.register("rich_text", RichTextCartridge)
    registry.register("product_carousel", ProductCarouselCartridge)
    return registry


_DEFAULT = _build_default()


def default_registry() -> CartridgeRegistry:
    """The built-in cartridge types.

    A function, not a bare module attribute, so callers cannot rebind it and so
    the composition root can hand a different registry to anything that takes
    one as an argument.
    """
    return _DEFAULT


def validate_page(page: Page, registry: CartridgeRegistry) -> Page:
    """Validate every cartridge on a page, naming the one that failed.

    Returns the page so it can be used inline at a boundary. The zone and index
    are in the message because "a cartridge is invalid" is not actionable on a
    page carrying twenty of them.
    """
    for zone, cartridges in page.zones.items():
        for index, payload in enumerate(cartridges):
            try:
                registry.validate(payload)
            except UnknownCartridgeError as exc:
                raise UnknownCartridgeError(f"zone {zone!r} item {index}: {exc}") from exc
            except Exception as exc:
                raise ValueError(f"zone {zone!r} item {index}: {exc}") from exc
    return page
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/experience/ -v`
Expected: PASS, 12 passed

- [ ] **Step 5: Lint and stage**

```bash
uv run ruff check src/csearch/experience tests/experience
git add src/csearch/experience/registry.py tests/experience/test_registry.py
```

Commit message when approved: `feat(experience): pluggable cartridge registry`

---

## Task 3: PageRepository Protocol

**Files:**
- Create: `src/csearch/experience/repository.py`
- Test: `tests/experience/test_repository.py`

- [ ] **Step 1: Write the failing test**

Create `tests/experience/test_repository.py`:

```python
from csearch.experience.model import Page
from csearch.experience.repository import PageRepository


class InMemoryPageRepository:
    """A second implementation, written to prove the Protocol is implementable
    by something that is not Postgres. It is also what PageStage tests use, so
    the Protocol has two real users from day one rather than one."""

    def __init__(self) -> None:
        self._pages: dict[tuple[str, str, str], Page] = {}

    def put(self, page: Page) -> None:
        self._pages[(page.tenant_id, page.site_id, page.page_id)] = page

    def get(self, tenant_id: str, site_id: str, page_id: str) -> Page | None:
        return self._pages.get((tenant_id, site_id, page_id))

    def list_active(self, tenant_id: str, site_id: str) -> list[Page]:
        return sorted(
            (
                p
                for (t, s, _), p in self._pages.items()
                if t == tenant_id and s == site_id and p.enabled
            ),
            key=lambda p: p.page_id,
        )


def test_in_memory_repository_satisfies_the_protocol():
    assert isinstance(InMemoryPageRepository(), PageRepository)


def test_a_class_missing_a_method_does_not_satisfy_it():
    """A runtime_checkable Protocol that everything passes proves nothing."""

    class Partial:
        def get(self, tenant_id, site_id, page_id):
            return None

    assert not isinstance(Partial(), PageRepository)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/experience/test_repository.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'csearch.experience.repository'`

- [ ] **Step 3: Write minimal implementation**

Create `src/csearch/experience/repository.py`:

```python
from typing import Protocol, runtime_checkable

from csearch.experience.model import Page

__all__ = ["Page", "PageRepository"]


@runtime_checkable
class PageRepository(Protocol):
    """Where authored pages live.

    A Protocol so the store can be replaced -- a CMS-backed page store is the
    expected second implementation (spec D2a). Every method is
    tenant-and-site-scoped because pages are tenant data and the query must be
    scoped, not merely the id: doc_ids were namespaced while the QUERY was not,
    once, and two tenants saw each other's products.

    NOTE on @runtime_checkable: isinstance() checks that the METHODS EXIST. It
    does not check signatures or return types, so an object with a get() taking
    no arguments still passes. It is a smoke test, not a contract.
    """

    def put(self, page: Page) -> None: ...

    def get(self, tenant_id: str, site_id: str, page_id: str) -> Page | None: ...

    def list_active(self, tenant_id: str, site_id: str) -> list[Page]: ...
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/experience/test_repository.py -v`
Expected: PASS, 2 passed

- [ ] **Step 5: Lint and stage**

```bash
uv run ruff check src/csearch/experience tests/experience
git add src/csearch/experience/repository.py tests/experience/test_repository.py
```

Commit message when approved: `feat(experience): PageRepository protocol`

---

## Task 4: PostgresPageStore

**Files:**
- Create: `src/csearch/experience/schema.py`
- Create: `src/csearch/experience/store.py`
- Test: `tests/experience/test_store.py`

- [ ] **Step 1: Write the failing test**

Create `tests/experience/test_store.py`:

```python
import pytest

from csearch.experience.model import Page
from csearch.experience.repository import PageRepository
from csearch.experience.store import PostgresPageStore

pytestmark = pytest.mark.live


def _page(page_id: str = "winter", headline: str = "Winter sale", **over) -> Page:
    base = dict(
        page_id=page_id,
        tenant_id="acme",
        site_id="US",
        zones={"top": [{"type": "banner", "headline": headline}]},
    )
    base.update(over)
    return Page(**base)


def test_store_satisfies_the_repository_protocol(db):
    assert isinstance(PostgresPageStore(db), PageRepository)


def test_put_then_get_round_trips(db):
    store = PostgresPageStore(db)
    store.put(_page())
    assert store.get("acme", "US", "winter").zones["top"][0]["headline"] == "Winter sale"


def test_put_is_an_upsert(db):
    store = PostgresPageStore(db)
    store.put(_page())
    store.put(_page(headline="Spring sale"))
    assert store.get("acme", "US", "winter").zones["top"][0]["headline"] == "Spring sale"


def test_get_returns_none_when_absent(db):
    assert PostgresPageStore(db).get("acme", "US", "nope") is None


def test_pages_are_scoped_to_tenant_and_site(db):
    """The tenant filter is a SECURITY boundary, not tidiness."""
    store = PostgresPageStore(db)
    store.put(_page())
    assert store.get("rival", "US", "winter") is None
    assert store.get("acme", "EU", "winter") is None


def test_list_returns_enabled_pages_in_id_order(db):
    store = PostgresPageStore(db)
    store.put(_page(page_id="b"))
    store.put(_page(page_id="a"))
    store.put(_page(page_id="c", enabled=False))
    assert [p.page_id for p in store.list_active("acme", "US")] == ["a", "b"]


def test_list_is_scoped_to_tenant(db):
    store = PostgresPageStore(db)
    store.put(_page())
    assert store.list_active("rival", "US") == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/experience/test_store.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'csearch.experience.store'`

- [ ] **Step 3: Write minimal implementation**

Create `src/csearch/experience/schema.py`:

```python
from sqlalchemy import Boolean, Column, DateTime, String, Table, func
from sqlalchemy.dialects.postgresql import JSONB

from csearch.fragments.schema import metadata

# Reusing fragments' MetaData is DELIBERATE and matches rules/schema.py: the
# `db` test fixture calls create_all() on that one object, so a second MetaData
# here would leave this table uncreated and every page test would fail on a
# missing relation.
pages = Table(
    "pages",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("site_id", String, primary_key=True),
    Column("page_id", String, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("enabled", Boolean, nullable=False, default=True),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

__all__ = ["metadata", "pages"]
```

Create `src/csearch/experience/store.py`:

```python
from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert

from csearch.experience.model import Page
from csearch.experience.schema import pages


class PostgresPageStore:
    """A PageRepository backed by Postgres.

    Named for its backing store rather than as the PageStore, because the
    Protocol expects a second implementation and a name that claims to be the
    only one ages badly.

    Uncached, for the same reason as RuleStore: a merchandiser expects a page
    edit to take effect on the next query, not on the next deploy. When this
    becomes a latency problem, cache with an explicit TTL and say what the TTL
    is -- do not let staleness arrive by accident.
    """

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def put(self, page: Page) -> None:
        payload = page.model_dump(mode="json")
        stmt = (
            insert(pages)
            .values(
                tenant_id=page.tenant_id,
                site_id=page.site_id,
                page_id=page.page_id,
                payload=payload,
                enabled=page.enabled,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "site_id", "page_id"],
                set_={"payload": payload, "enabled": page.enabled},
            )
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def get(self, tenant_id: str, site_id: str, page_id: str) -> Page | None:
        stmt = select(pages.c.payload).where(
            pages.c.tenant_id == tenant_id,
            pages.c.site_id == site_id,
            pages.c.page_id == page_id,
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).first()
        return Page.model_validate(row[0]) if row else None

    def list_active(self, tenant_id: str, site_id: str) -> list[Page]:
        """Enabled pages, ordered by id so two requests never disagree."""
        stmt = (
            select(pages.c.payload)
            .where(
                pages.c.tenant_id == tenant_id,
                pages.c.site_id == site_id,
                pages.c.enabled.is_(True),
            )
            .order_by(pages.c.page_id)
        )
        with self._engine.connect() as conn:
            return [Page.model_validate(r[0]) for r in conn.execute(stmt)]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/experience/test_store.py -v && ./ops/bin/init-db.sh`
Expected: PASS, 7 passed

- [ ] **Step 5: Lint and stage**

```bash
uv run ruff check src/csearch/experience tests/experience
git add src/csearch/experience/schema.py src/csearch/experience/store.py tests/experience/test_store.py
```

Commit message when approved: `feat(experience): Postgres page store`

---

## Task 5: PageStage

**Files:**
- Modify: `src/csearch/model/context.py` — add `page_id` to `QueryInput`, after the `channel` field
- Create: `src/csearch/query/stages/page.py`
- Test: `tests/query/test_page_stage.py`

- [ ] **Step 1: Write the failing test**

Create `tests/query/test_page_stage.py`:

```python
from csearch.experience.model import Page
from csearch.model.context import QueryContext
from csearch.query.stages.page import PageStage
from tests.experience.test_repository import InMemoryPageRepository


def _ctx(page_id: str | None = "winter") -> QueryContext:
    ctx = QueryContext.new(raw="shoes", tenant_id="acme", site_id="US", locale="en-US")
    ctx.input.page_id = page_id
    return ctx


def _repo(**over) -> InMemoryPageRepository:
    base = dict(
        page_id="winter",
        tenant_id="acme",
        site_id="US",
        zones={"top": [{"type": "banner", "headline": "Winter sale"}]},
    )
    base.update(over)
    repo = InMemoryPageRepository()
    repo.put(Page(**base))
    return repo


def test_cartridges_land_in_zones_in_the_shape_present_renders():
    out = PageStage(_repo()).run(_ctx())
    item = out.output.zones["top"][0]
    assert item["style"] == "banner"
    assert item["payload"]["headline"] == "Winter sale"
    assert item["rule_id"] == "page:winter"


def test_no_page_id_means_the_stage_does_nothing():
    assert PageStage(_repo()).run(_ctx(page_id=None)).output.zones == {}


def test_missing_page_is_not_an_error():
    """A deleted page degrades to a page without cartridges, not a 500."""
    assert PageStage(InMemoryPageRepository()).run(_ctx()).output.zones == {}


def test_disabled_page_renders_nothing():
    assert PageStage(_repo(enabled=False)).run(_ctx()).output.zones == {}


def test_another_tenants_page_is_not_rendered():
    assert PageStage(_repo(tenant_id="rival")).run(_ctx()).output.zones == {}


def test_page_is_recorded_in_diagnostics():
    assert PageStage(_repo()).run(_ctx()).diag.notes["page"] == "winter"


def test_rule_content_still_appears_before_page_content():
    """Pages are the baseline; rules layer on top. A rule cartridge already in
    the zone must survive and stay first."""
    ctx = _ctx()
    ctx.output.zones["top"] = [{"rule_id": "r1", "style": "banner", "payload": {}}]
    out = PageStage(_repo()).run(ctx)
    assert [i["rule_id"] for i in out.output.zones["top"]] == ["r1", "page:winter"]


def test_zone_order_within_a_page_is_preserved():
    repo = _repo(
        zones={
            "top": [
                {"type": "banner", "headline": "first"},
                {"type": "banner", "headline": "second"},
            ]
        }
    )
    out = PageStage(repo).run(_ctx())
    assert [i["payload"]["headline"] for i in out.output.zones["top"]] == [
        "first",
        "second",
    ]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/query/test_page_stage.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'csearch.query.stages.page'`

- [ ] **Step 3: Write minimal implementation**

In `src/csearch/model/context.py`, in `class QueryInput`, immediately after `channel: str = "web"`:

```python
    # An authored page to compose into the response. Absent means "no page",
    # which is the common case: most searches are a query, not a landing page.
    page_id: str | None = None
```

Create `src/csearch/query/stages/page.py`:

```python
from csearch.experience.repository import PageRepository
from csearch.model.context import QueryContext


class PageStage:
    """Composes an authored page's cartridges into the response zones.

    Takes a PageRepository, not a concrete store, so a CMS-backed page source
    can replace Postgres without touching the pipeline (spec D2a).

    Runs BEFORE RulesStage so a page is the baseline and rules layer on top:
    both append to the same zone lists, and appending after the page is what
    lets a rule add to a page without the page erasing it.

    Writes the SAME item shape RulesStage writes -- rule_id, style, payload --
    so PresentStage renders pages with no change at all. `rule_id` carries
    `page:<id>` rather than a rule id, because a merchandiser looking at an
    unexpected banner must be able to tell whether a page or a rule placed it.
    """

    name = "page"

    def __init__(self, pages: PageRepository) -> None:
        self._pages = pages

    def run(self, ctx: QueryContext) -> QueryContext:
        if not ctx.input.page_id:
            return ctx

        page = self._pages.get(
            ctx.input.tenant_id, ctx.input.site_id, ctx.input.page_id
        )
        # A page deleted or disabled between authoring and this request degrades
        # to no cartridges. Raising would turn a merchandising mistake into a
        # failed search.
        if page is None or not page.enabled:
            return ctx

        for zone, cartridges in page.zones.items():
            for cartridge in cartridges:
                ctx.output.zones.setdefault(zone, []).append(
                    {
                        "rule_id": f"page:{page.page_id}",
                        "style": cartridge["type"],
                        "payload": cartridge,
                    }
                )
        ctx.diag.notes["page"] = page.page_id
        return ctx
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/query/test_page_stage.py -v`
Expected: PASS, 8 passed

- [ ] **Step 5: Lint and stage**

```bash
uv run ruff check src/csearch tests
git add src/csearch/model/context.py src/csearch/query/stages/page.py tests/query/test_page_stage.py
```

Commit message when approved: `feat(query): PageStage composes authored pages into zones`

---

## Task 6: Wire PageStage into the pipeline

**Files:**
- Modify: `src/csearch/api/deps.py` — `Services.__init__` and `Services.pipeline()`. Locate by symbol, not line: `deps.py` has uncommitted work in flight.
- Modify: `src/csearch/api/schemas.py` — `SearchRequest`
- Modify: `src/csearch/api/app.py` — the `search` endpoint
- Test: `tests/api/test_page_composition.py`

- [ ] **Step 1: Write the failing test**

Create `tests/api/test_page_composition.py`:

```python
import pytest
from fastapi.testclient import TestClient

from csearch.api.app import create_app
from csearch.experience.model import Page
from csearch.experience.store import PostgresPageStore

pytestmark = pytest.mark.live

HDR = {"X-Tenant-Id": "acme"}


def test_search_with_a_page_id_returns_its_cartridges_in_layout(db):
    PostgresPageStore(db).put(
        Page(
            page_id="winter",
            tenant_id="acme",
            site_id="US",
            zones={"top": [{"type": "banner", "headline": "Winter sale"}]},
        )
    )
    body = TestClient(create_app()).post(
        "/search",
        json={"q": "shoes", "site_id": "US", "locale": "en-US", "page_id": "winter"},
        headers=HDR,
    ).json()

    slots = [s for s in body["layout"] if s["slot"] == "top"]
    assert slots and slots[0]["type"] == "banner"
    assert body["diag"]["notes"]["page"] == "winter"


def test_search_without_a_page_id_is_unchanged(db):
    body = TestClient(create_app()).post(
        "/search",
        json={"q": "shoes", "site_id": "US", "locale": "en-US"},
        headers=HDR,
    ).json()
    assert [s for s in body["layout"] if s["slot"] == "top"] == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/api/test_page_composition.py -v`
Expected: FAIL — `SearchRequest` forbids the unknown field `page_id` (422), or no `top` slot appears.

- [ ] **Step 3: Write minimal implementation**

In `src/csearch/api/schemas.py`, add to `class SearchRequest`:

```python
    # An authored page to compose alongside the results. Absent means none.
    page_id: str | None = None
```

In `src/csearch/api/deps.py`, add beside the other stage imports:

```python
from csearch.experience.store import PostgresPageStore
from csearch.query.stages.page import PageStage
```

In `Services.__init__`, after `self.synonyms = SynonymStore(self.engine)`:

```python
        # Typed as its Protocol, not its class, so swapping the implementation
        # is a one-line change here and nothing else moves.
        self.pages: PageRepository = PostgresPageStore(self.engine)
```

and add the Protocol import at the top of `deps.py`:

```python
from csearch.experience.repository import PageRepository
```

In `Services.pipeline()`, insert the stage between `SynonymStage` and `RulesStage`:

```python
                SynonymStage(self.synonyms),
                # Pages before rules: a page is the baseline layout and rules
                # layer on top. Reversed, a page would append after a rule and
                # a merchandiser's override would sit below the thing it was
                # meant to override.
                PageStage(self.pages),
                RulesStage(self.rules),
```

and add a line to that method's ordering docstring, after the `synonyms` line:

```
        page     -> the baseline layout, before rules layer on top
```

In `src/csearch/api/app.py`, in `search()`, after `ctx.input.match_mode = req.match_mode`:

```python
        ctx.input.page_id = req.page_id
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/api/test_page_composition.py -v && ./ops/bin/init-db.sh`
Expected: PASS, 2 passed

- [ ] **Step 5: Run the whole suite**

Run: `uv run pytest -q && ./ops/bin/init-db.sh`
Expected: all pass. `PageStage` is additive; nothing existing should change.

- [ ] **Step 6: Lint and stage**

```bash
uv run ruff check src/csearch tests
git add src/csearch/api/deps.py src/csearch/api/schemas.py src/csearch/api/app.py tests/api/test_page_composition.py
```

Commit message when approved: `feat(api): compose authored pages into search responses`

---

## Task 7: Validate rule `content` effects against the registry

**Files:**
- Modify: `src/csearch/api/app.py` — the `put_rule` endpoint (find by symbol; around line 144)
- Test: `tests/api/test_rule_cartridge_validation.py`

This is where typed cartridges earn their keep: today `Effect.payload` is `dict[str, Any]`, so a rule can store a banner with no headline and it fails in front of a shopper.

- [ ] **Step 1: Write the failing test**

Create `tests/api/test_rule_cartridge_validation.py`:

```python
import pytest
from fastapi.testclient import TestClient

from csearch.api.app import create_app

pytestmark = pytest.mark.live

HDR = {"X-Tenant-Id": "acme"}


def _rule(payload: dict) -> dict:
    return {
        "conditions": [{"kind": "query_is", "value": "shoes"}],
        "effects": [
            {"kind": "content", "zone": "top", "style": "banner", "payload": payload}
        ],
    }


def test_valid_cartridge_is_accepted(db):
    r = TestClient(create_app()).put(
        "/rules/promo", json=_rule({"type": "banner", "headline": "Winter sale"}), headers=HDR
    )
    assert r.status_code == 204


def test_unknown_cartridge_type_is_rejected_at_write_time(db):
    r = TestClient(create_app()).put(
        "/rules/promo", json=_rule({"type": "bannner", "headline": "x"}), headers=HDR
    )
    assert r.status_code == 422
    assert "bannner" in r.text


def test_malformed_known_cartridge_is_rejected(db):
    r = TestClient(create_app()).put(
        "/rules/promo", json=_rule({"type": "banner", "headline": ""}), headers=HDR
    )
    assert r.status_code == 422


def test_non_content_effects_are_untouched(db):
    """A pin has no cartridge and must not start failing because this exists."""
    r = TestClient(create_app()).put(
        "/rules/pin",
        json={
            "conditions": [{"kind": "query_is", "value": "shoes"}],
            "effects": [{"kind": "pin", "doc_ids": ["acme!US!S1"]}],
        },
        headers=HDR,
    )
    assert r.status_code == 204
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/api/test_rule_cartridge_validation.py -v`
Expected: FAIL — the two rejection tests return 204 instead of 422.

- [ ] **Step 3: Write minimal implementation**

In `src/csearch/api/app.py`, add the import:

```python
from csearch.experience.registry import default_registry
```

In `put_rule`, before the `services().rules.put(...)` call:

```python
        for effect in req.effects:
            if effect.kind != "content":
                continue
            try:
                default_registry().validate(effect.payload)
            except Exception as exc:
                # 422, not 500: the merchandiser's input is what is wrong, and
                # the message names the cartridge type they got wrong.
                raise HTTPException(status_code=422, detail=str(exc)) from exc
```

Extend `put_rule`'s docstring with:

```
        Content effects additionally validate their payload against the cartridge
        registry. Effect's own validator only checks that a zone and a payload are
        present; it cannot know whether the payload renders.
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/api/test_rule_cartridge_validation.py -v && ./ops/bin/init-db.sh`
Expected: PASS, 4 passed

- [ ] **Step 5: Lint and stage**

```bash
uv run ruff check src/csearch tests
git add src/csearch/api/app.py tests/api/test_rule_cartridge_validation.py
```

Commit message when approved: `feat(api): validate content-effect cartridges at write time`

---

## Task 8: Page CRUD endpoints

**Files:**
- Modify: `src/csearch/api/schemas.py` — add `PageRequest`
- Modify: `src/csearch/api/app.py` — add endpoints
- Test: `tests/api/test_page_endpoints.py`

- [ ] **Step 1: Write the failing test**

Create `tests/api/test_page_endpoints.py`:

```python
import pytest
from fastapi.testclient import TestClient

from csearch.api.app import create_app

pytestmark = pytest.mark.live

HDR = {"X-Tenant-Id": "acme"}


def _body(headline: str = "Winter sale") -> dict:
    return {"site_id": "US", "zones": {"top": [{"type": "banner", "headline": headline}]}}


def test_put_then_get_round_trips(db):
    client = TestClient(create_app())
    assert client.put("/pages/winter", json=_body(), headers=HDR).status_code == 204
    got = client.get("/pages/winter?site_id=US", headers=HDR).json()
    assert got["zones"]["top"][0]["headline"] == "Winter sale"


def test_get_missing_page_is_404(db):
    assert TestClient(create_app()).get("/pages/nope?site_id=US", headers=HDR).status_code == 404


def test_unknown_cartridge_type_is_422_and_names_the_zone(db):
    bad = {"site_id": "US", "zones": {"top": [{"type": "bannner", "headline": "x"}]}}
    r = TestClient(create_app()).put("/pages/winter", json=bad, headers=HDR)
    assert r.status_code == 422
    assert "top" in r.text


def test_malformed_known_cartridge_is_422(db):
    bad = {"site_id": "US", "zones": {"top": [{"type": "banner", "headline": ""}]}}
    assert TestClient(create_app()).put("/pages/winter", json=bad, headers=HDR).status_code == 422


def test_tenant_header_is_required(db):
    assert TestClient(create_app()).put("/pages/winter", json=_body()).status_code == 400


def test_list_is_scoped_to_the_header_tenant(db):
    client = TestClient(create_app())
    client.put("/pages/winter", json=_body(), headers=HDR)
    assert client.get("/pages?site_id=US", headers={"X-Tenant-Id": "rival"}).json() == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/api/test_page_endpoints.py -v`
Expected: FAIL, 404 or 405 — the routes do not exist.

- [ ] **Step 3: Write minimal implementation**

In `src/csearch/api/schemas.py`:

```python
class PageRequest(BaseModel):
    """An authored page. `page_id` comes from the path and `tenant_id` from the
    header, so both are absent here on purpose -- the same convention as
    RuleRequest."""

    model_config = {"extra": "forbid"}

    site_id: str
    zones: dict[str, list[dict]] = Field(default_factory=dict)
    enabled: bool = True
```

In `src/csearch/api/app.py`, add imports:

```python
from csearch.api.schemas import PageRequest
from csearch.experience.model import Page
from csearch.experience.registry import default_registry, validate_page
```

(`default_registry` is already imported by Task 7; do not import it twice.)

Add after the rules endpoints:

```python
    @app.put("/pages/{page_id}", status_code=204)
    def put_page(
        page_id: str, req: PageRequest, tenant_id: Annotated[str, Depends(tenant)]
    ) -> None:
        """Validation happens HERE, at write time, for the same reason as rules:
        an unrenderable cartridge stored now would fail on a shopper's request
        with no clue which page caused it."""
        page = Page(page_id=page_id, tenant_id=tenant_id, **req.model_dump())
        try:
            validate_page(page, default_registry())
        except Exception as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        services().pages.put(page)

    @app.get("/pages/{page_id}")
    def get_page(
        page_id: str, site_id: str, tenant_id: Annotated[str, Depends(tenant)]
    ) -> dict:
        page = services().pages.get(tenant_id, site_id, page_id)
        if page is None:
            raise HTTPException(status_code=404, detail=f"no page {page_id!r}")
        return page.model_dump()

    @app.get("/pages")
    def list_pages(site_id: str, tenant_id: Annotated[str, Depends(tenant)]) -> list[dict]:
        return [p.model_dump() for p in services().pages.list_active(tenant_id, site_id)]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/api/test_page_endpoints.py -v && ./ops/bin/init-db.sh`
Expected: PASS, 6 passed

- [ ] **Step 5: Lint and stage**

```bash
uv run ruff check src/csearch tests
git add src/csearch/api/schemas.py src/csearch/api/app.py tests/api/test_page_endpoints.py
```

Commit message when approved: `feat(api): page CRUD endpoints`

---

## Task 9: Enforce the `experience` module boundary

**Files:**
- Modify: `tests/test_layering.py` — the `FORBIDDEN` and `EXEMPT` literals near the top

`CLAUDE.md`: "Adding a module means adding it to `FORBIDDEN`." Without this the boundary is a diagram.

- [ ] **Step 1: Add the boundary**

In `tests/test_layering.py`, add to `FORBIDDEN`:

```python
    # experience/ is cartridge and page DATA plus its registry. It must not
    # reach the engine, the pipeline or the rule engine. Only its store and
    # table may speak SQL -- the same arrangement as rules/, and for the same
    # reason: "the page model knows nothing about storage" has to be a checked
    # statement rather than a hope.
    "experience": (
        "csearch.index",
        "csearch.query",
        "csearch.rules",
        "csearch.fragments",
        "httpx",
        "sqlalchemy",
    ),
```

and to `EXEMPT`:

```python
    ("experience/store.py", "sqlalchemy"),
    ("experience/schema.py", "sqlalchemy"),
    ("experience/schema.py", "csearch.fragments"),
```

- [ ] **Step 2: Run test to verify it passes**

Run: `uv run pytest tests/test_layering.py -v`
Expected: PASS. If it FAILS it names a real violation from Tasks 1–8 — fix the import, do not widen `EXEMPT`.

- [ ] **Step 3: Verify the test can still fail**

Temporarily add `import httpx` at the top of `src/csearch/experience/model.py`, then:

Run: `uv run pytest tests/test_layering.py -v`
Expected: FAIL, naming `experience/model.py` and `httpx`.

Remove the import, re-run, expect PASS. A layering test that cannot fail is CLAUDE.md trap #9.

- [ ] **Step 4: Lint and stage**

```bash
uv run ruff check src/csearch tests
git add tests/test_layering.py
```

Commit message when approved: `test: enforce the experience module boundary`

---

## Task 10: Full verification

- [ ] **Step 1: Run everything**

```bash
./ops/bin/init-db.sh
uv run pytest -q
uv run ruff check .
./ops/bin/init-db.sh
```

Expected: all tests pass (the pre-existing count plus 45 new), ruff clean.

- [ ] **Step 2: Prove the modularity claim, not just the feature**

Create `/tmp/plug_check.py` and run it — this is the "integrate something else tomorrow" requirement, actually exercised:

```python
import sys
sys.path.insert(0, "src")
from pydantic import BaseModel
from csearch.experience.model import Page
from csearch.experience.registry import CartridgeRegistry, validate_page
from csearch.experience.repository import PageRepository


class VideoCartridge(BaseModel):
    type: str = "video"
    url: str


registry = CartridgeRegistry()
registry.register("video", VideoCartridge)
page = Page(
    page_id="p", tenant_id="acme", site_id="US",
    zones={"top": [{"type": "video", "url": "/v.mp4"}]},
)
validate_page(page, registry)
print("new cartridge type accepted with NO core edit:", registry.names())


class MyStore:
    def put(self, page): ...
    def get(self, t, s, p): return None
    def list_active(self, t, s): return []


print("alternative store satisfies PageRepository:", isinstance(MyStore(), PageRepository))
```

Run: `cd ~/Documents/projects/saral-search && .venv/bin/python /tmp/plug_check.py`
Expected:
```
new cartridge type accepted with NO core edit: ['video']
alternative store satisfies PageRepository: True
```

- [ ] **Step 3: Prove the feature end to end**

```bash
uv run uvicorn csearch.api.app:app --port 8080 &
sleep 3
curl -sX PUT localhost:8080/pages/winter -H 'X-Tenant-Id: acme' -H 'Content-Type: application/json' \
  -d '{"site_id":"US","zones":{"top":[{"type":"banner","headline":"Winter sale"}]}}' -w '%{http_code}\n'
curl -sX POST localhost:8080/search -H 'X-Tenant-Id: acme' -H 'Content-Type: application/json' \
  -d '{"q":"shoes","site_id":"US","locale":"en-US","page_id":"winter"}' | python3 -m json.tool | head -30
```

Expected: `204` from the PUT; the search response carries a `layout` entry with `"slot": "top"`, `"type": "banner"`, and `diag.notes.page == "winter"`.

- [ ] **Step 4: Prove write-time rejection**

```bash
curl -sX PUT localhost:8080/pages/broken -H 'X-Tenant-Id: acme' -H 'Content-Type: application/json' \
  -d '{"site_id":"US","zones":{"top":[{"type":"bannner","headline":"x"}]}}' -w '\n%{http_code}\n'
```

Expected: `422`, naming zone `top`, item `0`, and the known cartridge types. This is the point of the phase — the failure lands on the author, not the shopper.

- [ ] **Step 5: Stop and report**

```bash
kill %1
```

Report the test count, both curl outputs, the plug-check output, and the staged diff. **Do not commit until Ajay asks.**

---

## Self-review notes

Spec coverage:

| Spec requirement | Task |
|---|---|
| §4.1 `experience/` module, pure data | 1 |
| §4.1 boundary enforced in `test_layering.py` | 9 |
| §4.3 cartridges typed, validated at author time | 1, 2, 7, 8 |
| §4.3 page model | 1, 4 |
| §1 reuse the existing zone/`layout[]` runtime | 5 (writes the shape `PresentStage` already renders) |
| §3 D2a every seam is a Protocol | 2 (`CartridgeRegistry`), 3 (`PageRepository`), 6 (typed as the Protocol at the composition root) |
| §3 D3 CMS owns content, saral-search owns placement | 5, 8 |

**Not in this phase**, per spec §5: preview and draft state (2), event capture (3), Wagtail and `ContentSource` (4). Cartridge payloads are authored inline here; phase 4 replaces the inline payload with a `content_id` reference. That migration must not be pre-empted — the reference format depends on decisions phase 4 has not made.

**Known gap, stated rather than hidden:** `Page.zones` accepts any zone name. `PresentStage` renders unknown zones after the known ones rather than dropping them, so an invented zone appears but unstyled. Constraining names would need `experience/` to import from `query/`, which Task 9 forbids. The clean fix is a shared zone vocabulary in `model/`; not worth doing until a second consumer needs it.
