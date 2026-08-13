# DeepSeek consult

- Date: 2026-08-11
- Model: deepseek-v4-flash (non-thinking)
- finish_reason: stop
- Output chars: 28195
- Usage: {'prompt_tokens': 1956, 'completion_tokens': 6651, 'total_tokens': 8607, 'prompt_tokens_details': {'cached_tokens': 0}, 'prompt_cache_hit_tokens': 0, 'prompt_cache_miss_tokens': 1956}

---

# SaralSearch Merchandiser Workbench — Design Document

## A. The Workbench

### A1. Screens by Go-Live

**Day One (must ship):**
1. **Trigger Tree** — the navigation hierarchy with inheritance visualization
2. **Page Editor** — widget composition within template slots
3. **Resolution Inspector** — the "why this page" diagnostic
4. **Schedule Calendar** — temporal view of page candidacy

**Day Two (can wait 2-4 weeks):**
5. **Preview Frame** — date/profile simulation
6. **Query Health** — zero-result and low-relevance monitoring
7. **Template Manager** — developer-facing slot/widget configuration

---

### A2. The Trigger Tree

**Problem:** Thousands of category paths, 90%+ with no configured page. Need to show inheritance without drowning in empty nodes.

**Solution: "Configured Density" tree with lazy expansion and inheritance badges.**

```
┌─────────────────────────────────────────────────────────────────┐
│  TRIGGER TREE                                    [search] [filter]│
├─────────────────────────────────────────────────────────────────┤
│  ▼ ROOT (default)                          ● ACTIVE  [edit]     │
│    ▼ mens                                    ● ACTIVE  [edit]     │
│      ▼ shoes                                 ○ INHERIT [view]    │
│        ▼ running                             ● ACTIVE  [edit]     │
│          ├ trail                             ○ INHERIT [view]    │
│          └ track                             ○ INHERIT [view]    │
│        ▼ casual                              ○ INHERIT [view]    │
│      ▼ apparel                               ○ INHERIT [view]    │
│        ▼ jackets                             ● DRAFT   [edit]    │
│    ▼ womens                                  ○ INHERIT [view]    │
│      ▼ shoes                                ● SCHEDULED [edit]   │
│        ▼ running                            ○ INHERIT [view]    │
│    ▼ kids                                   ○ INHERIT [view]    │
│  ─────────────────────────────────────────────────────────────  │
│  LEGEND:  ● = configured here   ○ = inherits from parent        │
│           [view] = read-only, shows resolved page               │
│           [edit] = opens Page Editor                            │
└─────────────────────────────────────────────────────────────────┘
```

**Key interactions:**
- **Lazy expansion**: Only expand nodes with configured pages or children with configured pages. Empty subtrees collapse to a single "—" line.
- **Inheritance badge**: `○ INHERIT` nodes show the resolved page's source in a tooltip: "Inherits from `mens` (depth 1)"
- **Density indicator**: Right-edge vertical bar shows config density (green = well-configured, red = sparse)
- **Click behavior**: Click node → opens Resolution Inspector (not editor). Edit button is explicit.

**Why this works:** Merchandisers think in "where do I need to intervene," not "what's the full tree." The tree surfaces gaps (red density) and inheritance chains without requiring mental traversal.

---

### A3. Page Editor

**Problem:** Template declares slots and allowed widget types. Business must compose without violating constraints.

**Solution: Slot-anchored palette with type-filtered drag-and-drop. Invalid drops are impossible, not rejected.**

