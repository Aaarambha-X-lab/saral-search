# Merchandiser Workbench (Wagtail) Implementation Plan

> **For agentic workers:** execute INLINE (Ajay's standing rule: no subagents). Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build S1 Inspector, S2 Trigger Tree and S3/S4 Page Editor as Wagtail admin screens
mounted inside the existing FastAPI process.

**Architecture:** Django + Wagtail 7.4.2 mounted as an ASGI sub-app at `/workbench/`. Wagtail is an
admin shell only — `Page` and every cartridge stay pydantic in `csearch/experience/`, and S4's forms
are generated from `model_json_schema()`. One systemd unit, one port.

**Tech Stack:** FastAPI/Starlette 1.6.0 · Django 5.2 · Wagtail 7.4.2 · SQLAlchemy 2 · pydantic 2 ·
pytest-django

**Spec:** `docs/superpowers/specs/2026-08-13-workbench-wagtail-integration.md`

---

## Commit policy for this plan

🔴 **No commits until every phase is green.** Ajay chose one commit at the end. Where a normal plan
would say "commit", these tasks say **checkpoint** — run the suite, confirm green, move on. The
accepted cost is that there are no recovery points; therefore **no destructive git command
(`reset`, `checkout --`, `clean`, `stash drop`) may be run at any point during this plan.**

## Decisions taken unattended

Recorded here as they happen, per Ajay's instruction to decide-document-continue rather than stop.

*(none yet)*

---

## File structure

| File | Responsibility |
|---|---|
| `src/csearch/experience/service.py` | **NEW.** `PageService.save()` — the single validated write path |
| `src/csearch/experience/store.py` | +`list_all()`, +`delete()` |
| `src/csearch/experience/repository.py` | protocol gains the two methods |
| `src/csearch/experience/resolver.py` | `Resolution.considered` becomes typed verdicts |
| `src/csearch/experience/templates.py` | **NEW.** `PageTemplate` + `TemplateRegistry` (Phase 3a) |
| `src/csearch/workbench/settings.py` | **NEW.** Django settings; DSN parsed from `CSEARCH_DSN` |
| `src/csearch/workbench/asgi.py` `urls.py` `apps.py` | **NEW.** Django wiring |
| `src/csearch/workbench/models.py` | **NEW.** `WorkbenchProfile` — the only Django model we own |
| `src/csearch/workbench/context.py` | **NEW.** `tenant_of()`, `WorkbenchContext`, access mixin |
| `src/csearch/workbench/services.py` | **NEW.** the ONE bridge to `csearch` |
| `src/csearch/workbench/forms.py` | **NEW.** pydantic → Django form |
| `src/csearch/workbench/tree.py` | **NEW.** pure tree builder (no Django, no I/O) |
| `src/csearch/workbench/views/` | **NEW.** `inspector.py` `tree.py` `editor.py` |
| `src/csearch/api/app.py` | mount Django + static; `put_page` delegates to `PageService` |
| `manage.py` | **NEW.** repo root |
| `tests/workbench/` | **NEW.** view + form + tree tests |

---

# PHASE 0 — the single write path

Nothing may be built on the current write path. See spec D4.

### Task 0.1: `PageService.save()` — validate-then-put in ONE place

**Files:**
- Create: `src/csearch/experience/service.py`
- Modify: `src/csearch/api/app.py` (`put_page`)
- Test: `tests/experience/test_page_service.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest

from csearch.experience.model import Page
from csearch.experience.registry import default_registry
from csearch.experience.service import PageService
from csearch.experience.trigger import PageTrigger
from tests.conftest import InMemoryPageRepository


def _page(zones):
    return Page(
        tenant_id="acme", site_id="US",
        trigger=PageTrigger(page_type="category", nav_state=("mens",)),
        zones=zones,
    )


def test_save_writes_a_valid_page():
    repo = InMemoryPageRepository()
    PageService(repo, default_registry()).save(
        _page({"main": [{"type": "banner", "headline": "Sale"}]})
    )
    got = repo.get_by_trigger("acme", "US", PageTrigger(page_type="category", nav_state=("mens",)))
    assert got is not None


def test_save_REFUSES_an_unknown_cartridge_and_writes_nothing():
    """The whole point: an invalid page must not reach the store.

    Asserting the store is still empty is what makes this a real test -- a
    version that only asserted the raise would pass even if save() validated
    AFTER writing.
    """
    repo = InMemoryPageRepository()
    with pytest.raises(ValueError):
        PageService(repo, default_registry()).save(
            _page({"main": [{"type": "no_such_widget"}]})
        )
    assert repo.get_by_trigger(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens",))
    ) is None


def test_save_REFUSES_a_boost_of_factor_one():
    """A no-op that looks configured. The model refuses it; this proves the
    service surfaces that rather than swallowing it."""
    repo = InMemoryPageRepository()
    with pytest.raises(ValueError):
        PageService(repo, default_registry()).save(
            _page({"main": [{"type": "boost_bury", "field": "brand",
                             "value": "acme", "factor": 1.0}]})
        )
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/experience/test_page_service.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'csearch.experience.service'`

- [ ] **Step 3: Write minimal implementation**

```python
from csearch.experience.model import Page
from csearch.experience.registry import CartridgeRegistry, validate_page
from csearch.experience.repository import PageRepository


class PageService:
    """The ONE way a page is written.

    validate_page used to be called in api/app.py, at the API boundary. That was
    correct for exactly as long as the API was the only writer; the workbench is
    the second one, and a Wagtail view calling store.put() directly would have
    stored an unrenderable page that failed later on a shopper's request with no
    clue which page caused it.

    This is trap #8 in CLAUDE.md in a new costume -- the tenant filter that lived
    in one code path and not the other. Validation at *an* entry point is correct
    only until a second entry point exists.

    Validation happens BEFORE the write, never after: a store that has already
    been written to cannot be un-written by raising.
    """

    def __init__(self, pages: PageRepository, registry: CartridgeRegistry) -> None:
        self._pages = pages
        self._registry = registry

    def save(self, page: Page) -> Page:
        validate_page(page, self._registry)
        self._pages.put(page)
        return page
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/experience/test_page_service.py -v`
Expected: 3 passed

- [ ] **Step 5: Route the API through it**

In `src/csearch/api/app.py`, replace the body of `put_page` after the `Page(...)` construction:

```python
        try:
            services().page_service().save(page)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
```

and delete the now-duplicated `validate_page` call and its import if unused.

In `src/csearch/api/deps.py`, add to `Services`:

```python
    def page_service(self) -> PageService:
        return PageService(self.pages, default_registry())
```

- [ ] **Step 6: Run the API page tests**

Run: `uv run pytest tests/api -v -k page`
Expected: PASS — the 422 behaviour is unchanged, which is the point.

- [ ] **Step 7: Checkpoint** — `uv run pytest` green, `uv run ruff check .` clean. Do NOT commit.

---

### Task 0.2: the store learns to list drafts and to delete

**Files:**
- Modify: `src/csearch/experience/store.py`, `src/csearch/experience/repository.py`
- Modify: `tests/conftest.py` (`InMemoryPageRepository`)
- Test: `tests/experience/test_page_store.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest

from csearch.experience.model import Page, PageStatus
from csearch.experience.schema import pages as pages_table  # noqa: F401 -- registers the table
from csearch.experience.store import PostgresPageStore
from csearch.experience.trigger import PageTrigger

pytestmark = pytest.mark.live


def _p(nav, status):
    return Page(tenant_id="acme", site_id="US",
                trigger=PageTrigger(page_type="category", nav_state=nav),
                status=status)


def test_list_all_includes_drafts_but_list_active_does_not(db):
    """S2's tree exists to show the 'never published' badge, so it needs drafts.

    Both assertions matter. If list_active started returning drafts the query
    pipeline would serve them to SHOPPERS -- so this test pins that it did not
    widen, not merely that list_all works.
    """
    store = PostgresPageStore(db)
    store.put(_p(("mens",), PageStatus.ACTIVE))
    store.put(_p(("mens", "shoes"), PageStatus.DRAFT))

    assert {p.trigger.nav_state for p in store.list_all("acme", "US")} == {
        ("mens",), ("mens", "shoes")}
    assert {p.trigger.nav_state for p in store.list_active("acme", "US")} == {("mens",)}


def test_list_all_is_tenant_scoped(db):
    """Trap #8: the tenant filter is a security boundary and the tenancy tests
    once covered rules but not products."""
    store = PostgresPageStore(db)
    store.put(_p(("mens",), PageStatus.ACTIVE))
    store.put(Page(tenant_id="globex", site_id="US",
                   trigger=PageTrigger(page_type="category", nav_state=("womens",))))
    assert [p.trigger.nav_state for p in store.list_all("globex", "US")] == [("womens",)]


def test_delete_removes_the_page(db):
    store = PostgresPageStore(db)
    t = PageTrigger(page_type="category", nav_state=("mens",))
    store.put(_p(("mens",), PageStatus.ACTIVE))
    store.delete("acme", "US", t)
    assert store.get_by_trigger("acme", "US", t) is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/experience/test_page_store.py -v`
Expected: FAIL — `AttributeError: 'PostgresPageStore' object has no attribute 'list_all'`

- [ ] **Step 3: Implement on `PostgresPageStore`**

```python
    def list_all(self, tenant_id: str, site_id: str) -> list[Page]:
        """EVERY page, whatever its status. For the workbench only.

        Deliberately separate from list_active rather than a flag on it: the
        query pipeline calls list_active, and a pipeline that started seeing
        drafts would serve unpublished pages to shoppers.
        """
        stmt = (
            select(pages.c.payload)
            .where(pages.c.tenant_id == tenant_id, pages.c.site_id == site_id)
            .order_by(pages.c.trigger_key)
        )
        with self._engine.connect() as conn:
            return [Page.model_validate(r[0]) for r in conn.execute(stmt)]

    def delete(self, tenant_id: str, site_id: str, trigger: PageTrigger) -> None:
        stmt = pages.delete().where(
            pages.c.tenant_id == tenant_id,
            pages.c.site_id == site_id,
            pages.c.trigger_key == trigger.key(),
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)
```

Add `delete` to the imports from sqlalchemy only if needed (`pages.delete()` is a Table method, so
no new import).

- [ ] **Step 4: Add both to the `PageRepository` protocol and to `InMemoryPageRepository`**

`repository.py` gains the two signatures. `InMemoryPageRepository` in `tests/conftest.py` gains:

```python
    def list_all(self, tenant_id, site_id):
        return [p for (t, s, _), p in self._pages.items() if t == tenant_id and s == site_id]

    def delete(self, tenant_id, site_id, trigger):
        self._pages.pop((tenant_id, site_id, trigger.key()), None)
```

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/experience -v`
Expected: PASS

- [ ] **Step 6: Checkpoint** — `uv run pytest && uv run ruff check .`, then `./ops/bin/init-db.sh`.

🔴 **`init-db.sh` after every test run** — the `db` fixture drops the schema at teardown.

---

# PHASE 1 — templates (Phase 3a)

### Task 1.1: `experience/templates.py`

**Files:**
- Create: `src/csearch/experience/templates.py`
- Test: `tests/experience/test_templates.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest

from csearch.experience.registry import default_registry
from csearch.experience.templates import (
    PageTemplate, TemplateRegistry, UnknownTemplateError, default_templates,
)


def test_every_allowed_widget_is_a_registered_cartridge():
    """The assertion that makes a typo an ImportError rather than a silently
    empty palette -- the failure a merchandiser cannot diagnose and will not
    report."""
    known = set(default_registry().names())
    for tpl in default_templates().all():
        for zone, allowed in tpl.allowed.items():
            assert set(allowed) <= known, f"{tpl.page_type}/{zone} names unknown widgets"


def test_every_allowed_key_is_a_declared_zone():
    for tpl in default_templates().all():
        assert set(tpl.allowed) <= set(tpl.zones)


def test_allows_answers_per_zone():
    tpl = default_templates().get("category")
    assert "banner" in tpl.allows("header")
    assert "banner" not in tpl.allows("main")
    assert tpl.allows("no_such_zone") == []


def test_unknown_page_type_raises_rather_than_returning_none():
    """Returning None would surface as an AttributeError three frames away."""
    with pytest.raises(UnknownTemplateError):
        default_templates().get("no_such_type")


def test_registry_is_an_instance_so_a_test_cannot_poison_production():
    r = TemplateRegistry()
    r.register(PageTemplate(page_type="search", zones=["main"], allowed={"main": []}))
    assert "search" in r.names()
    assert r is not default_templates()
```

- [ ] **Step 2: Run to verify it fails**

Run: `uv run pytest tests/experience/test_templates.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement**

```python
from pydantic import BaseModel, Field, model_validator

from csearch.experience.registry import default_registry
from csearch.experience.trigger import PageType


class UnknownTemplateError(KeyError):
    """No template for a page_type. A distinct type so the workbench can render
    'this page_type has no template' instead of an AttributeError on None."""


class DuplicateTemplateError(ValueError):
    """A page_type was registered twice."""


class PageTemplate(BaseModel):
    """The baseplate: which zones exist on a page_type, and what may go in each.

    `zones` is ORDERED, and that order is the AUTHORING order -- what S3 shows
    top to bottom. It is not render order, which stays _ZONE_ORDER in
    PresentStage. Two orders, one the merchandiser's and one the shopper's;
    conflating them would silently reorder live pages.
    """

    model_config = {"frozen": True}

    page_type: PageType
    zones: list[str] = Field(min_length=1)
    allowed: dict[str, list[str]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check(self) -> "PageTemplate":
        unknown_zones = set(self.allowed) - set(self.zones)
        if unknown_zones:
            raise ValueError(f"allowed names undeclared zones: {sorted(unknown_zones)}")
        known = set(default_registry().names())
        for zone, widgets in self.allowed.items():
            bad = set(widgets) - known
            if bad:
                raise ValueError(
                    f"zone {zone!r} allows unregistered widget(s) {sorted(bad)}; "
                    f"known: {', '.join(sorted(known))}"
                )
        return self

    def allows(self, zone: str) -> list[str]:
        """What the palette may offer in this zone. Unknown zone -> nothing,
        because an unknown zone is not an error the merchandiser can act on."""
        return list(self.allowed.get(zone, ()))


class TemplateRegistry:
    """An instance, not a module dict -- the same two reasons as
    CartridgeRegistry: a test that registers a template must not change
    production behaviour process-wide, and per-tenant templates must stay
    possible without a redesign."""

    def __init__(self) -> None:
        self._templates: dict[str, PageTemplate] = {}

    def register(self, template: PageTemplate) -> None:
        if template.page_type in self._templates:
            raise DuplicateTemplateError(
                f"template for {template.page_type!r} is already registered"
            )
        self._templates[template.page_type] = template

    def get(self, page_type: str) -> PageTemplate:
        try:
            return self._templates[page_type]
        except KeyError:
            raise UnknownTemplateError(
                f"no template for page_type {page_type!r}; known: {', '.join(self.names())}"
            ) from None

    def names(self) -> list[str]:
        return sorted(self._templates)

    def all(self) -> list[PageTemplate]:
        return [self._templates[n] for n in self.names()]


_RESULTS = ["pinned_products", "boost_bury", "product_carousel"]

def _build_default() -> TemplateRegistry:
    r = TemplateRegistry()
    r.register(PageTemplate(
        page_type="category",
        zones=["header", "left_nav", "main", "rail", "footer"],
        allowed={"header": ["banner"], "left_nav": [], "main": _RESULTS,
                 "rail": ["banner", "product_carousel"], "footer": ["rich_text"]}))
    r.register(PageTemplate(
        page_type="search",
        zones=["header", "left_nav", "main", "rail", "footer"],
        allowed={"header": ["banner"], "left_nav": [], "main": _RESULTS,
                 "rail": ["banner", "product_carousel"], "footer": ["rich_text"]}))
    r.register(PageTemplate(
        page_type="plp",
        zones=["header", "main", "footer"],
        allowed={"header": ["banner"], "main": _RESULTS, "footer": ["rich_text"]}))
    r.register(PageTemplate(
        page_type="pdp",
        zones=["header", "main", "rail"],
        allowed={"header": ["banner"], "main": ["rich_text"],
                 "rail": ["product_carousel"]}))
    r.register(PageTemplate(
        page_type="typeahead",
        zones=["main"],
        allowed={"main": ["product_carousel"]}))
    return r


_DEFAULT = _build_default()


def default_templates() -> TemplateRegistry:
    """A function, not a bare attribute, so callers cannot rebind it."""
    return _DEFAULT
```

- [ ] **Step 4: Run tests** — `uv run pytest tests/experience/test_templates.py -v` → PASS
- [ ] **Step 5: Checkpoint** — full suite + ruff, then `./ops/bin/init-db.sh`.

---

# PHASE 2 — Django + Wagtail mounted

### Task 2.1: dependencies

- [ ] **Step 1:** add to `pyproject.toml` `dependencies`:

```toml
    "django>=5.2,<6.1",
    "wagtail>=7.4,<8",
```

🔴 Django 6.1 exists but **Wagtail 7.4.2 does not claim it** (classifiers: Django 5.2, 6.0).

and to `[dependency-groups] dev`:

```toml
    "pytest-django>=4.9",
```

- [ ] **Step 2:** `uv sync` — expect wagtail 7.4.x, django 5.2.x resolved.
- [ ] **Step 3:** `uv run python -c "import wagtail, django; print(wagtail.__version__, django.get_version())"`

### Task 2.2: Django settings, parsing the existing DSN

**Files:** Create `src/csearch/workbench/__init__.py`, `settings.py`, `apps.py`, `urls.py`,
`asgi.py`, `manage.py`

- [ ] **Step 1: `settings.py`**

```python
"""Django settings for the merchandiser workbench.

The workbench is an ADMIN SHELL (spec D2): Django's ORM owns its own auth,
session and Wagtail tables plus WorkbenchProfile, and NOTHING else. Pages,
triggers and cartridges stay pydantic in csearch.experience.

The database is the SAME database csearch uses, deliberately: a workbench that
wrote pages to a different database than the API reads from is the silo this
project keeps paying for.
"""
import os
from pathlib import Path
from urllib.parse import unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent

# CSEARCH_DSN is a SQLAlchemy URL ("postgresql+psycopg://..."); Django wants its
# parts. Parsed rather than duplicated in a second env var, so the two halves of
# one process can never point at different databases.
def _db_from_dsn(dsn: str) -> dict:
    u = urlparse(dsn.replace("+psycopg", "").replace("+psycopg2", ""))
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": (u.path or "/").lstrip("/") or "csearch_test",
        "USER": unquote(u.username or ""),
        "PASSWORD": unquote(u.password or ""),
        "HOST": u.hostname or "localhost",
        "PORT": str(u.port or ""),
        # pytest-django would otherwise create test_csearch_test while csearch's
        # own `db` fixture works in csearch_test, putting auth_user and pages in
        # DIFFERENT databases -- surfacing as a missing relation, not as a
        # configuration mistake. Safe because tests/conftest.py drops only tables
        # on csearch's own MetaData, and Django's are not on it.
        "TEST": {"NAME": (u.path or "/").lstrip("/") or "csearch_test"},
    }

DATABASES = {"default": _db_from_dsn(
    os.environ.get("CSEARCH_DSN", "postgresql+psycopg://localhost/csearch_test"))}

SECRET_KEY = os.environ.get("WORKBENCH_SECRET_KEY", "dev-only-not-for-production")
DEBUG = os.environ.get("WORKBENCH_DEBUG", "0") == "1"
ALLOWED_HOSTS = ["*"]   # the mount is reached through Apache; host checking is its job

INSTALLED_APPS = [
    "csearch.workbench",
    "wagtail.contrib.forms", "wagtail.contrib.redirects", "wagtail.embeds",
    "wagtail.sites", "wagtail.users", "wagtail.snippets", "wagtail.documents",
    "wagtail.images", "wagtail.search", "wagtail.admin", "wagtail",
    "modelcluster", "taggit",
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
]

MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "wagtail.contrib.redirects.middleware.RedirectMiddleware",
]

ROOT_URLCONF = "csearch.workbench.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]

# NOT FORCE_SCRIPT_NAME. Starlette's Mount sets root_path="/workbench" and
# Django's ASGIHandler reads it as the script prefix (asgi.py:34-36, :178), so
# reverse() already emits /workbench/... . Setting FORCE_SCRIPT_NAME would
# OVERRIDE root_path and break the mount if the prefix ever moves.
STATIC_URL = "/workbench/static/"
STATIC_ROOT = BASE_DIR / "_static"
STATICFILES_DIRS = [BASE_DIR / "static"]

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

WAGTAIL_SITE_NAME = "saral-search workbench"
WAGTAILADMIN_BASE_URL = os.environ.get("WORKBENCH_BASE_URL", "http://localhost:8097/workbench")
WAGTAILSEARCH_BACKENDS = {"default": {"BACKEND": "wagtail.search.backends.database"}}
WAGTAILDOCS_EXTENSIONS = ["pdf", "csv", "txt"]
LOGIN_URL = "wagtailadmin_login"
```

- [ ] **Step 2: `apps.py`**

```python
from django.apps import AppConfig


class WorkbenchConfig(AppConfig):
    name = "csearch.workbench"
    label = "workbench"
    verbose_name = "Merchandiser workbench"
```

- [ ] **Step 3: `urls.py`**

```python
from django.urls import include, path
from wagtail import urls as wagtail_urls
from wagtail.admin import urls as wagtailadmin_urls

from csearch.workbench.views import editor, inspector, tree

urlpatterns = [
    path("", inspector.home, name="workbench_home"),
    path("inspector/", inspector.inspector, name="workbench_inspector"),
    path("tree/", tree.tree, name="workbench_tree"),
    path("editor/", editor.editor, name="workbench_editor"),
    path("editor/save/", editor.save, name="workbench_editor_save"),
    path("picker/", editor.picker, name="workbench_picker"),
    path("admin/", include(wagtailadmin_urls)),
    path("pages/", include(wagtail_urls)),
]
```

- [ ] **Step 4: `asgi.py`**

```python
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "csearch.workbench.settings")

from django.core.asgi import get_asgi_application  # noqa: E402

application = get_asgi_application()
```

- [ ] **Step 5: `manage.py`** at repo root

```python
#!/usr/bin/env python
import os
import sys

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "csearch.workbench.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)
```

### Task 2.3: `WorkbenchProfile` and `tenant_of`

**Files:** Create `models.py`, `context.py`; Test: `tests/workbench/test_context.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest
from django.contrib.auth.models import User

from csearch.workbench.context import NoProfileError, tenant_of
from csearch.workbench.models import WorkbenchProfile

pytestmark = pytest.mark.django_db


class _Req:
    def __init__(self, user):
        self.user = user
        self.GET = {}


def test_tenant_comes_from_the_session_not_the_request():
    """The whole security argument for the profile model. A request that ASKS
    for another tenant must be ignored, not honoured."""
    u = User.objects.create_user("m")
    WorkbenchProfile.objects.create(user=u, tenant="acme", sites=["US"])
    req = _Req(u)
    req.GET = {"tenant": "globex"}          # attacker-supplied
    assert tenant_of(req) == "acme"


def test_a_user_without_a_profile_is_refused_not_defaulted():
    """A default tenant would be the spoofable-tenancy hole with extra steps."""
    u = User.objects.create_user("nobody")
    with pytest.raises(NoProfileError):
        tenant_of(_Req(u))
```

- [ ] **Step 2:** Run → FAIL (`ModuleNotFoundError: csearch.workbench.models`)

- [ ] **Step 3: `models.py`**

```python
from django.contrib.auth.models import User
from django.db import models


class WorkbenchProfile(models.Model):
    """Binds a Wagtail login to exactly one tenant.

    The ONLY Django model this project owns (spec D2). It exists because
    X-Tenant-Id is a placeholder anyone who can set a header can forge; a
    session-derived tenant is the first thing in this repo that is not spoofable.

    One tenant per user, deliberately. A merchandiser who needs two tenants gets
    two logins until there is a reason for more machinery.
    """

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="workbench")
    tenant = models.CharField(max_length=64)
    sites = models.JSONField(default=list, help_text='e.g. ["US", "MX"]')

    def __str__(self) -> str:
        return f"{self.user} -> {self.tenant}"
```

- [ ] **Step 4: `context.py`**

```python
from dataclasses import dataclass
from datetime import UTC, datetime

from django.core.exceptions import PermissionDenied

from csearch.workbench.models import WorkbenchProfile


class NoProfileError(PermissionDenied):
    """A logged-in user with no tenant binding. 403, never a default tenant."""


def profile_of(request) -> WorkbenchProfile:
    try:
        return request.user.workbench
    except (AttributeError, WorkbenchProfile.DoesNotExist):
        raise NoProfileError(
            "this login has no workbench profile; an administrator must bind it to a tenant"
        ) from None


def tenant_of(request) -> str:
    """Tenant from the SESSION and nothing else.

    Never a form field, query parameter or header. Every workbench view derives
    its tenant here, so there is one place to audit.
    """
    return profile_of(request).tenant


def site_of(request) -> str:
    """The chosen site, constrained to the ones this login may see. A site the
    profile does not list falls back to the first allowed one rather than
    erroring: it is a bookmark going stale, not an attack."""
    allowed = list(profile_of(request).sites) or ["US"]
    asked = request.GET.get("site")
    return asked if asked in allowed else allowed[0]


def as_of(request) -> datetime:
    """The context bar's `as-of`. A TRIGGER, not a preview toggle -- it changes
    what every screen shows (screens spec S0)."""
    raw = request.GET.get("as_of")
    if not raw:
        return datetime.now(UTC)
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return datetime.now(UTC)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@dataclass(frozen=True)
class WorkbenchContext:
    """One piece of state, read by every screen (screens spec S0)."""

    tenant: str
    site: str
    sites: list[str]
    when: datetime
    profile: str | None

    @classmethod
    def build(cls, request) -> "WorkbenchContext":
        p = profile_of(request)
        return cls(tenant=p.tenant, site=site_of(request), sites=list(p.sites) or ["US"],
                   when=as_of(request), profile=request.GET.get("profile") or None)
```

- [ ] **Step 5: `services.py`** — the ONE bridge

```python
"""The only module in `workbench` allowed to reach into `csearch`.

Not a second composition root: it reuses api.deps.Services, so one module still
knows how to build a store. tests/test_layering.py enforces this.
"""
from csearch.api.config import Settings
from csearch.api.deps import Services

_services: Services | None = None


def services() -> Services:
    global _services
    if _services is None:
        _services = Services(Settings())
    return _services
```

- [ ] **Step 6: pytest-django config** in `pyproject.toml` `[tool.pytest.ini_options]`:

```toml
DJANGO_SETTINGS_MODULE = "csearch.workbench.settings"
```

- [ ] **Step 7: migrations**

Run: `uv run python manage.py makemigrations workbench && uv run python manage.py migrate`
Expected: `workbench.0001_initial` created and applied, plus all wagtail/django tables.

- [ ] **Step 8: run the context tests** → `uv run pytest tests/workbench/test_context.py -v` PASS

### Task 2.4: mount it inside FastAPI

**Files:** Modify `src/csearch/api/app.py`; Test: `tests/api/test_workbench_mount.py`

- [ ] **Step 1: Write the failing test**

```python
from fastapi.testclient import TestClient

from csearch.api.app import create_app


def test_the_workbench_is_reachable_and_asks_for_a_login():
    """302 to a login, not 404. Proves the ASGI mount is wired AND that the
    screens are behind auth."""
    c = TestClient(create_app(), follow_redirects=False)
    r = c.get("/workbench/")
    assert r.status_code in (302, 403), r.status_code


def test_the_mount_does_not_shadow_the_api():
    c = TestClient(create_app())
    assert c.get("/health").status_code == 200
```

- [ ] **Step 2:** Run → FAIL (404)

- [ ] **Step 3:** In `create_app()`, after the existing routes and **before** `return app`:

```python
    _mount_workbench(app)
```

and add at module level:

```python
def _mount_workbench(app: FastAPI) -> None:
    """Mount the Wagtail workbench as an ASGI sub-app at /workbench.

    ONE process, one port, one systemd unit (spec D3). Verified rather than
    assumed: Starlette's Mount sets the child scope's root_path to /workbench,
    and Django's ASGIHandler takes its script prefix from root_path
    (core/handlers/asgi.py:34-36) and calls set_script_prefix (:178), so
    {% url %} reverses to /workbench/... unaided. FORCE_SCRIPT_NAME must NOT be
    set -- it would override root_path.

    Import-time failure is swallowed deliberately: a deployment that has not run
    `manage.py migrate` should still serve search. It logs, loudly.
    """
    import os

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "csearch.workbench.settings")
    try:
        import django
        from django.conf import settings as dj_settings
        from django.core.asgi import get_asgi_application
        from fastapi.staticfiles import StaticFiles

        django.setup()
        static_root = pathlib.Path(dj_settings.STATIC_ROOT)
        if static_root.is_dir():
            # BEFORE the Django mount: Starlette matches in declaration order and
            # /workbench would otherwise swallow /workbench/static.
            app.mount("/workbench/static", StaticFiles(directory=static_root),
                      name="workbench-static")
        app.mount("/workbench", get_asgi_application(), name="workbench")
    except Exception as exc:  # pragma: no cover
        import logging

        logging.getLogger(__name__).error(
            "workbench NOT mounted (%s); search still serves. Run `manage.py migrate` "
            "and `manage.py collectstatic`.", exc,
        )
```

- [ ] **Step 4:** `uv run python manage.py collectstatic --noinput`
- [ ] **Step 5:** Run tests → PASS
- [ ] **Step 6: Manual proof** — start the API, `curl -si localhost:8097/workbench/admin/login/ | head -1`
      Expected: `HTTP/1.1 200 OK`, and the HTML references `/workbench/static/...` (proving
      `root_path` reversing works — this is the load-bearing claim of D3).
- [ ] **Step 7: layering** — add `workbench` to `FORBIDDEN` in `tests/test_layering.py`, exempting
      `workbench/services.py` for `csearch.api`. Run `uv run pytest tests/test_layering.py`.
- [ ] **Step 8: Checkpoint** — full suite, ruff, `./ops/bin/init-db.sh`.

---

# PHASE 3 — S1 Inspector

### Task 3.1: per-candidate verdicts in the resolver

**Files:** Modify `resolver.py`; Test: `tests/experience/test_resolver_verdicts.py`

- [ ] **Step 1: Write the failing test**

```python
from datetime import UTC, datetime, timedelta

from csearch.experience.model import Page, PageStatus
from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger
from tests.conftest import InMemoryPageRepository

NOW = datetime(2026, 8, 13, tzinfo=UTC)


def _verdicts(res):
    return {c.key: c.verdict for c in res.considered}


def test_absent_draft_and_matched_are_DIFFERENT_answers():
    """The screen exists to remove this exact confusion: 'create a page' and
    'publish the page you already have' are opposite fixes, and the old flat
    list of keys reported both as 'not configured, or not live'."""
    repo = InMemoryPageRepository()
    repo.put(Page(tenant_id="acme", site_id="US", status=PageStatus.DRAFT,
                  trigger=PageTrigger(page_type="category", nav_state=("mens", "shoes"))))
    repo.put(Page(tenant_id="acme", site_id="US", status=PageStatus.ACTIVE,
                  trigger=PageTrigger(page_type="category", nav_state=("mens",))))

    res = PageResolver(repo).resolve(
        "acme", "US",
        PageTrigger(page_type="category", nav_state=("mens", "shoes", "running")), NOW)
    v = _verdicts(res)

    assert v["category:mens>shoes>running@"] == "absent"
    assert v["category:mens>shoes@"] == "draft"
    assert v["category:mens@"] == "matched"
    assert v["category:@"] == "never_reached"


def test_expired_and_not_yet_are_split():
    """Two halves of a scheduling mistake with opposite fixes."""
    repo = InMemoryPageRepository()
    repo.put(Page(tenant_id="acme", site_id="US", status=PageStatus.ACTIVE,
                  end_time=NOW - timedelta(days=1),
                  trigger=PageTrigger(page_type="category", nav_state=("mens", "shoes"))))
    repo.put(Page(tenant_id="acme", site_id="US", status=PageStatus.ACTIVE,
                  start_time=NOW + timedelta(days=1),
                  trigger=PageTrigger(page_type="category", nav_state=("mens",))))
    res = PageResolver(repo).resolve(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens", "shoes")), NOW)
    v = _verdicts(res)
    assert v["category:mens>shoes@"] == "expired"
    assert v["category:mens@"] == "not_yet"


def test_exact_skipped_is_its_own_verdict():
    repo = InMemoryPageRepository()
    repo.put(Page(tenant_id="acme", site_id="US", status=PageStatus.ACTIVE,
                  trigger=PageTrigger(page_type="category", nav_state=("mens",),
                                      match_mode="exact")))
    res = PageResolver(repo).resolve(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens", "shoes")), NOW)
    assert _verdicts(res)["category:mens@"] == "exact_skipped"


def test_reason_and_matched_are_unchanged():
    """A shape change must not change WHICH page renders."""
    repo = InMemoryPageRepository()
    repo.put(Page(tenant_id="acme", site_id="US", status=PageStatus.ACTIVE,
                  trigger=PageTrigger(page_type="category", nav_state=("mens",))))
    res = PageResolver(repo).resolve(
        "acme", "US", PageTrigger(page_type="category", nav_state=("mens", "shoes")), NOW)
    assert res.matched == "category:mens@"
    assert res.page is not None
```

- [ ] **Step 2:** Run → FAIL (`considered` holds strings, `c.key` raises `AttributeError`)

- [ ] **Step 3: Implement.** In `resolver.py` add above `Resolution`:

```python
Verdict = Literal[
    "absent", "draft", "expired", "not_yet", "exact_skipped", "matched", "never_reached"
]


@dataclass(frozen=True)
class Candidate:
    """One step of the walk, and WHY it did not win.

    The resolver always knew the difference -- `page is None` versus
    `not is_live_at` versus an exact-only skip -- and used to throw it away into
    a flat list of keys. "Not configured, or not live" is an either/or the
    merchandiser cannot act on: one is fixed by creating a page, the other by
    publishing the one that exists.
    """

    key: str
    depth: int
    verdict: Verdict
```

and rewrite `resolve()` to build `list[Candidate]`, splitting the not-live case:

```python
    def _not_live_verdict(self, page: Page, when: datetime) -> Verdict:
        if page.status is not PageStatus.ACTIVE:
            return "draft" if page.status is PageStatus.DRAFT else "archived_"
        if page.start_time is not None and when < page.start_time:
            return "not_yet"
        return "expired"
```

**Decision to record if `archived` shows up:** `PageStatus` has three members and the verdict table
in the spec names only `draft`. Use `"draft"` for DRAFT and add `"archived"` to the `Verdict`
Literal for ARCHIVED rather than mislabelling it — an archived page reported as a draft would send
a merchandiser to publish something deliberately retired.

`Resolution.considered` becomes `list[Candidate]`. `matched` and `reason` are unchanged.

- [ ] **Step 4:** Run → PASS. Then `uv run pytest tests/experience tests/query -v` — the
      `PageStage` uses `Resolution`, so this proves nothing downstream read `considered` as strings.

- [ ] **Step 5: update `GET /pages/resolve`** in `app.py`:

```python
        return {
            "considered": [
                {"key": c.key, "depth": c.depth, "verdict": c.verdict} for c in res.considered
            ],
            "matched": res.matched,
            "reason": res.reason,
            "page": res.page.model_dump() if res.page else None,
        }
```

Update `tests/api/test_pages.py` for the new shape.

- [ ] **Step 6: Checkpoint** — full suite, ruff, `./ops/bin/init-db.sh`.

### Task 3.2: the Inspector view

**Files:** Create `views/inspector.py`, `templates/workbench/base.html`, `context_bar.html`,
`inspector.html`; Test: `tests/workbench/test_inspector_view.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest
from django.contrib.auth.models import User
from django.test import Client

from csearch.workbench.models import WorkbenchProfile

pytestmark = [pytest.mark.django_db, pytest.mark.live]


@pytest.fixture()
def merch(db):                      # csearch `db` fixture: creates the pages table
    u = User.objects.create_user("m", password="x", is_staff=True)
    WorkbenchProfile.objects.create(user=u, tenant="acme", sites=["US"])
    c = Client()
    c.force_login(u)
    return c


def test_inspector_requires_a_login():
    r = Client().get("/inspector/")
    assert r.status_code in (302, 403)


def test_inspector_renders_the_walk_with_verdicts(merch):
    r = merch.get("/inspector/", {"page_type": "category", "nav_state": "mens>shoes"})
    assert r.status_code == 200
    keys = [c.key for c in r.context["resolution"].considered]
    assert keys == ["category:mens>shoes@", "category:mens@", "category:@"]


def test_inspector_ignores_a_tenant_in_the_query_string(merch):
    """Tenancy is session-derived. Proving the view does not honour ?tenant= is
    the one assertion that makes the profile model worth having."""
    r = merch.get("/inspector/", {"page_type": "category", "tenant": "globex"})
    assert r.context["ctx"].tenant == "acme"
```

- [ ] **Step 2:** Run → FAIL (404 / no module)

- [ ] **Step 3: `views/inspector.py`**

```python
from datetime import UTC

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger
from csearch.workbench.context import WorkbenchContext
from csearch.workbench.services import services

PAGE_TYPES = ["category", "search", "plp", "pdp", "typeahead"]

# What the merchandiser should DO about each verdict. The screen's whole value is
# that these differ; a single "not applicable" message is the confusion it exists
# to remove.
ADVICE = {
    "absent": "no page here — create one",
    "draft": "a page exists but was never published — publish it",
    "expired": "its end date has passed — extend or archive it",
    "not_yet": "its start date is in the future",
    "archived": "deliberately retired",
    "exact_skipped": "an exact-only page, which does not apply at this depth",
    "matched": "RENDERS",
    "never_reached": "the walk stopped above this",
}


@login_required
def home(request):
    return redirect("workbench_inspector")


@login_required
def inspector(request):
    ctx = WorkbenchContext.build(request)
    page_type = request.GET.get("page_type", "category")
    nav_raw = request.GET.get("nav_state", "")
    trigger = PageTrigger(
        page_type=page_type if page_type in PAGE_TYPES else "category",
        nav_state=tuple(x for x in nav_raw.replace(" ", "").split(">") if x),
        profile=ctx.profile,
    )
    resolution = PageResolver(services().pages).resolve(
        ctx.tenant, ctx.site, trigger, ctx.when.astimezone(UTC)
    )
    return render(request, "workbench/inspector.html", {
        "ctx": ctx, "page_types": PAGE_TYPES, "page_type": trigger.page_type,
        "nav_state": ">".join(trigger.nav_state), "resolution": resolution,
        "advice": ADVICE,
    })
```

- [ ] **Step 4: templates.** `base.html` carries the context bar (tenant fixed text, site select,
      as-of, profile) and a nav to Inspector / Tree. `inspector.html` renders one row per
      `resolution.considered` entry with `{{ advice|get:c.verdict }}` via a small template filter
      in `templatetags/workbench_extras.py`:

```python
from django import template

register = template.Library()


@register.filter
def get(mapping, key):
    return mapping.get(key, key)
```

Rows are styled by verdict: `matched` green, `absent`/`draft`/`expired`/`not_yet` amber with the
advice text, `never_reached` grey.

**Cross-links (required, not decoration — screens spec §0):** each candidate row links to the Tree
at that node and to the Editor for that trigger; the winner links to the Editor.

- [ ] **Step 5:** Run tests → PASS
- [ ] **Step 6: retire `inspector.html`** — the static file and its `/inspector` FastAPI route are
      deleted; the workbench view replaces it. Update its docstring reference in `app.py`.
- [ ] **Step 7: Checkpoint** — full suite, ruff, `./ops/bin/init-db.sh`.

---

# PHASE 4 — S2 Trigger Tree

### Task 4.1: the tree builder — pure, no Django, no I/O

**Files:** Create `src/csearch/workbench/tree.py`; Test: `tests/workbench/test_tree.py`

- [ ] **Step 1: Write the failing test**

```python
from csearch.experience.model import Page, PageStatus
from csearch.experience.trigger import PageTrigger
from csearch.workbench.tree import build_tree


def _p(nav, status=PageStatus.ACTIVE, zones=None, profile=None):
    return Page(tenant_id="acme", site_id="US", status=status, zones=zones or {},
                trigger=PageTrigger(page_type="category", nav_state=nav, profile=profile))


def test_ancestors_are_synthesised_even_when_unconfigured():
    """A page at mens>shoes>running with nothing above it must still render a
    path to it, or the tree shows an orphan."""
    nodes = build_tree([_p(("mens", "shoes", "running"))], "category")
    assert [n.path for n in _flat(nodes)] == [
        ("mens",), ("mens", "shoes"), ("mens", "shoes", "running")]
    assert [n.configured for n in _flat(nodes)] == [False, False, True]


def test_an_unconfigured_node_reports_which_ancestor_it_inherits_from():
    nodes = build_tree([_p(("mens",)), _p(("mens", "shoes", "running"))], "category")
    running = [n for n in _flat(nodes) if n.path == ("mens", "shoes")][0]
    assert running.inherits_from == ("mens",)


def test_widget_count_sums_across_zones():
    p = _p(("mens",), zones={"main": [{"type": "banner", "headline": "a"},
                                      {"type": "rich_text", "html": "b"}],
                             "rail": [{"type": "banner", "headline": "c"}]})
    assert _flat(build_tree([p], "category"))[0].widget_count == 3


def test_profile_variants_are_counted_on_the_node_not_shown_as_siblings():
    """mens@test_a is the SAME node as mens, with a variant -- showing it as a
    sibling would imply a second navigation path that does not exist."""
    nodes = build_tree([_p(("mens",)), _p(("mens",), profile="test_a")], "category")
    flat = _flat(nodes)
    assert len(flat) == 1
    assert flat[0].variant_count == 1


def test_other_page_types_are_excluded():
    other = Page(tenant_id="acme", site_id="US",
                 trigger=PageTrigger(page_type="search", nav_state=("mens",)))
    assert build_tree([other], "category") == []


def _flat(nodes):
    out = []
    for n in nodes:
        out.append(n)
        out.extend(_flat(n.children))
    return out
```

- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3: implement** `TreeNode` (dataclass: `path`, `label`, `configured`, `inherits_from`,
      `widget_count`, `status`, `start_time`, `end_time`, `variant_count`, `children`) and
      `build_tree(pages, page_type) -> list[TreeNode]`. Pure function over the page list; no
      database access, matching `nav/`'s "pure computation, no I/O" convention.
- [ ] **Step 4:** Run → PASS

### Task 4.2: the Tree view

**Files:** Create `views/tree.py`, `templates/workbench/tree.html`;
Test: `tests/workbench/test_tree_view.py`

- [ ] **Step 1: test** — logged-in GET renders 200; a draft page shows the `never published`
      badge; `?show=configured` hides synthesised ancestors' children; the tenant in the query
      string is ignored.
- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3:** View calls `services().pages.list_all(ctx.tenant, ctx.site)` — **`list_all`, not
      `list_active`**, or the "never published" badge can never appear. Filter param
      `show ∈ {configured, all, drafts, scheduled, variants}`. Search box filters by path substring.
- [ ] **Step 4:** Each node links to the Inspector (resolve here) and the Editor (edit/create).
- [ ] **Step 5:** Run → PASS
- [ ] **Step 6: Checkpoint** — full suite, ruff, `./ops/bin/init-db.sh`.

---

# PHASE 5 — S3 Editor + S4 widget forms

### Task 5.1: forms generated from the pydantic models

**Files:** Create `src/csearch/workbench/forms.py`; Test: `tests/workbench/test_forms.py`

- [ ] **Step 1: Write the failing test**

```python
from csearch.workbench.forms import widget_form_class


def test_a_generated_form_carries_the_models_required_fields():
    f = widget_form_class("banner")()
    assert f.fields["headline"].required
    assert not f.fields["image_url"].required


def test_a_generated_form_REFUSES_what_the_model_refuses():
    """The payoff for not re-declaring these as Django fields: BoostBuryWidget's
    factor != 1.0 rule reaches the merchandiser's screen without being restated.
    If this test ever fails, the two schemas have drifted -- which is the exact
    thing spec D2 exists to prevent."""
    F = widget_form_class("boost_bury")
    assert not F(data={"field": "brand", "value": "acme", "factor": "1.0"}).is_valid()
    assert F(data={"field": "brand", "value": "acme", "factor": "1.5"}).is_valid()


def test_doc_ids_round_trips_as_an_ordered_list():
    F = widget_form_class("pinned_products")
    f = F(data={"doc_ids": "a!b!c\nd!e!f"})
    assert f.is_valid(), f.errors
    assert f.to_payload()["doc_ids"] == ["a!b!c", "d!e!f"]


def test_an_empty_pin_list_is_refused():
    """min_length=1 on the model: a pin widget with nothing pinned renders
    nothing and reports no error."""
    assert not widget_form_class("pinned_products")(data={"doc_ids": ""}).is_valid()


def test_every_registered_cartridge_can_produce_a_form():
    """Adding a cartridge type must not silently produce an unusable screen."""
    from csearch.experience.registry import default_registry

    for name in default_registry().names():
        assert widget_form_class(name) is not None
```

- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3: implement.** `widget_form_class(name)` reads the pydantic model out of
      `default_registry()`, walks `model_json_schema()` to build Django fields (str → `CharField`,
      float/int → `FloatField`/`IntegerField`, `list[str]` → newline `Textarea` split into a list),
      and — **critically** — `clean()` calls `registry.validate(payload)` so the pydantic
      validators are the actual authority. The generated fields are for *rendering*; pydantic
      remains the *validation*. A form that re-implemented the rules would be the drift D2 forbids.
      `to_payload()` returns the dict to store.
- [ ] **Step 4:** Run → PASS

### Task 5.2: the Editor view

**Files:** Create `views/editor.py`, `templates/workbench/editor.html`;
Test: `tests/workbench/test_editor_view.py`

- [ ] **Step 1: test** — GET for an existing trigger renders its zones in template order; the
      palette for a zone equals `default_templates().get(page_type).allows(zone)`; **a POST placing
      `banner` into `main` is refused with 422-equivalent** (invalid combinations must be
      impossible *and* refused server-side — the palette hiding it is a UI affordance, not a
      security control); a valid POST saves through `PageService` and the page comes back from
      `list_all`; saving never publishes (status stays `draft` unless explicitly set).
- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3:** implement `editor(request)` (GET) and `save(request)` (POST, CSRF-protected).
      `save` builds the `Page`, then `services().page_service().save(page)` — never
      `pages.put()` directly.
- [ ] **Step 4:** Run → PASS

### Task 5.3: `editor.js` — the drag-drop

**Files:** Create `src/csearch/workbench/static/workbench/editor.js`

- [ ] **Step 1:** Vanilla JS, no build step (the repo's standing convention — "a deployment that
      needs npm on the server is a deployment that breaks on the server"). HTML5 drag-and-drop
      between the palette and the zone lists, reorder within a zone, remove.
- [ ] **Step 2:** The palette is rendered per focused zone from a `data-allowed` attribute the
      view emits, so an invalid drop cannot be started.
- [ ] **Step 3:** State serialises into one hidden `zones` JSON input; the form posts normally.
- [ ] **Step 4:** Build with `createElement`/`textContent`, never `innerHTML` — the same rule
      `inspector.html:14-17` records, and for the same reason: trigger keys, headlines and zone
      names come from the database and are untrusted.
- [ ] **Step 5: Manual proof** — load the editor, drag `pinned_products` into `main`, save, and
      confirm via `curl -H 'X-Tenant-Id: acme' 'localhost:8097/pages?site_id=US'` that the widget
      is stored. A green view test does not prove the JS works.

### Task 5.4: the product picker

**Files:** `views/editor.py` (`picker`), `editor.js`

- [ ] **Step 1: test** — `GET /picker/?q=shoe` returns JSON `{results: [{doc_id, title, image}]}`
      scoped to the session tenant and the selected site; a `?tenant=` in the query string is
      ignored.
- [ ] **Step 2:** implement over the existing pipeline via `services().pipeline()`, the same path
      `POST /search` uses. **No second retrieval path** — a picker that searched differently from
      the shopper would show products that do not appear on the page.
- [ ] **Step 3:** `editor.js` calls it from the `doc_ids` field, showing title + image; picked ids
      append to the ordered list.

> A merchandiser typing `acme!US!B07X3Y6B1V` by hand is the failure mode that kills the migration
> (screens spec S4). The picker is not a nicety.

- [ ] **Step 4: Checkpoint** — full suite, ruff, `./ops/bin/init-db.sh`.

---

# FINAL

- [ ] `uv run pytest` — full suite green. Record the count (was 303).
- [ ] `uv run ruff check .` — clean.
- [ ] `./ops/bin/init-db.sh` — dev schema restored after the last test run.
- [ ] `uv run python manage.py migrate && uv run python manage.py collectstatic --noinput`
- [ ] Start the API, log in at `/workbench/admin/login/`, walk Inspector → Tree → Editor and save a
      page. **Manual, because no view test proves the JS runs.**
- [ ] Update `CLAUDE.md`: the workbench section, the `init-db.sh` + `migrate` two-step, and the
      Django-6.1-is-not-claimed pin.
- [ ] `git status` + `git diff --stat`, show Ajay, **then** one commit. Nothing pushed.

## Self-review against the spec

| Spec section | Task |
|---|---|
| D1 Wagtail integrated | 2.1–2.4 |
| D2 admin shell, forms generated | 5.1 |
| D3 one process, mount, pins | 2.1, 2.4 |
| D4a single write path | 0.1 |
| D4b list_all + delete | 0.2 |
| D5 per-candidate verdicts | 3.1 |
| §4 auth | 2.3 |
| §5 layout, layering | 2.2, 2.4 step 7 |
| §6 templates | 1.1 |
| §7 S1/S2/S3/S4 | 3.2, 4.1–4.2, 5.1–5.4 |
| §8 shared test DB | 2.2 step 1, 2.3 step 6 |
