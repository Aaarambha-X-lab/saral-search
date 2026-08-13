# Merchandiser Workbench — phased implementation

Status: **design, not started.** 2026-08-13.

## D0 — The workbench lives INSIDE the CMS (Ajay)

All merchandiser screens are built inside Wagtail. There is no separate React
application.

**This overrides the DeepSeek consult** (`2026-08-13_deepseek_01`, §C10), which
recommended standalone React/Vite and rejected Wagtail on the grounds that
"Django admin is form-based, not suited for drag-drop/tree/timeline".

That objection is about *stock Django admin*, and it is correct about stock
Django admin. It is not correct about Wagtail, which ships its own admin
framework — custom views, a page explorer, `ModelAdmin`/snippets, a hooks
system, and its own JS build for editor widgets. The consult judged on technical
fit for widgets and underweighted the product argument, which is the one that
decides it:

- **One tool.** A merchandiser who must switch between a CMS for banner copy and
  a separate app for placement will treat the second one as someone else's
  problem. Endeca's Experience Manager was one surface; two is a regression.
- **One login, one permission model, one audit trail.** We have no real
  authentication yet; adding a second front end doubles that debt before it is
  paid once.
- **One deployment surface** into an air-gapped VPC. Static React artifacts are
  not hard, but they are a second thing to build, version, and serve.

**The cost, stated plainly:** the drag-and-drop page editor (Phase 3) is the one
screen that genuinely fights Wagtail's grain. It will need a custom Wagtail
admin view with our own JS, not a `ModelAdmin` form. Everything before Phase 3
sits comfortably inside Wagtail. If Phase 3 turns out to be a fight, the escape
hatch is to embed a small bundle in that one view — not to move the whole
workbench out.

---

## Phases

Ordered so each ships something usable, and so the riskiest assumption is tested
first with the least code.

### Phase 1 — Resolution Inspector (read-only)

*"Why is this page showing?"* Input: page_type, nav_state, profile, date.
Output: the candidate walk, which won, and why.

- Backend **already exists**: `GET /pages/resolve` returns `considered`,
  `matched`, `reason`, `page`.
- One Wagtail admin view. No models, no forms, no saving.
- Read-only, so no drag-drop and no tree — this phase does not test the Wagtail
  decision at all, which is deliberate.

**Why first:** it de-risks the trigger model, which everything else stands on.
If the walk is wrong, this is the cheapest possible place to find out. It is
also the demo-winning screen — Endeca never explained itself — and it teaches
depth-wins by showing it rather than by documenting it.

**Done when:** a merchandiser who used Endeca can be shown three configured
triggers and confirm the page that resolves is the one they expected.

### Phase 2 — Trigger Tree (read + navigate)

The nav_state hierarchy as a tree, with each node marked *configured here* or
*inherited from `<ancestor>`*.

- Wagtail's page explorer is a tree UI, but it explores *Wagtail pages*, not our
  trigger space. Build a custom view; borrow the interaction, not the model.
- Most nodes have no page of their own. Default to showing only configured nodes
  plus their ancestors, with search to jump to any path.
- Clicking a node opens the Inspector for it. Phases 1 and 2 compose.

### Phase 3 — Page Editor (Lego)

Template declares the slots; the business snaps widgets in.

- Invalid widget/slot combinations must be **impossible**, not merely rejected:
  the palette shows only what the template allows in the focused slot.
- This is the phase that fights Wagtail. Custom admin view plus our own JS.
- Requires templates to exist as code first (see Phase 3a).

**Phase 3a — Templates.** Per page_type: ordered zones and allowed widget types,
defined in git. Needed before the editor has anything to constrain against.

### Phase 4 — Preview

Render the resolved page as a shopper would see it, with a **date picker and a
profile picker**, because both are triggers.

- Answers "on 12 December, for segment `test_a`, at `mens > shoes`, what
  renders?" — which is how a scheduled campaign and an A/B variant are both
  verified.
- Depends on Phase 1 (resolution) and Phase 3 (something worth previewing).

### Phase 5 — Query Health

Zero-result and low-volume-no-click queries. Reportedly the first thing a
merchandiser checks each Monday.

- Day one, with no event capture, we can only show **zero-result queries from
  query logs**. That is still worth shipping: measured against real traffic,
  133 of 191 queries returned nothing before the match-mode fix.
- Everything CTR-shaped waits for event capture. Do not fake it.

---

## Sequencing note

Phases 1 and 2 are read-only and do not exercise the Wagtail decision. Phase 3
does. That ordering is deliberate: by the time we find out whether Wagtail
fights us, the trigger model will already be validated, and the escape hatch
(embed a bundle in one view) will be a local change rather than a rewrite.

## Open

1. Does the Inspector need to run **without** authentication for demos, given
   auth is still a spoofable header?
2. Where do Wagtail's own content pages (banner copy, images) meet our widget
   payloads — a widget referencing a Wagtail page by id, or copied at publish?
   This is the `content_id` question and it is unresolved.
3. Phase 5 needs query logging, which does not exist either. Smaller than full
   event capture, but not free.
