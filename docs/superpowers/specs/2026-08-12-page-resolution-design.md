# Page Resolution — the Endeca trigger model, designed

Status: **design, not started.** Written 2026-08-12.

**Supersedes** the rule-and-page portions of `2026-08-12-experience-layer-design.md`. That
document's CMS decision (Wagtail, D1) and its licence analysis still stand. Its model of *how a
page is chosen* does not.

**Built on** `2026-08-12-endeca-behaviour-model.md`, which is the source of every requirement here
and should be read first.

---

## 1. Why this replaces what we built

The behaviour model produced one sentence that invalidates our mechanism:

> **Composition happens WITHIN the winning page, never ACROSS pages.**

We built the opposite. `RuleEngine` composes effects across rules in priority order, with
`exclusive` groups to stop it. That solves cross-rule composition — a problem Endeca did not have.

| | Endeca | What we built |
|---|---|---|
| pages matching a request | **exactly one** | all matching rules apply |
| boost / bury / pin | **widgets inside a page** | `Effect` kinds on rules |
| specificity | **derived from nav_state depth** | authored `priority` integer |
| composition | within one page | across rules |

A merchandiser configuring `mens > shoes` expects that page and nothing else. Ours would merge the
default's and `mens`'s widgets into it. Both systems appear to work, which is what makes the
divergence expensive: it surfaces as "the page is wrong" months after go-live, with no error
anywhere.

---

## 2. The design

### 2.1 The trigger

```
trigger = page_type + nav_state + profile
```

- `page_type` — `search | plp | pdp | category | typeahead`
- `nav_state` — an ordered path, e.g. `["mens", "shoes", "running"]`
- `profile` — a user segment, **received** with the request, never computed here

All three are resolved **before** page selection. Two come from SEO URL resolution (§5); the third
arrives on the request from the commerce platform or CRM.

### 2.2 Resolution: deepest wins, then walk up

```
mens > shoes > running  + profile   found → STOP
mens > shoes > running              found → STOP
mens > shoes            + profile   found → STOP
mens > shoes                        found → STOP
mens                    + profile   found → STOP
mens                                found → STOP
default                 + profile   found → STOP
default                             fallback, always exists
```

Two rules govern the walk, and both are load-bearing:

1. **Depth before breadth.** A deeper `nav_state` outranks a shallower one. Specificity is
   *derived from path length*, never authored. There is no priority integer.
2. **Profile before generic, at the same depth.** A page carrying a matching `profile` beats one
   with none at the same depth. This is what makes A/B and personalisation the same mechanism: two
   pages at the same nav_state differing only by profile.

The default page terminates the walk and must always exist. A deployment without one is a
configuration error, not a runtime 404.

### 2.3 The resolution must be explainable

`diag` carries the candidates considered, in order, and which won:

```jsonc
"page_resolution": {
  "considered": ["mens>shoes+test_a", "mens>shoes", "mens+test_a", "mens", "default"],
  "matched": "mens>shoes",
  "reason": "deepest configured page; no profile-specific page at this depth"
}
```

Without this, "why is this page showing?" is unanswerable, and it is the question a merchandiser
asks every day. This is not a debugging nicety; it is a feature of the product.

### 2.4 Everything is a widget

Content, navigation, results and merchandising are all widget types in one registry:

| Widget | Status |
|---|---|
| `banner`, `rich_text`, `product_carousel` | ✅ built (phase 1) |
| `boost_bury` | 🔨 was `Effect` kinds |
| `pinned_products` | 🔨 was an `Effect` kind |
| `guided_navigation` (left nav) | 🔨 hard-coded in `PresentStage` |
| `search_results` | 🔨 hard-coded as the `main` slot |
| `recommendations` | 🔨 does not exist |
| `typeahead_panel` | 🔨 does not exist |

A page carries **several** widgets, including more than one `boost_bury`. Composition among them is
ordered within a zone.

### 2.5 Templates are code; pages are data

```
PageTemplate   (git, versioned, deployed)
   type        search | plp | pdp | category | typeahead
   zones       ordered, template-specific
   allowed     which widget types may go in each zone

Page           (Postgres, runtime-editable)
   trigger     page_type + nav_state + profile
   template    which template it fills
   zones       widget instances, ordered
   schedule    start_time · end_time
   status      draft | active | archived
```

A template is a Lego baseplate: it declares the slots and what may be snapped into them. The
business composes; it cannot invent a slot. This is the workspace-versus-locked split, and it is
what stops a PDP being offered a search-results grid.

### 2.6 Scheduling and status are on the page

`status = active` and `start_time <= now <= end_time` are **filters on candidacy**, applied before
resolution. A scheduled page that is not yet live simply does not participate in the walk, so the
next-deepest candidate wins naturally. No special casing.

---

## 3. What is kept from phase 1

Phase 1 is not wasted. Its mechanisms survive unchanged:

- **typed cartridge schemas** — become widget schemas
- **`CartridgeRegistry`** — becomes the widget registry; the `register()` extension point is exactly
  right, and now carries template affinity
- **`PageRepository` Protocol** — unchanged
- **`PostgresPageStore`** — gains trigger, template, schedule and status columns
- **`PageStage`** — its job narrows: it no longer takes `page_id` from the request, it consumes
  whatever `PageResolver` selected

