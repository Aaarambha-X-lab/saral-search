# Workbench design system — design

**Date:** 2026-08-18 · **Status:** DRAFT, awaiting review

## §0 · The problem, measured

The merchandiser workbench reads as an internal tool while the search console reads
as a product. They are the same product.

`workbench.css` is **not amateur** — 138 lines carrying tokens, nav active states,
button variants, badge variants, inspector verdict colours, a lego grid, a sticky
palette and a dialog backdrop. The author cared. The gap is in *detail*, and every
item below was read out of the file or seen in `docs/product/screens/`.

| # | Missing | Evidence | Cost |
|---|---|---|---|
| 1 | A chosen typeface | `font: 14px/1.5 ui-sans-serif, -apple-system, system-ui` | 2 lines |
| 2 | Any `:focus` state | the string `:focus` appears **zero** times in 138 lines | 4 lines |
| 3 | An accent colour | every interactive element is `--ink` (near-black). Nothing says "this is the action" | 3 lines |
| 4 | Styled form controls | `mm/dd/yyyy, --:-- --` renders the OS date widget — the loudest "unstyled" signal in the screenshot | ~15 lines |
| 5 | Hover states | only `.zone .drop.over` exists | 6 lines |
| 6 | A centred container | `.wrap { max-width: 1180px }` with **no `margin: 0 auto`**, so everything hugs the left of a wide screen | **1 line** |
| 7 | Token discipline in templates | inline `style=` — editor 11, health 16, preview 13, readiness 13, timeline 9, facets 5, synonyms 5, tree 2 | template work |
| 8 | Empty-state affordance | `.zone .empty` is muted text; an empty zone looks identical to a filled one | 8 lines |
| 9 | A spacing scale | values run 2,3,4,6,7,8,9,10,12,14,18,20,28,40 — arbitrary | tokens |
| 10 | 🔴 One design language | console is dark/amber/serif+mono, workbench is light/grey/system-sans | the real work |

Items 1, 2, 3, 5 and 6 total roughly **16 lines** and carry most of the perceived
quality.

⚠️ `workbench.css` already claims the opposite of #10 in its own opening comment:
*"Palette carried over from the search console … so the three surfaces read as one
product rather than three."* That claim is currently false. This design makes it
true.

## §1 · Direction — daylight, not a different product

🔴 **The console's aesthetic is already distinctive and already shipped.**

```
--bg:#12110f  --panel:#1a1815  --panel-2:#211e1a  --rule:#2e2a24
--ink:#e8e2d4 --ink-dim:#8d8577 --ink-faint:#5d574d
--amber:#d4a017 --phosphor:#7fb069 --brick:#c1554a --violet:#8b7bb8
Instrument Serif (display) + DM Mono
```

Four surface levels, three ink levels, four semantic accents, and a real font
pairing. It is warm, editorial and memorable — dark charcoal with a brass amber,
serif numerals against monospace data.

**So the palette is not invented here. It is ported.** The workbench becomes the
console's *daylight* counterpart: same typography, same amber, same editorial
restraint, inverted for a screen someone stares at for six hours.

### Rejected: the enterprise-admin look

The obvious move is to copy the GitHub-blue admin aesthetic of comparable tools —
`#0366d6` on `#f8f9fa`, system sans, neutral greys. It reads as professional
immediately.

It is rejected because **it is forgettable**, and because Anvi's console is the one
surface a prospect remembers. Converging on the same grey-blue admin as every other
search console throws that away to solve a problem that sixteen lines of focus
states and a font would have solved anyway.

### What IS taken from the comparison

- **Token count.** A comparable product ships 17 tokens; the workbench has 8. The
  missing ones are the ones that matter: a card surface distinct from the page, a
  third and fourth ink level, and an accent triplet.
- **The focus-ring pattern** — a 3px translucent ring in the accent colour.
- **Zebra striping and row hover** on tables.
- **`button:active { transform: translateY(1px) }`** — one micro-interaction, everywhere.
- **A styled scrollbar.**

### What is deliberately NOT taken

🔴 Retrofitting a theme by matching inline styles —
`[style*="rgba(13,21,38"] { … !important }`. It is how the comparison product
applies its light theme over components written with inline styles. Change one
digit in a component and the override silently stops matching. The workbench keeps
its classes and deletes its inline styles instead (§4).

## §2 · Tokens

