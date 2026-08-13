# Merchandiser Workbench — every screen, every field

Status: **design.** 2026-08-13. Companion to `2026-08-13-merchandiser-workbench-phases.md` (D0: all
of this lives inside Wagtail) and `2026-08-12-page-resolution-design.md` (the model).

**No silos.** Every screen below shares one object graph — trigger, page, widget, template — and
every screen links into the others. A screen that cannot be reached from the screen a merchandiser
is already on does not get used. Cross-links are specified per screen, and they are requirements,
not decoration.

---

## 0. The shared spine

Six things every screen reads from or writes to. Defined once, here, so no screen invents its own.

| Object | Fields | Owned by |
|---|---|---|
| **Trigger** | `page_type` · `nav_state[]` · `profile` | derived from URL + request |
| **Page** | `trigger` · `template` · `zones{}` · `status` · `start_time` · `end_time` | database |
| **Widget** | `type` + its own typed fields | database, inside a page |
| **Template** | `page_type` · `zones[]` · `allowed_widgets{zone: [types]}` | git |
| **Resolution** | `considered[]` · `matched` · `reason` · `page` | computed per request |
| **Segment** | `profile` id + label | synced from the commerce platform |

**Global context bar** — present on every screen, one component, one piece of state:

```
[ Tenant ▾ acme ] [ Site ▾ US ] [ As-of ▾ now ] [ Profile ▾ none ]      [ ? Why ]
```

`As-of` and `Profile` are not preview-only toggles. They are **triggers**, so they change what every
screen shows: which pages are live in the tree, which page the inspector resolves, what preview
renders. Changing them anywhere changes them everywhere. This is the single most important
anti-silo decision in this document.

---

## S1 · Resolution Inspector — *"why is this page showing?"* ✅ BUILT

Phase 1. Read-only. Backend `GET /pages/resolve`.

**Inputs:** `tenant` · `site` · `page_type` (select) · `nav_state` (`a > b > c`) · `profile` ·
`as-of` *(to add — currently resolves at now)*

**Output — the walk, three distinct states:**

```
·  category:mens>shoes>running@   depth 3 · not configured, or not live
·  category:mens>shoes@           depth 2 · not configured, or not live
✓  category:mens@                 depth 1 · RENDERS
   category:@                     depth 0 · never reached
```

"not configured" and "never reached" are different answers to *"why is my page not applying"*.
Collapsing them is the confusion this screen exists to remove.

⚠️ **Gap to close:** a skipped candidate currently reads *"not configured, or not live"* — an
either/or. The API must distinguish **absent** from **present but draft/expired**, because the fix
differs: create a page, versus publish the one that exists.

**Links out:** each candidate row → S2 at that node · winner → S3 (edit) and S5 (preview) ·
`reason` → S6 if the winner was chosen because a deeper page was out of schedule.

---

## S2 · Trigger Tree — the navigation hub

Phase 2. The `nav_state` space is a tree and most nodes have no page of their own.

```
category ▾                                     ● configured   ○ inherits
└ ● default                                    3 widgets · active
  └ ● mens                                     4 widgets · active
    ├ ● shoes                                  6 widgets · active   ⏱ ends 31 Dec
    │ ├ ○ running          → inherits mens>shoes
    │ └ ● trail            2 widgets · DRAFT   ⚠ never published
    └ ○ shirts             → inherits mens
```

**Per-node fields:** `nav_state` label · configured/inherited mark · effective source (which
ancestor it falls back to) · widget count · `status` · schedule badge · profile variants count

**Fields for the tree itself:** `page_type` selector (a tree per surface) · search box (jump to any
path) · filter `show: configured only | all | drafts | scheduled | has profile variants`

**Default view: configured nodes plus their ancestors.** A retailer has thousands of category
paths and a handful of configured pages; rendering the full taxonomy is unusable and, worse,
hides the few nodes that matter.

**Links out:** node → S1 (resolve here) · node → S3 (edit or create) · node with variants → S4 ·
scheduled node → S6

---

## S3 · Page Editor — Lego

Phase 3. The template is the baseplate; the business snaps widgets into slots.

```
┌ TEMPLATE: category ──────────────┬ PALETTE ───────────────┐
│ ▸ header      [banner]           │ allowed in "main":     │
│ ▸ left_nav    [guided_navigation]│  ▫ search_results      │
│ ▸ main        [search_results]   │  ▫ pinned_products     │
│               [pinned_products]  │  ▫ boost_bury          │
│               [boost_bury ×2]    │  ▫ product_carousel    │
│ ▸ rail        (empty)            │                        │
│ ▸ footer      [rich_text]        │  greyed: banner —      │
└──────────────────────────────────┴  not allowed in main   ┘
```

**Page-level fields:** `page_type` (locked after create) · `nav_state` (locked; changing it is a
different page) · `profile` · `template` · `status` · `start_time` · `end_time`

**Invalid combinations must be impossible, not rejected.** The palette shows only what the
template allows in the focused slot. A merchandiser should never be able to author a 422.

**Links out:** header shows the resolution context and links to S1 · Preview button → S5 with the
current draft · schedule fields → S6

---

## S4 · Widget configuration — the field designs

Each widget type is a form. These are the actual fields; they are the Pydantic models already in
`experience/model.py`, so this screen and the API cannot drift.

