# Merchandiser Workbench — the Wagtail integration

Status: **design, approved 2026-08-13 (Ajay).** Companion to
`2026-08-13-merchandiser-workbench-phases.md` (D0, the phasing) and
`2026-08-13-workbench-screens.md` (S1–S9, every field). Those two say *what* the screens are.
This one says *how the thing they live in is wired*, which neither of them answered.

## D1 — Wagtail is integrated now, as D0 said (Ajay)

D0 was recorded before any of it existed. `grep -ri wagtail` finds one docstring in
`api/app.py` saying it is not integrated. That is now closed: Django + Wagtail are added, and
`inspector.html` stops being a stand-in.

The objection considered and overruled: two of D0's three arguments — one login, one audit trail —
cannot be collected today, because there *is* no login (tenancy is a spoofable `X-Tenant-Id`
header, flagged as a placeholder at `api/app.py:42`) and no audit trail anywhere. So the bill is
due now while part of the benefit arrives later. Ajay's call, made with that stated: build it.

**One benefit does arrive immediately, and it is the largest one here:** Django's auth is the first
real login this repo has ever had. §4 spends it.

## D2 — Wagtail is an ADMIN SHELL, not an ORM

`Page`, `PageTrigger` and every cartridge stay pydantic, in `csearch/experience/`. They do **not**
become Django models.

This is forced by the screens spec, S4: the widget fields "are the Pydantic models already in
`experience/model.py`, so this screen and the API cannot drift". Re-declaring them as Django fields
puts one schema in two type systems and guarantees the drift that sentence exists to prevent.

Django's ORM therefore owns exactly one table of ours — `WorkbenchProfile` (§4) — plus its own auth,
sessions and Wagtail core tables. Everything merchandising-shaped is read and written through
`csearch.experience`.

The payoff is concrete: `CartridgeRegistry` already holds a pydantic class per widget type, so S4's
forms are **generated** from `model_json_schema()`. `BoostBuryWidget`'s `factor != 1.0` rule and
`doc_ids`' `min_length=1` reach the merchandiser's screen without being restated anywhere.

## D3 — One process. Wagtail is mounted inside the FastAPI app

```
uvicorn csearch.api.app:app --port 8097          unchanged unit, unchanged Apache vhost
├─ /                     search console
├─ /search /pages /rules /feed …                 FastAPI
├─ /workbench/static/    StaticFiles(collectstatic output)   ← mounted BEFORE the next line
└─ /workbench/           Mount(django.core.asgi.get_asgi_application())
   └─ /workbench/admin/  Wagtail admin + our views
```

**Verified before being chosen, not assumed:**

- Starlette 1.6.0 `Mount.matches` sets the child scope's `root_path = root_path + matched_path`,
  so the mounted app receives `root_path="/workbench"`.
- Django 5.2 `core/handlers/asgi.py:34-36` takes the script prefix from `scope["root_path"]`,
  `:58` strips it off `path_info`, and `:178` calls `set_script_prefix(...)`.

So `{% url %}` and `reverse()` emit `/workbench/...` unaided. **`FORCE_SCRIPT_NAME` is not needed**
and must not be set — setting it would override `root_path` and break the mount if the prefix ever
moves.

Route order matters: `/workbench/static/` must be mounted **before** `/workbench/`, because
Starlette matches in declaration order and the Django mount would otherwise swallow it.

### Version pins, from PyPI metadata

| | |
|---|---|
| Wagtail | **7.4.2** — requires `Django>=5.2`; classifiers claim Django 5.2 and 6.0 |
| Django | pin **`>=5.2,<6.1`** |

Django's current release is 6.1. **Wagtail 7.4.2 does not claim it.** Taking the newest Django is
the obvious move and the wrong one.

### The cost, stated plainly

Wagtail pulls in `djangorestframework`, `Pillow`, `Willow[heif]`, `django-treebeard`,
`django-taggit`, `django-modelcluster`, `django-permissionedforms`, `django-filter` and
`django-tasks` — roughly ten transitive dependencies into a repo with ten direct ones.

Deployment on VPS3 gains two steps, `manage.py migrate` and `collectstatic`. It gains **no** new
systemd unit and **no** Apache change.

## D4 — Two existing defects are fixed before anything is built on them