```
┌─────────────────────────────────────────────────────────────────────┐
│  PAGE EDITOR — mens > shoes > running                    [SAVE] [PUBLISH]│
├─────────────────────────────────────────────────────────────────────┤
│  STATUS: ● ACTIVE    SCHEDULE: [2024-01-01] → [2024-12-31]          │
│  PROFILE: [all] (default)                                           │
├─────────────────────────────────────────────────────────────────────┤
│  ┌─ TEMPLATE: "Standard PLP" ─────────────────────────────────────┐ │
│  │  SLOT: LEFT NAV (allowed: guided_navigation)                  │ │
│  │  ┌──────────────────────────────────────────────────────────┐ │ │
│  │  │ [guided_navigation]  "Left Nav"                          │ │ │
│  │  │   - Categories: mens > shoes > running                   │ │ │
│  │  │   - Facets: brand, size, color                          │ │ │
│  │  └──────────────────────────────────────────────────────────┘ │ │
│  │                                                              │ │
│  │  SLOT: MAIN (allowed: banner, rich_text, product_carousel,   │ │
│  │         pinned_products, boost_bury, search_results)         │ │
│  │  ┌──────────────────────────────────────────────────────────┐ │ │
│  │  │ [banner] "Holiday Sale"                                  │ │ │
│  │  │   Image: /assets/holiday.jpg                             │ │ │
│  │  │   Link: /sale                                             │ │ │
│  │  ├──────────────────────────────────────────────────────────┤ │ │
│  │  │ [boost_bury] "Boost Adidas, Bury Nike"                   │ │ │
│  │  │   Boost: brand=adidas ×1.5                               │ │ │
│  │  │   Bury: brand=nike ×0.5                                  │ │ │
│  │  ├──────────────────────────────────────────────────────────┤ │ │
│  │  │ [search_results] "Default Results"                       │ │ │
│  │  │   Sort: relevance                                        │ │ │
│  │  └──────────────────────────────────────────────────────────┘ │ │
│  │                                                              │ │
│  │  SLOT: RAIL (allowed: recommendations, rich_text)            │ │
│  │  ┌──────────────────────────────────────────────────────────┐ │ │
│  │  │ [recommendations] "Similar Products"                     │ │ │
│  │  │   Source: view-similar                                    │ │ │
│  │  └──────────────────────────────────────────────────────────┘ │ │
│  └────────────────────────────────────────────────────────────────┘ │
├─────────────────────────────────────────────────────────────────────┤
│  WIDGET PALETTE (filtered by selected slot)                        │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐                  │
│  │ banner      │ │ rich_text   │ │ carousel    │                  │
│  │ (drag me)   │ │ (drag me)   │ │ (drag me)   │                  │
│  └─────────────┘ └─────────────┘ └─────────────┘                  │
│  (Palette only shows widgets allowed in the currently focused slot)│
└─────────────────────────────────────────────────────────────────────┘
```

**Preventing invalid combinations:**
- **Palette filtering**: When a slot is focused, the palette greys out disallowed widget types. Drag source is disabled, not rejected.
- **Slot drop zones**: Only valid slots highlight on drag-over. Invalid slots show a "no-entry" cursor.
- **Schema validation**: On drop, the widget's JSON schema is validated against the slot's allowed types. Mismatch = drop never initiates.
- **Template lock**: Slots are fixed; merchandisers cannot add/remove slots. Only developers change templates (in git).

**Interaction details:**
- Click a widget → inline property editor (JSON schema form, not raw JSON)
- Drag to reorder within slot (up/down arrows also available for accessibility)
- Widgets have a "remove" affordance, but slot itself is permanent

---

### A4. Preview Frame

**Problem:** Merchandiser needs to verify "on 12 December, for segment test_a, at mens>shoes, what renders?"

**Solution: Dedicated preview screen with explicit trigger inputs and live resolution.**

```
┌─────────────────────────────────────────────────────────────────────┐
│  PREVIEW — What renders when?                                       │
├─────────────────────────────────────────────────────────────────────┤
│  TRIGGER INPUTS:                                                    │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌────────────┐ │
│  │ SITE         │ │ NAV STATE    │ │ PROFILE      │ │ DATE       │ │
│  │ [us_main   ▼]│ │ [mens>shoes ▼]│ │ [test_a    ▼]│ │ [2024-12-12]│ │
│  └──────────────┘ └──────────────┘ └──────────────┘ └────────────┘ │
│                                                                     │
│  RESOLUTION RESULT:                                                 │
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │ MATCHED: category:mens>shoes@test_a  (depth 2, profile match)  │ │
│  │ CONSIDERED:                                                     │ │
│  │   ✓ category:mens>shoes@test_a  → ACTIVE, in schedule          │ │
│  │   ✓ category:mens>shoes@        → ACTIVE, but profile mismatch │ │
│  │   ✓ category:mens@              → ACTIVE, but depth 1 < 2      │ │
│  │   ✓ category:@                  → ACTIVE, but depth 0 < 2      │ │
│  │ REASON: First live page in walk at depth 2 with profile match  │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  RENDERED PAGE (live preview):                                      │
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │  ┌─────────┐  ┌──────────────────────────────────────────────┐ │ │
│  │  │ LEFT    │  │  BANNER: "Holiday Sale — 20% off"            │ │ │
│  │  │ NAV     │  │  ──────────────────────────────────────────  │ │ │
│  │  │ • Shoes │  │  PRODUCT GRID (boosted: adidas first)        │ │ │
│  │  │ • Run   │  │  [adidas shoe] [adidas shoe] [nike shoe]     │ │ │
│  │  │ • Trail │  │  [adidas shoe] [nike shoe]   [nike shoe]     │ │ │
│  │  └─────────┘  └──────────────────────────────────────────────┘ │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  [OPEN IN NEW TAB] [COPY RESOLVE URL]                               │
└─────────────────────────────────────────────────────────────────────┘
```