```css
:root {
  /* ── surfaces: four levels, warm-neutral, ported from the console ── */
  --paper:      #fbfaf7;   /* page. Warm, not #f8f9fa neutral grey */
  --card:       #ffffff;
  --sunk:       #f4f2ed;   /* zone headers, <pre>, empty states */
  --line:       #e5e1d8;
  --line-firm:  #cfc9bb;   /* hover borders, scrollbar thumb */

  /* ── ink: four levels, up from two ── */
  --ink:        #1c1a17;   /* 16.63 on paper */
  --ink-2:      #4a463f;   /*  8.99 */
  --ink-3:      #6b655a;   /*  5.54 -- labels, meta */
  --ink-4:      #8c8577;   /*  3.51 -- disabled */

  /* ── accent: the console's amber, darkened for light ──
     🔴 MEASURED, and the first four hand-picked values FAILED. The console's
     #d4a017 is 7.94 on its own dark ground and 2.28 on paper. A first attempt
     at #b07500 measured 3.73 on paper and 3.90 under white button text --
     both below AA, both asserted as passing before anyone measured.
     #8a5c00 is 5.57 on paper and 5.81 under white text, so ONE token serves
     both text and button ground. */
  --amber:      #8a5c00;
  --amber-soft: #fdf6e3;   /* amber on it: 5.39 */
  --amber-line: #e0c37a;

  /* ── semantic: the console's own, translated ── */
  --hit:  #0a7f5f;   /* console --phosphor */
  --warn: #a8620a;
  --err:  #b3261e;   /* console --brick */
  --variant: #5b3fa0; /* console --violet; already used by .badge.variant */

  /* ── spacing: a 4pt scale, replacing 2,3,6,7,9,12,14,18,28,40 ── */
  --s1: 4px;  --s2: 8px;  --s3: 12px; --s4: 16px;
  --s5: 24px; --s6: 32px; --s7: 48px;

  --radius: 6px;
  --radius-lg: 10px;
  --focus: 0 0 0 3px rgb(138 92 0 / .22);
  --shadow-card: 0 1px 2px rgb(28 26 23 / .04);
}
```

**Typography.** `Instrument Serif` for display and numerals, `DM Mono` for data and
identifiers — both already loaded by the console — plus one body sans. The serif is
what ties the two surfaces together at a glance.

⚠️ **Self-hosted, not Google Fonts CDN.** The console `@import`s from
`fonts.googleapis.com`. Anvi runs *inside the customer's infrastructure* and its own
positioning is "no data leaves"; a font CDN is an outbound request on every admin
page load and will be raised in a security review. Fonts move to
`static/workbench/fonts/`.

### Contrast is a CONTRACT, not a note

`tests/workbench/test_design_system.py::test_token_contrast` asserts all 16 pairs
above, and `test_white_on_accent_button` asserts the button separately — the accent
as text and the accent as a button ground are different pairs, and asserting only
the first passes while the button is unreadable.

That file was written before any CSS changed and **rejected four values from this
very section**. Nobody notices a 3.7:1 label by looking, because the person choosing
it already knows what it says.

## §3 · Components

| Component | Today | Target |
|---|---|---|
| `.wrap` | `max-width:1180px`, left-hugging | `margin-inline: auto`, `padding: var(--s5) var(--s6) var(--s7)` |
| `.bar` | flat grey strip | `--sunk` ground, `--line` hairline, tenant in serif |
| `.nav` | underline on active | keep; add hover colour and a 120ms border transition |
| `input, select, textarea` | border + radius only | `--card` ground, `--line` border, **`:focus` → `--amber` border + `--focus` ring** |
| `select` | OS arrow | `appearance:none` + inline SVG chevron |
| `input[type=date]` | 🔴 OS widget, `mm/dd/yyyy` | `::-webkit-datetime-edit` styling, mono digits |
| `button` | solid `--ink` | primary `--ink`, **accent `--amber`**, ghost, danger; all with `:hover`, `:focus-visible`, `:active` |
| `.msg` | flat tint | tint + 3px left rule in the semantic colour |
| `.zone` | identical empty or full | empty → dashed `--line-firm`, centred prompt; full → solid, `--card` |
| `.chip` | static | `cursor:grab`, hover lift, `:active` `cursor:grabbing` |
| `.palette .item` | dashed box | same treatment as `.chip`, `.off` at 35% with a reason on hover |
| `table` | unstyled | zebra `--sunk`, hover `--amber-soft`, `th` with a 2px `--line` rule |
| scrollbar | OS | 6px, `--line-firm` thumb |

**Motion.** One rule, applied consistently: `transition: 120ms ease` on colour,
border and transform; `button:active { transform: translateY(1px) }`. Nothing else.
An admin tool that animates is an admin tool that annoys by the fortieth visit.

⚠️ **`prefers-reduced-motion: reduce` disables all of it.** A merchandiser using
this screen all day is exactly the person a motion preference exists for.

## §4 · Inline styles

74 inline `style=` attributes across 8 templates bypass the token system, which is
why parts of a screen drift from the rest. Each becomes a class in `workbench.css`.

⚠️ This is the phase most likely to change rendering by accident, so it is done
**one template per task**, screenshot before and after.

## §5 · What this design does NOT cover

- **New screens.** Nothing here adds a surface. Rule versioning, A/B testing and
  judgement curation are product decisions, not styling.
- **The console.** It is already coherent. Phase 5 aligns its tokens to the shared
  names so there is one vocabulary, but its appearance does not change.
- **Wagtail's own admin** at `/workbench/admin/`. It ships its own CSS and is a
  login surface, not a working surface.
- **Accessibility beyond contrast and focus.** A full WCAG audit is listed in
  `OVERVIEW.md §9` as not started, and this design does not close it. It does fix
  the two things that would fail first: focus visibility and text contrast.