| Widget | Fields | Validation shown inline |
|---|---|---|
| `banner` | `headline` * · `image_url` · `cta_url` · `cta_label` | headline required |
| `rich_text` | `html` * | non-empty |
| `product_carousel` | `title` * · `doc_ids[]` * | at least one product |
| `pinned_products` | `doc_ids[]` * (ordered, drag to reorder) | at least one |
| `boost_bury` | `field` * · `value` * · `factor` * | **factor ≠ 1.0** — a no-op that looks configured |
| `guided_navigation` | 🔨 `fields[]` · `max_refinements` · `order` | not built |
| `search_results` | 🔨 `rows` · `sort_stack` · `fusion_mode` | not built |
| `recommendations` | 🔨 `strategy` · `count` | not built |
| `typeahead_panel` | 🔨 `sections[]` · `limit_per_section` | not built |

`doc_ids` needs a product picker, not a text box — a merchandiser typing `acme!US!B07X3Y6B1V` by
hand is the failure mode that kills the migration. The picker searches the live index and shows
title + image + availability.

**Links out:** every `doc_ids` picker → the search console, scoped to this tenant and site.

---

## S5 · Preview

Phase 4. Renders the resolved page as a shopper would see it.

**Fields:** `as-of` date-time (from the context bar) · `profile` (from the context bar) ·
`nav_state` · `page_type` · toggle `draft included | published only`

Answers *"on 12 December, for segment `test_a`, at `mens > shoes`, what renders?"* — which is how a
scheduled campaign and an A/B variant are both verified. One screen, two features, because in this
model they are the same mechanism.

**Side panel: the resolution that produced this preview** — the same component as S1, not a
reimplementation.

---

## S6 · Schedule timeline

Phase 4. Several pages at different depths may be scheduled to overlap; the tree cannot show time.

```
mens>shoes         ████████████████░░░░░░░░  ends 31 Dec
mens>shoes@test_a      ██████░░░░░░░░░░░░░░  1–14 Dec
mens               ████████████████████████  always
                   └──────┬──────┘
                     12 Dec: mens>shoes@test_a renders for test_a,
                             mens>shoes for everyone else
```

**Fields:** date range · `page_type` · subtree root · rows = pages · a scrubber that drives the
context bar's `as-of`

**Links out:** scrubbing changes `as-of` globally, so S2 and S1 update with it. That is the point:
the timeline is not a separate report, it is a time control for the whole workbench.

---

## S7 · Query Health

Phase 5. Reportedly the first thing a merchandiser opens on Monday.

**Day one, with no event capture, only from query logs:**

| Column | Source |
|---|---|
| query | log |
| count | log |
| results returned | log |
| match mode used, and whether the strict pass fell back | `diag.notes.match_fallback` |
| page that resolved | `diag.notes.page_resolution.matched` |

Zero-result queries are not an edge case: measured against real traffic, **133 of 191** returned
nothing before the match-mode fix.

🔴 **Everything CTR-shaped waits for event capture.** Do not show a CTR column filled with nulls or
zeros; an empty metric reads as "zero clicks", not as "not measured".

**Links out:** a zero-result query → synonym editor (S8) prefilled · → S1 with that query's trigger

---

## S8 · Rules & Synonyms (exists as API, no UI)

Synonyms: `terms[]` · `expansion` (equivalent | one_way) · `source` · `enabled`
Rules: conditions · effects · priority · group · exclusive

⚠️ **This screen is deliberately last, and may never be built as specced.** Rules are being
replaced: `pin`/`bury`/`boost` are already widget types (S4), and `RuleEngine`'s cross-rule
composition contradicts the page model. Building a rules UI now would teach merchandisers a mental
model we are removing. Synonyms are unaffected and do need a screen.

---

## S9 · Search Console ✅ EXISTS

Developer/QA. Query in, layout and full `diag` out. Not a merchandiser screen, but it is where the
product picker in S4 borrows its search, so it stays.

---

## Build order

| Phase | Screens | Exercises the Wagtail decision? |
|---|---|---|
| 1 | S1 Inspector | no — read-only |
| 2 | S2 Trigger Tree | no |
| 3a | Templates in git | — |
| 3 | S3 Editor + S4 widget forms | **yes** |
| 4 | S5 Preview + S6 Timeline | partly |
| 5 | S7 Query Health | no |
| — | S8 Synonyms; rules deferred | no |

S1 and S2 are read-only and do not test whether Wagtail fights us; S3 does. By then the trigger
model is validated and the escape hatch is one embedded bundle, not a rewrite.

---

## Open

1. **S1 must distinguish absent from not-live.** Needs an API change; it is the one gap in a screen
   already shipped.
2. **Product picker (S4)** — searches the live index, but a draft page may reference a product that
   is later deindexed. Validate at publish, or warn at render?
3. **Where Wagtail content meets widget payloads** — does `banner` hold its copy inline, or
   reference a Wagtail page by id? This is the unresolved `content_id` question and it blocks S4's
   final field list for `banner` and `rich_text`.
4. **Segment list (S0 context bar)** — profiles are synced from the commerce platform. Do we hold a
   local list to populate the dropdown, or is it free text until a sync exists?
