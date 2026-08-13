# PageResolver Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Given `page_type`, `nav_state` and `profile`, select exactly ONE page — deepest trigger wins, profile beats generic at equal depth, default terminates the walk — and record in `diag` which candidates were considered and why one won.

**Architecture:** Candidate generation is a pure function over the trigger (no I/O, fully testable). `PageResolver` walks the candidates and asks a `PageRepository` for each. `PageStage` stops taking `page_id` from the request and consumes whatever the resolver selected.

**Tech Stack:** Python 3.12, Pydantic v2, SQLAlchemy Core, pytest against live Postgres. No mocks.

**Reads:** `docs/superpowers/specs/2026-08-12-page-resolution-design.md` §2, and
`docs/superpowers/specs/2026-08-12-endeca-behaviour-model.md` for why.

---

## Standing rules

1. 🔴 **Run `./ops/bin/init-db.sh` after every `pytest` run.** The `db` fixture drops its tables.
2. 🔴 **Do not commit until Ajay asks.** End each task staged and reviewable.
3. **No mocks.** Live Postgres. DB tests carry `pytestmark = pytest.mark.live`.

Verify before starting: `./ops/bin/start-dev.sh && ./ops/bin/init-db.sh && uv run pytest -q`

**Scope boundary:** this plan does NOT remove `RuleEngine`, convert `Effect` kinds into widgets,
add templates, or build SEO URL resolution. It builds the spine only. `page_type` and `nav_state`
arrive on the request; making them come from a URL is a separate piece.

---

## Task 1: The trigger model

**Files:** Create `src/csearch/experience/trigger.py` · Test `tests/experience/test_trigger.py`

- [ ] **Step 1: Write the failing test**

```python
import pytest
from pydantic import ValidationError

from csearch.experience.trigger import PageTrigger


def test_trigger_carries_three_dimensions():
    t = PageTrigger(page_type="category", nav_state=("mens", "shoes"), profile="test_a")
    assert t.depth == 2


def test_default_trigger_has_depth_zero():
    assert PageTrigger(page_type="search").depth == 0


def test_nav_state_is_a_tuple_so_a_trigger_is_hashable():
    """Triggers are dict keys and set members during resolution. A list would
    make them unhashable and the walk would fail at runtime, not at author time."""
    t = PageTrigger(page_type="category", nav_state=("mens",))
    assert hash(t) is not None


def test_page_type_is_constrained():
    with pytest.raises(ValidationError):
        PageTrigger(page_type="not_a_surface")


def test_key_is_stable_and_readable():
    """The key goes into diag and into the database. It must be human-readable,
    because a merchandiser reads it when asking why a page rendered."""
    t = PageTrigger(page_type="category", nav_state=("mens", "shoes"), profile="test_a")
    assert t.key() == "category:mens>shoes@test_a"
    assert PageTrigger(page_type="search").key() == "search:@"
```

- [ ] **Step 2: Run to verify it fails**

Run: `uv run pytest tests/experience/test_trigger.py -v` → FAIL, no module `trigger`

- [ ] **Step 3: Implement**

```python
from typing import Literal

from pydantic import BaseModel

PageType = Literal["search", "plp", "pdp", "category", "typeahead"]


class PageTrigger(BaseModel):
    """What selects a page: page type, navigation path, and user segment.

    `frozen=True` because triggers are used as dict keys and set members while
    walking candidates. Mutable would fail at runtime, in the resolver, rather
    than here.

    `nav_state` is a TUPLE, not a list, for the same reason. Order is the
    navigation path itself -- `("mens", "shoes")` is not the same page as
    `("shoes", "mens")`.

    `profile` is a user segment RECEIVED with the request. It is never computed
    here; segment membership belongs to the commerce platform (behaviour model
    §5).
    """

    model_config = {"frozen": True}

    page_type: PageType
    nav_state: tuple[str, ...] = ()
    profile: str | None = None

    @property
    def depth(self) -> int:
        """Path length. This IS the specificity -- it is derived, never authored.
        There is deliberately no priority integer (design §2.2)."""
        return len(self.nav_state)

    def key(self) -> str:
        """Stable, readable identity. Appears in diag and as the stored key."""
        return f"{self.page_type}:{'>'.join(self.nav_state)}@{self.profile or ''}"
```