What changes is **how a page is chosen**, which sits upstream of all of it.

## 4. What is removed

- **`RuleEngine` cross-rule composition, `priority`, `exclusive` groups.** Replaced by
  deepest-wins resolution. Keeping both means maintaining two mental models permanently.
- **`Effect` kinds `pin`, `bury`, `boost`** — become widget types.
- **`page_id` on the request.** The system resolves the page; the client does not name it.
- **A separate experimentation platform (GrowthBook).** A/B is two pages differing by profile.
  Assignment happens upstream. We receive a segment and trigger on it.
- **A separate personalisation phase.** It is the `profile` trigger dimension.

`redirect`, `filter` and `content` effects need a decision: `redirect` is arguably a page-level
property rather than a widget, since it short-circuits rendering entirely. **Open.**

---

## 5. SEO URL resolution — required, but not a blocker

Endeca owned URL semantics: the storefront did not say what page it was on, the platform worked it
out. Full scope is bidirectional — inbound URL → nav_state, and outbound generation of every
refinement, facet and canonical link, plus 301s when URLs change.

**It is not on the critical path for `PageResolver`.** The storefront can pass `page_type` and
`nav_state` directly at first. Build the resolver against that, and add URL resolution as its own
piece. Coupling them delays the thing that proves the model.

---

## 6. Build order

```
1  PageResolver               trigger match + fallback chain + diag.  THE SPINE.
2  Widget model unification   nav, results, boost/bury, pinned become widgets
3  Templates                  per-type zones and allowed widgets
4  Schedule + status          four columns on Page, filtered before resolution
5  Event capture              query_id join key, position mandatory
6  SEO URL resolution         inbound and outbound
7  Wagtail content hydration  content_id, once the page model is settled
```

**1 is first because it is testable with none of the others** — no UI, no URL resolution, no
events. If the model is wrong, that is where it shows, cheaply.

**5 is required by the authoring model, not by reporting.** A/B lives in the trigger, so the
merchandiser expects to see which variant won. Both Gemini consults missed this: one said events
were day-one, the other said months 9–12, and neither knew that A/B is segment-triggered.

---

## 7. Answered 2026-08-13 (Ajay)

### 7.1 `nav_state` matching has MODES, not a boolean

Not exact-versus-prefix. It mirrors the query match modes already in the product:
**exact · partial · any**. A page's trigger declares which mode it matches under.

```
trigger nav_state = mens > shoes

  exact    matches ONLY mens>shoes
  partial  matches mens>shoes and anything beneath it (mens>shoes>running)
  any      matches any path CONTAINING these segments
```

This is a real change to `candidates()`, which today generates exact keys only and
looks each one up. Under modes the store must be QUERIED for matching triggers
rather than probed key by key, because `partial` and `any` cannot be enumerated
from the request alone.

🔴 **Still needs pinning down before implementation:** the precedence between a
deep `exact` page and a shallow `partial` one, and whether `any` is ordered by
how many segments matched. Depth-wins is defined for exact keys; it is not yet
defined across modes.

### 7.2 `redirect` is a PAGE PROPERTY, not a widget

Confirmed. It short-circuits rendering entirely, so it never behaved like a
widget, and the palette is the wrong place for it. It belongs on the page form
beside status and schedule.

### 7.3 Widget content: inline AND by reference — BOTH

A `banner` may carry its copy inline, or reference CMS content. Both are
supported; neither replaces the other.

Consequence for the field design: every content-bearing widget needs a source
discriminator, not two rival schemas. Roughly:

```
{"type": "banner", "source": "inline",    "headline": "...", "cta_url": "..."}
{"type": "banner", "source": "reference", "content_id": "wagtail:42"}
```

The inline form is what phase 1 already ships. The reference form is what phase
4 adds, and because it is a discriminated union rather than a migration, no
existing page has to be rewritten when it lands.

### 7.4 Profiles are managed from the admin

Segments are integrated and manageable from the admin window, so the workbench
holds a real list rather than free text. The profile dropdown in the context bar
reads from it. Whether that list is authored there or synced from the commerce
platform and merely displayed is not yet stated.

## 8. Still open

1. **`filter` effect** — widget or page property? `redirect` is settled (§7.2); `filter` is not.
2. **Type-ahead as a template.** It is a surface with widgets, but its latency budget is a few
   milliseconds. Does it go through the same resolver, or a precomputed path?
3. **How is `nav_state` matched against a page's trigger** — exact path equality, or prefix? The
   walk implies exact match at each level, but a page trigger of `mens > *` may have existed.
4. **SEO URL rule authoring.** Who defines the patterns, and are they per template?
5. **Segment sync.** How does a `profile` reach us — request header, token claim, or a synced
   table we look up? Affects both latency and trust.

---

## 8. What this document does not claim

Nothing here is built. §2 is a design derived from `endeca-behaviour-model.md`, which is itself a
record of one practitioner's experience of one deployment. Where a second Endeca customer differs,
the model is wrong and this design inherits that. The cheapest test is §6 item 1: build the
resolver, put a real trigger set in front of a merchandiser who used Endeca, and ask whether the
page that renders is the one they expected.