**Key design decisions:**
- **Date picker defaults to "now"** — merchandisers usually want current state
- **Profile picker is a dropdown** — populated from synced segments, not free-text
- **Resolution result is always visible** — not hidden behind a "debug" toggle. This is the trust-builder.
- **Live preview** renders the actual composed page (via iframe to the resolve endpoint with the trigger params)

---

### A5. Resolution Inspector ("Why is this page showing?")

**Problem:** Endeca never explained itself. This screen is the differentiator.

**Solution: A dedicated inspector that shows the full decision walk with visual depth indicators.**

```
┌─────────────────────────────────────────────────────────────────────┐
│  RESOLUTION INSPECTOR — mens > shoes > running                      │
├─────────────────────────────────────────────────────────────────────┤
│  QUERY: GET /pages/resolve?site=us_main&page_type=plp              │
│         &nav_state=mens>shoes>running&profile=test_a               │
│                                                                     │
│  DECISION WALK (top to bottom):                                     │
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │ DEPTH 3: mens>shoes>running + test_a                           │ │
│  │   STATUS: ✗ NO PAGE (not configured)                           │ │
│  │   ─────────────────────────────────────────────────────────    │ │
│  │ DEPTH 3: mens>shoes>running (no profile)                       │ │
│  │   STATUS: ✗ NO PAGE (not configured)                           │ │
│  │   ─────────────────────────────────────────────────────────    │ │
│  │ DEPTH 2: mens>shoes + test_a                                   │ │
│  │   STATUS: ✓ FOUND — ACTIVE, in schedule                        │ │
│  │   PAGE: "Shoes — Test A Variant" (ID: 4821)                    │ │
│  │   ─────────────────────────────────────────────────────────    │ │
│  │ DEPTH 2: mens>shoes (no profile)                               │ │
│  │   STATUS: ✗ SKIPPED — profile mismatch (test_a ≠ all)          │ │
│  │   ─────────────────────────────────────────────────────────    │ │
│  │ DEPTH 1: mens (no profile)                                     │ │
│  │   STATUS: ✗ SKIPPED — depth 1 < winning depth 2                │ │
│  │   ─────────────────────────────────────────────────────────    │ │
│  │ DEPTH 0: default                                               │ │
│  │   STATUS: ✗ SKIPPED — depth 0 < winning depth 2                │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  WINNER: category:mens>shoes@test_a                                 │
│  REASON: First live page in the walk at depth 2, profile match      │
│                                                                     │
│  ACTIONS:                                                           │
│  [EDIT WINNING PAGE] [VIEW ALL PAGES AT THIS PATH]                  │
│  [SIMULATE WITHOUT PROFILE] [SIMULATE WITH DIFFERENT DATE]          │
└─────────────────────────────────────────────────────────────────────┘
```

**Why this wins demos:** It makes the invisible algorithm visible. Merchandisers can see *exactly* why their `mens` page didn't apply — because a deeper page won. The "SKIPPED — depth 1 < winning depth 2" line teaches the model without a manual.

---

## B. Hard UX Problems

### B6. Teaching Depth-Wins Without a Manual

**Problem:** Merchandisers expect priority numbers. Depth is derived.

**Solution: Visual depth ladder + "why not" explanations.**