- [ ] **Step 4: Run to verify it passes** → 5 passed
- [ ] **Step 5:** `uv run ruff check src/csearch tests && git add src/csearch/experience/trigger.py tests/experience/test_trigger.py`

Commit when approved: `feat(experience): page trigger model`

---

## Task 2: Candidate generation — the walk

**Files:** Modify `src/csearch/experience/trigger.py` · Test `tests/experience/test_candidates.py`

This is the heart of the design. It is a pure function, so it is tested exhaustively without a
database.

- [ ] **Step 1: Write the failing test**

```python
from csearch.experience.trigger import PageTrigger, candidates


def _keys(page_type, nav_state, profile=None):
    return [c.key() for c in candidates(PageTrigger(
        page_type=page_type, nav_state=nav_state, profile=profile))]


def test_walk_is_deepest_first_then_up_to_default():
    assert _keys("category", ("mens", "shoes", "running")) == [
        "category:mens>shoes>running@",
        "category:mens>shoes@",
        "category:mens@",
        "category:@",
    ]


def test_profile_specific_beats_generic_at_the_same_depth():
    """This ordering is what makes A/B and personalisation the same mechanism
    (behaviour model §5.1). A profile page at depth 2 must beat a generic page
    at depth 2, but must NOT beat a generic page at depth 3."""
    assert _keys("category", ("mens", "shoes"), profile="test_a") == [
        "category:mens>shoes@test_a",
        "category:mens>shoes@",
        "category:mens@test_a",
        "category:mens@",
        "category:@test_a",
        "category:@",
    ]


def test_depth_beats_profile_across_levels():
    got = _keys("category", ("mens", "shoes"), profile="test_a")
    assert got.index("category:mens>shoes@") < got.index("category:mens@test_a")


def test_default_page_always_terminates_the_walk():
    for nav in [(), ("a",), ("a", "b", "c", "d")]:
        assert _keys("search", nav)[-1] == "search:@"


def test_no_profile_produces_no_profile_candidates():
    assert all("@" == k[-1] for k in _keys("plp", ("x",)))


def test_page_type_never_varies_within_a_walk():
    assert {k.split(":")[0] for k in _keys("pdp", ("a", "b"), "seg")} == {"pdp"}


def test_candidates_are_unique():
    """A duplicate candidate would query the store twice for the same key and
    make diag misleading about what was considered."""
    keys = _keys("category", ("mens", "shoes"), "test_a")
    assert len(keys) == len(set(keys))
```

- [ ] **Step 2: Run to verify it fails** → ImportError: cannot import `candidates`

- [ ] **Step 3: Implement** — append to `trigger.py`

```python
def candidates(trigger: PageTrigger) -> list[PageTrigger]:
    """Every page that could serve this request, MOST SPECIFIC FIRST.

    The resolver takes the first one that exists; this function decides what
    "most specific" means, and it is the whole design (spec §2.2):

      1. DEPTH BEFORE BREADTH. A deeper nav_state outranks a shallower one.
         `mens > shoes` beats `mens` because it is deeper, not because someone
         gave it a priority number.
      2. PROFILE BEFORE GENERIC, AT THE SAME DEPTH ONLY. A profile page at
         depth 2 beats a generic page at depth 2, but never beats a generic
         page at depth 3. This is what makes A/B testing and personalisation
         the same mechanism rather than two subsystems.

    Depth 0 is the default page, so the walk always terminates with it. A
    deployment lacking a default page is a configuration error, not a 404.
    """
    out: list[PageTrigger] = []
    for depth in range(trigger.depth, -1, -1):
        path = trigger.nav_state[:depth]
        if trigger.profile:
            out.append(
                PageTrigger(
                    page_type=trigger.page_type, nav_state=path, profile=trigger.profile
                )
            )
        out.append(PageTrigger(page_type=trigger.page_type, nav_state=path))
    return out
```

- [ ] **Step 4: Run to verify it passes** → 7 passed
- [ ] **Step 5:** ruff, then `git add src/csearch/experience/trigger.py tests/experience/test_candidates.py`

Commit when approved: `feat(experience): candidate walk, deepest-first with profile precedence`

---