Both were found by reading the code during this design. Neither is speculative.

### D4a — there is no single write path for pages

`validate_page()` is called in `api/app.py:209` — in the API layer, not in the store. A Wagtail view
calling `services.pages.put(page)` would write an unrenderable page with no error, and it would fail
later on a shopper's request with no clue which page caused it. That is the precise failure
`put_page`'s own docstring says it exists to prevent.

This is trap #8 in `CLAUDE.md` in a new costume: the tenant filter that lived in one code path and
not the other. Validation placed at *an* entry point is correct only until a second entry point
exists, and §D3 is the change that creates the second entry point.

**Fix:** `csearch/experience/service.py` — `PageService.save(page)` does validate-then-put. Both
`api/app.py` and the workbench call it. Pinned by a test asserting `PostgresPageStore.put` has
exactly two callers in `src/`: `PageService.save` and nothing else.

### D4b — the store cannot list drafts, and cannot delete

`PostgresPageStore.list_active` filters `status == "active"` (`store.py:63`). S2's tree must show
drafts and scheduled pages — the `⚠ never published` badge is one of the two things that screen is
for. Needs `list_all(tenant_id, site_id)` alongside it, and `delete(tenant_id, site_id, trigger)`.

`list_active` is **kept, not widened**: it is what the query pipeline calls, and a pipeline that
started seeing drafts would serve them to shoppers.

## D5 — The resolver records a verdict per candidate

The Inspector's known gap (screens spec, Open #1) is that a skipped candidate reads
*"not configured, or not live"*. An either/or is unactionable: the fix is *create a page* in one
case and *publish the one that exists* in the other.

The resolver already knows the difference and throws it away. `resolver.py:47` distinguishes
`page is None`, `:53` distinguishes `not page.is_live_at(when)`, and `:59` distinguishes an
exact-only skip — then reports all three as a bare key in a flat `considered: list[str]`.

**Fix:** `Resolution.considered` becomes a list of typed verdicts.

| verdict | what the merchandiser does about it |
|---|---|
| `absent` | no page at this node — create one |
| `draft` | a page exists but was never published — publish it |
| `expired` | its `end_time` has passed — extend or archive it |
| `not_yet` | its `start_time` is in the future — expected, or bring it forward |
| `exact_skipped` | an `exact` page that does not apply at this depth — by design |
| `matched` | this one renders |
| `never_reached` | the walk stopped above this — nothing to fix here |

`expired` and `not_yet` are split rather than collapsed into `not_live` because they are the two
halves of a scheduling mistake and they have opposite fixes.

This ripples to `GET /pages/resolve` (a shape change — it has no external consumers yet) and to
`inspector.html`, which is retired into the Wagtail view in the same phase.

## 4 · Auth — the first real login in this repo

```python
class WorkbenchProfile(models.Model):
    user   = OneToOneField(User, on_delete=CASCADE)
    tenant = CharField(max_length=64)     # exactly one tenant per user
    sites  = JSONField(default=list)      # ["US", "MX"]
```

`tenant_of(request)` reads it from the session and **nothing else** — never a form field, query
parameter or header. Every workbench view derives its tenant this way. The context bar renders the
tenant as fixed text, not an input, and the site dropdown is populated from `profile.sites`.

A logged-in user with no profile gets 403, not a default tenant. A default would be the same
spoofable-tenancy hole with extra steps.

`X-Tenant-Id` on the FastAPI side is untouched and stays gateway-only. The workbench never sends it,
because it is in-process.

**Not in scope:** per-site write permissions, approval workflow, and Wagtail's own page permissions.
One tenant per user is deliberately the whole of it; a merchandiser who needs two tenants gets two
logins until there is a reason for more machinery.

## 5 · Package layout

```
manage.py                          repo root — migrate, collectstatic, createsuperuser
src/csearch/workbench/             the Django project. An admin shell (D2).
  settings.py                      DSN parsed from CSEARCH_DSN; STATIC_URL="/workbench/static/"
  urls.py  asgi.py  apps.py
  models.py                        WorkbenchProfile — the ONLY Django model we own
  services.py                      the ONE bridge; reuses csearch.api.deps.Services
  forms.py                         pydantic model_json_schema() -> Django form
  context.py                       tenant_of(), the context bar's state
  views/  inspector.py · tree.py · editor.py
  templates/workbench/*.html
  static/workbench/editor.js
src/csearch/experience/
  service.py                       NEW — PageService.save(), the single write path (D4a)
  templates.py                     NEW — Phase 3a, the template registry
```