**In the Trigger Tree:**
```
  DEPTH LADDER (always visible in editor):
  ┌─────────────────────────────────┐
  │ 3  mens>shoes>running  ● YOU ARE HERE │
  │ 2  mens>shoes           ○ parent      │
  │ 1  mens                 ○ grandparent │
  │ 0  default              ○ fallback    │
  └─────────────────────────────────┘
```

**When someone asks "why didn't my mens page apply?":**
- The Resolution Inspector already shows it: "SKIPPED — depth 1 < winning depth 2"
- Add a **tooltip on the depth number**: "Deeper paths always win. `mens>shoes` beats `mens` because it's more specific."

**In the editor, when saving a page at depth 1:**
```
  ⚠ WARNING: This page at depth 1 will NOT apply to deeper paths
  (e.g., mens>shoes) unless those paths have no page of their own.
  Deeper pages always win. [UNDERSTOOD]
```

**Key principle:** Never show a priority field. The UI *shows* the depth ladder and *explains* the consequence, but never offers a "priority" input.

---

### B7. Presenting A/B Testing Honestly

**Problem:** No events, no measurement. Can't imply a dashboard that doesn't exist.

**Solution: Frame it as "profile variants," not "experiments." Show configuration, not results.**

```
┌─────────────────────────────────────────────────────────────────────┐
│  PAGE VARIANTS — mens>shoes                                         │
├─────────────────────────────────────────────────────────────────────┤
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │ VARIANT A (default)                    STATUS: ● ACTIVE        │ │
│  │   Profile: all (no profile filter)                             │ │
│  │   Widgets: banner, search_results, boost_bury                  │ │
│  │   [EDIT] [DUPLICATE] [ARCHIVE]                                 │ │
│  ├─────────────────────────────────────────────────────────────────┤ │
│  │ VARIANT B (test_a)                       STATUS: ● ACTIVE      │ │
│  │   Profile: test_a (synced from CRM)                            │ │
│  │   Widgets: banner (different), search_results, boost_bury      │ │
│  │   [EDIT] [DUPLICATE] [ARCHIVE]                                 │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  NOTE: Variants are selected by profile assignment in your          │
│  commerce platform. SaralSearch does not split traffic or           │
│  measure conversion. Configure variants here; measure elsewhere.    │
└─────────────────────────────────────────────────────────────────────┘
```

**Key design decisions:**
- **No "experiment" terminology** — it's "variants" or "profile-specific pages"
- **Explicit disclaimer** — the note box is always visible, not in a tooltip
- **No traffic split UI** — because there isn't one. The profile assignment happens upstream.
- **Duplicate button** — makes creating a variant a one-click operation (copy page, change profile)

---

### B8. Visualizing Scheduled Pages

**Problem:** Multiple pages at different depths, overlapping schedules. Need to see "what renders on 12 December."

**Solution: Timeline view with depth rows and "active window" highlighting.**

```
┌─────────────────────────────────────────────────────────────────────┐
│  SCHEDULE TIMELINE — mens subtree                                   │
├─────────────────────────────────────────────────────────────────────┤
│  DEPTH 3: mens>shoes>running                                        │
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │ [██████████████████] "Running — Winter"                         │ │
│  │  Jan 1 ──────────── Mar 31                                      │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  DEPTH 2: mens>shoes                                                │
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │ [██████████████████████████████████████████████████████████]    │ │
│  │ "Shoes — Default" (always active)                               │ │
│  │        ┌──────────────────────────────┐                         │ │
│  │        │ [██████████████████] "Shoes — │                         │ │
│  │        │  Holiday"                    │                         │ │
│  │        │  Nov 15 ──── Jan 15          │                         │ │
│  │        └──────────────────────────────┘                         │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  DEPTH 1: mens                                                      │
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │ [██████████████████████████████████████████████████████████]    │ │
│  │ "Mens — Default" (always active)                                │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  ──── TODAY: 2024-12-12 ──────────────────────────────────────────── │
│                                                                     │
│  RESOLVED FOR TODAY:                                                │
│  ✓ mens>shoes>running → "Running — Winter" (depth 3, active)       │
│  ✓ mens>shoes         → "Shoes — Holiday" (depth 2, active)        │
│  ✓ mens               → "Mens — Default" (depth 1, active)         │
│                                                                     │
│  (Click any bar to edit that page's schedule)                       │
└─────────────────────────────────────────────────────────────────────┘
```