## Task 3: Page gains a trigger, schedule and status

**Files:** Modify `src/csearch/experience/model.py`, `schema.py` · Test `tests/experience/test_page_trigger.py`

- [ ] **Step 1: Write the failing test**

```python
from datetime import UTC, datetime, timedelta

from csearch.experience.model import Page, PageStatus
from csearch.experience.trigger import PageTrigger


def _page(**over) -> Page:
    base = dict(
        tenant_id="acme",
        site_id="US",
        trigger=PageTrigger(page_type="category", nav_state=("mens",)),
        zones={},
    )
    base.update(over)
    return Page(**base)


def test_page_id_is_derived_from_the_trigger():
    """The trigger IS the identity. A separate page_id would let two pages claim
    the same trigger, and the resolver could then return either one."""
    assert _page().page_id == "category:mens@"


def test_default_status_is_draft():
    """New pages must not go live by being saved. Publishing is an act."""
    assert _page().status == PageStatus.DRAFT


def test_is_live_requires_active_status():
    assert not _page(status=PageStatus.DRAFT).is_live_at(datetime.now(UTC))
    assert _page(status=PageStatus.ACTIVE).is_live_at(datetime.now(UTC))


def test_schedule_bounds_are_inclusive_and_optional():
    now = datetime.now(UTC)
    p = _page(
        status=PageStatus.ACTIVE,
        start_time=now - timedelta(hours=1),
        end_time=now + timedelta(hours=1),
    )
    assert p.is_live_at(now)
    assert not p.is_live_at(now - timedelta(days=1))
    assert not p.is_live_at(now + timedelta(days=1))


def test_an_active_page_with_no_schedule_is_always_live():
    assert _page(status=PageStatus.ACTIVE).is_live_at(datetime.now(UTC))
```

- [ ] **Step 2: Run to verify it fails** → ImportError: `PageStatus`

- [ ] **Step 3: Implement**

In `model.py`, replace the `Page` class with:

```python
import enum
from datetime import datetime

from csearch.experience.trigger import PageTrigger


class PageStatus(str, enum.Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class Page(BaseModel):
    """An authored page, selected by its trigger.

    There is no separate `page_id`: the TRIGGER is the identity. Two pages with
    the same trigger would make resolution ambiguous, and the store's primary
    key enforces that they cannot exist.

    Status defaults to DRAFT. Saving a page must never publish it -- publishing
    is a deliberate act, and this is the whole of "draft state" for now.

    Schedule and status are filters on CANDIDACY, applied before resolution
    (spec §2.6). A page that is not live simply does not take part in the walk,
    so the next-deepest candidate wins naturally with no special casing.
    """

    tenant_id: str
    site_id: str
    trigger: PageTrigger
    zones: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    status: PageStatus = PageStatus.DRAFT
    start_time: datetime | None = None
    end_time: datetime | None = None

    @property
    def page_id(self) -> str:
        return self.trigger.key()

    def is_live_at(self, when: datetime) -> bool:
        """Active, and inside its schedule. Bounds are inclusive; absent bounds
        are open-ended."""
        if self.status is not PageStatus.ACTIVE:
            return False
        if self.start_time is not None and when < self.start_time:
            return False
        if self.end_time is not None and when > self.end_time:
            return False
        return True
```

In `schema.py`, replace the `pages` table:

```python
pages = Table(
    "pages",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("site_id", String, primary_key=True),
    # The trigger key IS the primary key. Two pages cannot claim one trigger.
    Column("trigger_key", String, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("status", String, nullable=False, default="draft"),
    Column("start_time", DateTime(timezone=True)),
    Column("end_time", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)
```

- [ ] **Step 4: Run** → 5 passed. Existing `tests/experience/test_page.py` and `test_store.py` will now FAIL — they construct `Page(page_id=..., ...)`. Update them to pass a `trigger` instead. That breakage is the point: the identity changed.
- [ ] **Step 5:** ruff, `./ops/bin/init-db.sh`, stage

Commit when approved: `feat(experience): trigger identity, status and schedule on Page`

---

## Task 4: Store looks up by trigger key

**Files:** Modify `src/csearch/experience/store.py`, `repository.py` · Test `tests/experience/test_store.py`

- [ ] **Step 1: Write the failing test** — add to `test_store.py`