`workbench` is **not** a second composition root. It reuses `api/deps.Services`, so one module still
knows how to build a store. `tests/test_layering.py` gains `workbench` in `FORBIDDEN` with
`workbench/services.py` as the only exempted importer of `csearch.experience.*` — the same shape as
`rules/store.py`'s sqlalchemy exemption.

## 6 · Templates (Phase 3a) — `experience/templates.py`

Mirrors `registry.py` deliberately: a `TemplateRegistry` **instance**, not a module dict, for the
same two reasons recorded there — a test that registers a template must not change production
behaviour process-wide, and per-tenant templates must stay possible without a redesign.

```python
PageTemplate(page_type="category",
             zones=["header", "left_nav", "main", "rail", "footer"],
             allowed={"header": ["banner"],
                      "main": ["pinned_products", "boost_bury", "product_carousel"], ...})
```

Seeded for `category · search · plp · pdp · typeahead` — the five members of `PageType`.

**Import-time assertion** that every widget name in every `allowed` list exists in
`default_registry().names()`. A typo becomes an `ImportError` at startup rather than a palette that
is silently empty in one slot, which is the failure a merchandiser cannot diagnose and will not
report.

Zone **order** in `zones[]` is authoring order — what S3 renders top to bottom. It is *not* render
order; that stays `_ZONE_ORDER` in `PresentStage`. Two orders, one of them the merchandiser's and
one of them the shopper's, and conflating them would silently reorder live pages.

## 7 · Screens, and what each one needs

| Screen | Needs |
|---|---|
| **S1 Inspector** | D5 verdicts; Wagtail view; `as-of` control wired to the context bar. Retires `inspector.html`. |
| **S2 Tree** | `list_all` (D4b); tree built in Python from trigger keys; configured/inherited marks, widget count, status, schedule badge. Default filter: configured nodes plus ancestors. |
| **S3 Editor** | Template registry (§6); custom Wagtail admin view + `editor.js`; saves via `PageService.save` (D4a). |
| **S4 Widget forms** | Generated from `model_json_schema()` (D2). `doc_ids` gets a product picker backed by `POST /search`. |

S5 Preview, S6 Timeline, S7 Query Health and S8 Synonyms are **not** in this piece of work.

## 8 · Testing

`pytest-django` is added.

🔴 **The trap, named before it is hit:** pytest-django creates and uses `test_csearch_test`, while
csearch's own `db` fixture works directly in `csearch_test`. A workbench view test would then find
Django's `auth_user` and csearch's `pages` in **different databases**, and the failure would read as
a missing relation rather than as a configuration mistake.

**Fix:** `DATABASES["default"]["TEST"]["NAME"] = "csearch_test"` so they are the same database.

This is safe because `metadata.drop_all(engine)` in `tests/conftest.py:29` drops only tables
registered on csearch's own `MetaData`. Wagtail's and Django's tables are not on it and survive the
teardown. Verified by reading the fixture, not assumed — and asserted by a test, so that a future
`DROP SCHEMA public CASCADE` style teardown cannot quietly break it.

## 9 · Open

1. **Banner content stays inline for now.** The `content_id` question (screens spec, Open #3) is
   unresolved and is not resolved here. Inline is the reversible choice: adding a nullable
   `content_id` later is a field, whereas removing an inline field that pages already use is a
   migration. No `content_id` field is added speculatively.
2. **Product picker validity** (screens spec, Open #2) — a draft page may reference a product that
   is later deindexed. Not decided here; the picker validates at pick time only.
3. **No audit trail.** Wagtail brings the machinery but nothing is wired to it. Page edits are not
   versioned; `PostgresPageStore.put` still overwrites. D0 named "one audit trail" as a benefit and
   this piece of work does not deliver it.
4. **Sessions and CSRF now exist in a process that also serves a public API.** The Django mount sets
   cookies. A future reverse-proxy or cache in front of `/` must not cache `/workbench/`.