**Key design decisions:**
- **Depth rows** — each depth is a horizontal lane, making the "deeper wins" relationship visually obvious
- **Overlapping bars** — shown as stacked segments within the same lane
- **Today marker** — vertical line, with resolved pages listed below
- **Click-to-edit** — clicking a bar opens the page editor with schedule pre-focused

---

### B9. Day-One Query Health (No Events Yet)

**Problem:** Merchandisers check zero-result queries every Monday. We have no clicks.

**Solution: Show what we *can* measure: zero-result rate, query volume, and "fixable" suggestions.**

```
┌─────────────────────────────────────────────────────────────────────┐
│  QUERY HEALTH — Last 7 days                                         │
├─────────────────────────────────────────────────────────────────────┤
│  OVERVIEW:                                                          │
│  ┌──────────────┐ ┌──────────────┐ ┌──────────────┐                │
│  │ 12,483       │ │ 133          │ │ 1.1%         │                │
│  │ queries      │ │ zero-result  │ │ zero-rate    │                │
│  └──────────────┘ └──────────────┘ └──────────────┘                │
│                                                                     │
│  ZERO-RESULT QUERIES (sorted by volume):                            │
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │ QUERY              | VOLUME | LAST SEEN | SUGGESTED ACTION      │ │
│  │────────────────────|────────|───────────|──────────────────────│ │
│  │ "nike air max 270" | 1,204  | today     | [ADD SYNONYM]        │ │
│  │ "running shoes"    | 892    | today     | [CHECK INDEX]        │ │
│  │ "trail shoes"      | 445    | yesterday | [ADD PAGE]           │ │
│  │ "size 14 boots"    | 312    | 2 days    | [CHECK FACETS]       │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  LOW-VOLUME QUERIES (potential typos):                              │
│  ┌─────────────────────────────────────────────────────────────────┐ │
│  │ "nike air max 207" → "nike air max 270" (edit distance 1)      │ │
│  │ [ADD AS SYNONYM] [IGNORE]                                       │ │
│  └─────────────────────────────────────────────────────────────────┘ │
│                                                                     │
│  NOTE: Click data (CTR, conversion) will appear here once           │
│  event capture is enabled. Currently showing query-log metrics only.│
└─────────────────────────────────────────────────────────────────────┘
```

**What we can show day one:**
- Zero-result rate and volume (from query logs)
- Query volume trends (from query logs)
- Suggested actions: "add synonym," "check index," "add page" (heuristic, not ML)

**What must wait for events:**
- CTR, conversion, revenue impact
- "Low CTR despite results" — impossible without impressions/clicks

---

## C. Technology and Delivery

### C10. Build Step vs. Wagtail Admin vs. Something Else

**Recommendation: (a) Accept a build step, ship static React/Vite artifacts.**

**Justification:**

| Option | Pros | Cons | Verdict |
|--------|------|------|---------|
| (a) React/Vite static | Full control, modern UX, testable, air-gap friendly (static files) | Build step needed, but only at dev time; artifacts are static | **Choose this** |
| (b) Wagtail admin | Already in stack, no new infra | Django admin is form-based, not suited for drag-drop/tree/timeline; would fight the framework | Reject |
| (c) Vanilla JS | No build step, consistent with console | Painful for tree/timeline/drag-drop; will become unmaintainable | Reject |

**Air-gap justification:**
- Build happens in CI (developer machine or CI server), artifacts are static HTML/JS/CSS
- Deployment = copy files to Nginx/static server. No npm on production.
- The "no build step" principle was about *runtime* dependencies, not *development* dependencies. We keep runtime dependency-free.

**Architecture:**
```
┌─────────────────────────────────────────────────────────┐
│  DEV (build step):                                      │
│  React + Vite + TypeScript → static/                    │
│                                                         │
│  PROD (air-gapped):                                     │
│  Nginx → /static/merch-workbench/*.js                   │
│  FastAPI serves the static files + JSON API             │
└─────────────────────────────────────────────────────────┘
```

---

### C11. First Screen to Build

**The Resolution Inspector (A5).**