```python
def test_get_by_trigger_returns_the_page(db):
    store = PostgresPageStore(db)
    trig = PageTrigger(page_type="category", nav_state=("mens",))
    store.put(Page(tenant_id="acme", site_id="US", trigger=trig, status=PageStatus.ACTIVE))
    assert store.get_by_trigger("acme", "US", trig) is not None


def test_get_by_trigger_is_scoped_to_tenant(db):
    store = PostgresPageStore(db)
    trig = PageTrigger(page_type="category", nav_state=("mens",))
    store.put(Page(tenant_id="acme", site_id="US", trigger=trig))
    assert store.get_by_trigger("rival", "US", trig) is None


def test_two_pages_cannot_claim_the_same_trigger(db):
    """The upsert must REPLACE, not duplicate. Two rows for one trigger would
    make resolution non-deterministic."""
    store = PostgresPageStore(db)
    trig = PageTrigger(page_type="category", nav_state=("mens",))
    store.put(Page(tenant_id="acme", site_id="US", trigger=trig, zones={"top": []}))
    store.put(Page(tenant_id="acme", site_id="US", trigger=trig,
                   zones={"top": [{"type": "banner", "headline": "x"}]}))
    got = store.get_by_trigger("acme", "US", trig)
    assert len(got.zones["top"]) == 1
```

- [ ] **Step 2: Run to verify it fails** → AttributeError: `get_by_trigger`

- [ ] **Step 3: Implement** — in `repository.py` replace `get` with:

```python
    def get_by_trigger(
        self, tenant_id: str, site_id: str, trigger: PageTrigger
    ) -> Page | None: ...
```

In `store.py`, replace `get` and update `put` to key on `trigger.key()`:

```python
    def put(self, page: Page) -> None:
        payload = page.model_dump(mode="json")
        stmt = (
            insert(pages)
            .values(
                tenant_id=page.tenant_id,
                site_id=page.site_id,
                trigger_key=page.trigger.key(),
                payload=payload,
                status=page.status.value,
                start_time=page.start_time,
                end_time=page.end_time,
            )
            .on_conflict_do_update(
                index_elements=["tenant_id", "site_id", "trigger_key"],
                set_={
                    "payload": payload,
                    "status": page.status.value,
                    "start_time": page.start_time,
                    "end_time": page.end_time,
                },
            )
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def get_by_trigger(
        self, tenant_id: str, site_id: str, trigger: PageTrigger
    ) -> Page | None:
        stmt = select(pages.c.payload).where(
            pages.c.tenant_id == tenant_id,
            pages.c.site_id == site_id,
            pages.c.trigger_key == trigger.key(),
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).first()
        return Page.model_validate(row[0]) if row else None
```

Update the conftest `InMemoryPageRepository` to match: key on `(tenant_id, site_id, page.trigger.key())` and rename `get` to `get_by_trigger`.

- [ ] **Step 4: Run** → all store tests pass, `./ops/bin/init-db.sh`
- [ ] **Step 5:** ruff, stage

Commit when approved: `feat(experience): store pages by trigger key`

---

## Task 5: PageResolver

**Files:** Create `src/csearch/experience/resolver.py` · Test `tests/experience/test_resolver.py`

- [ ] **Step 1: Write the failing test**