**Why:**
1. **De-risks the core model** — if the trigger walk is wrong, everything else is wrong. The inspector makes the walk visible and testable.
2. **Demo-winning** — Endeca never explained itself. Showing "here's exactly why this page renders" is a differentiator that sells.
3. **Teaches the model** — merchandisers learn depth-wins by *seeing* it, not by reading a manual.
4. **Smallest scope** — it's a read-only screen. No editing, no saving. Can ship in a week.

**Second screen:** Trigger Tree (A2) — because it's the navigation hub.

---

## D. Open Model Questions

### D12. Exact vs. Prefix Wildcard Matching

**Recommendation: Exact only. No prefix wildcards.**

**Argument from merchandiser workflow:**

- **Exact** = predictable. "I configure `mens>shoes` and it applies to `mens>shoes` and nothing else." No surprises.
- **Prefix wildcard** (`mens > *`) = powerful but dangerous. A merchandiser configures "mens" expecting it to apply to all mens paths, but then a deeper page overrides it. The wildcard creates *implicit* behavior that's hard to debug.

**The real need** (apply to all descendants) is already solved by the fallback walk. If you want `mens` to apply to `mens>shoes`, just don't configure `mens>shoes`. The walk handles it.

**Wildcards would add:**
- More resolution logic to debug
- Ambiguity ("does `mens > *` beat `mens>shoes`?")
- Configuration surface area that's rarely used

**Verdict:** Keep exact. The fallback walk already provides inheritance. Wildcards add complexity without solving a real problem.

---

### D13. Redirect: Widget or Page Property?

**Recommendation: Page-level property, but *visually prominent* in the editor.**

**Argument:**

- **As a widget** — inconsistent. Widgets compose; redirect cancels everything. A merchandiser could add a redirect widget *and* a banner, and the banner would never render. Confusing.
- **As a page property** — consistent with status/schedule. It's a page-level behavior, not a composition element.

**Presentation:**
```
┌─────────────────────────────────────────────────────────────┐
│  PAGE PROPERTIES:                                           │
│  STATUS: [● ACTIVE]  SCHEDULE: [2024-01-01 → 2024-12-31]   │
│  REDIRECT: [✓ ENABLED]  TARGET: [/new-location]            │
│                                                             │
│  ⚠ REDIRECT IS ACTIVE — No widgets will render.             │
│  This page will immediately redirect to /new-location.      │
│  [DISABLE REDIRECT]                                         │
└─────────────────────────────────────────────────────────────┘
```

**Key design decision:** The redirect property is *always visible* in the editor, not hidden in a collapsible section. A merchandiser can't accidentally leave a redirect on.

---

## E. What Nobody Asked About

### E14. The "Draft Page That Never Goes Live" Trap

**Problem:** A merchandiser creates a page at `mens>shoes>running`, sets it to DRAFT, and forgets about it. The walk skips it (correctly), but the merchandiser *thinks* it's live because they see it in the tree.

**The sink:** Month three, a merchandiser says "I configured a page for running shoes but it's not showing!" The page is DRAFT. They never published it. They blame the tool.

**Solution (must build):**
1. **Draft indicator is unmissable** — red "DRAFT" badge, not a subtle grey dot
2. **"Unpublished changes" banner** — when a draft page exists at a path that would otherwise inherit, show: "This path has a draft page. It will not render until published."
3. **Publish workflow** — explicit "Publish" button with confirmation: "Publishing will make this page win over all shallower pages at this path."
4. **"What's not live" report** — a weekly email or dashboard view: "You have 3 draft pages that will override inheritance when published."

**Why this matters:** It's not a technical bug; it's a UX failure that erodes trust. The tool must make *state* as visible as *content*.

---

## Prioritized Build Order

| # | Screen | Why | Effort |
|---|--------|-----|--------|
| 1 | Resolution Inspector | De-risks core model, demo-winning | 1 week |
| 2 | Trigger Tree | Navigation hub, shows inheritance | 2 weeks |
| 3 | Page Editor | Core authoring | 3 weeks |
| 4 | Schedule Timeline | Temporal visibility | 1 week |
| 5 | Preview Frame | Verification | 1 week |
| 6 | Query Health | Monday-morning check | 1 week |
| 7 | Template Manager | Developer config | 1 week |

**Total: ~10 weeks for a small team.**