```python
from datetime import UTC, datetime, timedelta

from csearch.experience.model import Page, PageStatus
from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger

NOW = datetime(2026, 8, 12, 12, 0, tzinfo=UTC)


def _put(repo, nav, profile=None, status=PageStatus.ACTIVE, **over):
    repo.put(Page(
        tenant_id="acme", site_id="US",
        trigger=PageTrigger(page_type="category", nav_state=nav, profile=profile),
        status=status, **over))


def _resolve(repo, nav=("mens", "shoes"), profile=None, when=NOW):
    return PageResolver(repo).resolve(
        "acme", "US",
        PageTrigger(page_type="category", nav_state=nav, profile=profile),
        when,
    )


def test_deepest_configured_page_wins(pages_repo):
    _put(pages_repo, ())
    _put(pages_repo, ("mens",))
    _put(pages_repo, ("mens", "shoes"))
    assert _resolve(pages_repo).page.trigger.nav_state == ("mens", "shoes")


def test_walk_falls_back_up_the_hierarchy(pages_repo):
    _put(pages_repo, ())
    _put(pages_repo, ("mens",))
    assert _resolve(pages_repo).page.trigger.nav_state == ("mens",)


def test_default_page_is_the_last_resort(pages_repo):
    _put(pages_repo, ())
    assert _resolve(pages_repo).page.trigger.nav_state == ()


def test_no_page_at_all_resolves_to_nothing(pages_repo):
    """A deployment with no default page is a configuration error, but it must
    not raise on a shopper's request."""
    assert _resolve(pages_repo).page is None


def test_profile_page_beats_generic_at_the_same_depth(pages_repo):
    _put(pages_repo, ("mens", "shoes"))
    _put(pages_repo, ("mens", "shoes"), profile="test_a")
    assert _resolve(pages_repo, profile="test_a").page.trigger.profile == "test_a"


def test_depth_beats_profile_across_levels(pages_repo):
    """A generic page at depth 2 beats a profile page at depth 1."""
    _put(pages_repo, ("mens", "shoes"))
    _put(pages_repo, ("mens",), profile="test_a")
    got = _resolve(pages_repo, profile="test_a").page
    assert got.trigger.nav_state == ("mens", "shoes") and got.trigger.profile is None


def test_a_draft_page_is_skipped_and_the_next_candidate_wins(pages_repo):
    _put(pages_repo, ("mens",))
    _put(pages_repo, ("mens", "shoes"), status=PageStatus.DRAFT)
    assert _resolve(pages_repo).page.trigger.nav_state == ("mens",)


def test_a_page_outside_its_schedule_is_skipped(pages_repo):
    _put(pages_repo, ("mens",))
    _put(pages_repo, ("mens", "shoes"), start_time=NOW + timedelta(days=1))
    assert _resolve(pages_repo).page.trigger.nav_state == ("mens",)


def test_diag_records_every_candidate_considered_and_the_winner(pages_repo):
    _put(pages_repo, ("mens",))
    r = _resolve(pages_repo)
    assert r.considered == [
        "category:mens>shoes@", "category:mens@", "category:@"
    ]
    assert r.matched == "category:mens@"
    assert r.reason


def test_diag_explains_a_miss(pages_repo):
    r = _resolve(pages_repo)
    assert r.matched is None and "no configured page" in r.reason
```

- [ ] **Step 2: Run to verify it fails** → no module `resolver`

- [ ] **Step 3: Implement**

```python
from dataclasses import dataclass
from datetime import datetime

from csearch.experience.model import Page
from csearch.experience.repository import PageRepository
from csearch.experience.trigger import PageTrigger, candidates


@dataclass(frozen=True)
class Resolution:
    """The selected page AND the reasoning.

    `considered` and `reason` are not debugging extras. "Why is this page
    showing?" is the question a merchandiser asks every day, and a resolver that
    cannot answer it is unusable however correct it is (spec §2.3).
    """

    page: Page | None
    considered: list[str]
    matched: str | None
    reason: str


class PageResolver:
    """Selects exactly ONE page for a trigger.

    Composition happens WITHIN the winning page, never across pages -- that one
    sentence is the whole Endeca model (behaviour model §4). This class is
    therefore a first-match walk, not a merge.

    Takes a PageRepository rather than a store, so a CMS-backed page source can
    replace Postgres without touching resolution.
    """

    def __init__(self, pages: PageRepository) -> None:
        self._pages = pages

    def resolve(
        self, tenant_id: str, site_id: str, trigger: PageTrigger, when: datetime
    ) -> Resolution:
        walk = candidates(trigger)
        considered = [c.key() for c in walk]

        for candidate in walk:
            page = self._pages.get_by_trigger(tenant_id, site_id, candidate)
            if page is None:
                continue
            # Status and schedule filter CANDIDACY, so an unpublished or
            # not-yet-live page simply loses and the walk continues. No special
            # casing, and no way for a draft to reach a shopper.
            if not page.is_live_at(when):
                continue
            return Resolution(
                page=page,
                considered=considered,
                matched=candidate.key(),
                reason=f"first live page in the walk, at depth {candidate.depth}",
            )

        return Resolution(
            page=None,
            considered=considered,
            matched=None,
            reason="no configured page matched; a default page should exist",
        )
```

- [ ] **Step 4: Run** → 10 passed
- [ ] **Step 5:** ruff, stage

Commit when approved: `feat(experience): PageResolver, deepest-first with fallback`

---

## Task 6: PageStage consumes the resolver

**Files:** Modify `src/csearch/query/stages/page.py`, `src/csearch/model/context.py`, `src/csearch/api/deps.py`, `schemas.py`, `app.py` · Test `tests/query/test_page_stage.py`

- [ ] **Step 1: Write the failing test** — replace `tests/query/test_page_stage.py` with

```python
from datetime import UTC, datetime

from csearch.experience.model import Page, PageStatus
from csearch.experience.trigger import PageTrigger
from csearch.model.context import QueryContext
from csearch.query.stages.page import PageStage

NOW = datetime(2026, 8, 12, 12, 0, tzinfo=UTC)


def _ctx(nav=("mens", "shoes"), page_type="category", profile=None) -> QueryContext:
    ctx = QueryContext.new(raw="shoes", tenant_id="acme", site_id="US", locale="en-US")
    ctx.input.page_type = page_type
    ctx.input.nav_state = nav
    ctx.input.profile = profile
    return ctx


def _put(repo, nav, **over):
    repo.put(Page(
        tenant_id="acme", site_id="US",
        trigger=PageTrigger(page_type="category", nav_state=nav),
        status=PageStatus.ACTIVE,
        zones={"top": [{"type": "banner", "headline": "|".join(nav) or "default"}]},
        **over))


def test_the_resolved_page_is_composed_into_zones(pages_repo):
    _put(pages_repo, ("mens", "shoes"))
    out = PageStage(pages_repo, lambda: NOW).run(_ctx())
    assert out.output.zones["top"][0]["payload"]["headline"] == "mens|shoes"


def test_the_walk_falls_back_and_composes_the_ancestor(pages_repo):
    _put(pages_repo, ("mens",))
    out = PageStage(pages_repo, lambda: NOW).run(_ctx())
    assert out.output.zones["top"][0]["payload"]["headline"] == "mens"


def test_resolution_is_recorded_in_diag(pages_repo):
    _put(pages_repo, ("mens",))
    diag = PageStage(pages_repo, lambda: NOW).run(_ctx()).diag.notes["page_resolution"]
    assert diag["matched"] == "category:mens@"
    assert diag["considered"][0] == "category:mens>shoes@"
    assert diag["reason"]


def test_no_page_is_not_an_error_and_is_still_explained(pages_repo):
    out = PageStage(pages_repo, lambda: NOW).run(_ctx())
    assert out.output.zones == {}
    assert out.diag.notes["page_resolution"]["matched"] is None


def test_provenance_names_the_page_that_placed_the_widget(pages_repo):
    _put(pages_repo, ("mens",))
    out = PageStage(pages_repo, lambda: NOW).run(_ctx())
    assert out.output.zones["top"][0]["rule_id"] == "page:category:mens@"
```

- [ ] **Step 2: Run to verify it fails**

- [ ] **Step 3: Implement**

In `context.py`, replace `page_id` on `QueryInput` with:

```python
    # Resolved BEFORE the pipeline runs. page_type and nav_state come from SEO
    # URL resolution once that exists; until then the storefront supplies them
    # (design §5). `profile` is a segment received from the commerce platform --
    # never computed here.
    page_type: PageType = "search"
    nav_state: tuple[str, ...] = ()
    profile: str | None = None
```

Replace `PageStage`:

```python
from collections.abc import Callable
from datetime import UTC, datetime

from csearch.experience.repository import PageRepository
from csearch.experience.resolver import PageResolver
from csearch.experience.trigger import PageTrigger
from csearch.model.context import QueryContext


class PageStage:
    """Resolves ONE page for this request and composes its widgets into zones.

    The client no longer names a page. The system resolves it from the trigger,
    exactly as Endeca did -- that inversion is the point of this stage.

    `now` is injected so schedule behaviour is testable without freezing the
    system clock.
    """

    name = "page"

    def __init__(
        self, pages: PageRepository, now: Callable[[], datetime] | None = None
    ) -> None:
        self._resolver = PageResolver(pages)
        self._now = now or (lambda: datetime.now(UTC))

    def run(self, ctx: QueryContext) -> QueryContext:
        trigger = PageTrigger(
            page_type=ctx.input.page_type,
            nav_state=tuple(ctx.input.nav_state),
            profile=ctx.input.profile,
        )
        res = self._resolver.resolve(
            ctx.input.tenant_id, ctx.input.site_id, trigger, self._now()
        )

        # Recorded even when nothing matched. "Why is no page showing?" needs an
        # answer as much as "why is THIS page showing?".
        ctx.diag.notes["page_resolution"] = {
            "considered": res.considered,
            "matched": res.matched,
            "reason": res.reason,
        }
        if res.page is None:
            return ctx

        for zone, widgets in res.page.zones.items():
            for widget in widgets:
                ctx.output.zones.setdefault(zone, []).append(
                    {
                        "rule_id": f"page:{res.page.page_id}",
                        "style": widget["type"],
                        "payload": widget,
                    }
                )
        return ctx
```

In `schemas.py`, replace `page_id` on `SearchRequest` with `page_type`, `nav_state`, `profile`;
in `app.py` pass all three onto `ctx.input`; in `deps.py` `PageStage(self.pages)` needs no change.

- [ ] **Step 4: Run** → 5 passed; then the whole suite. Update `tests/api/test_experience_api.py`, which still posts `page_id`.
- [ ] **Step 5:** ruff, `./ops/bin/init-db.sh`, stage

Commit when approved: `feat(query): PageStage resolves the page instead of being told it`

---

## Task 7: Full verification

- [ ] **Step 1:** `./ops/bin/init-db.sh && uv run pytest -q && uv run ruff check . && ./ops/bin/init-db.sh`

- [ ] **Step 2: Prove the walk end to end**

```bash
uv run uvicorn csearch.api.app:app --port 8080 &
sleep 3
for nav in '["mens"]' '["mens","shoes"]'; do
  curl -sX PUT "localhost:8080/pages" -H 'X-Tenant-Id: acme' -H 'Content-Type: application/json' \
    -d "{\"site_id\":\"US\",\"page_type\":\"category\",\"nav_state\":$nav,\"status\":\"active\",
         \"zones\":{\"top\":[{\"type\":\"banner\",\"headline\":\"$nav\"}]}}" -w ' %{http_code}\n'
done
curl -sX POST localhost:8080/search -H 'X-Tenant-Id: acme' -H 'Content-Type: application/json' \
  -d '{"q":"shoes","site_id":"US","locale":"en-US","page_type":"category",
       "nav_state":["mens","shoes","running"]}' | python3 -m json.tool | grep -A6 page_resolution
```

Expected: `considered` lists four candidates deepest-first; `matched` is `category:mens>shoes@`,
proving the walk skipped the unconfigured `running` level and stopped before `mens`.

- [ ] **Step 3:** `kill %1`, then report the test count, the resolution JSON, and the staged diff.
**Do not commit until Ajay asks.**

---

## Self-review

| Spec requirement | Task |
|---|---|
| §2.1 trigger = page_type + nav_state + profile | 1 |
| §2.2 deepest wins; profile before generic at equal depth | 2 |
| §2.2 default terminates the walk | 2, 5 |
| §2.3 resolution is explainable in `diag` | 5, 6 |
| §2.6 schedule and status filter candidacy before resolution | 3, 5 |
| §4 `page_id` removed from the request | 6 |

**Not in this plan, and deliberately:** removing `RuleEngine`, converting `Effect` kinds to widgets,
templates, SEO URL resolution, event capture. The spine is built alone so that if the model is
wrong, it is cheap to find out.

**Known gap:** with `RuleEngine` still running, two resolution models coexist — rules compose while
pages do not. That is confusing but not incorrect, and removing `RuleEngine` is its own plan. Say so
when reporting, so nobody mistakes it for a bug.

**Open from the spec, unanswered and NOT resolved here:** whether `nav_state` matching is exact or
supports prefix wildcards (`mens > *`). This plan implements **exact** match at every level. If
wildcards existed in Endeca, `candidates()` is where that changes, and it is one function.
