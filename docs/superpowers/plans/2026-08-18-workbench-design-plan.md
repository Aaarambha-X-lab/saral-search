# Workbench design system — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Raise the merchandiser workbench to production-grade and make its own claim true — that the console and the workbench read as one product.

**Architecture:** Tokens are *ported* from the console, not invented. Phases 1–2 are pure CSS on one file. Phase 3 removes 74 inline styles, one template at a time. Phase 4 is per-screen polish. Phase 5 renames the console's tokens to the shared vocabulary without changing its appearance.

**Spec:** [`2026-08-18-workbench-design-system.md`](../specs/2026-08-18-workbench-design-system.md)

---

## Before you start

```bash
cd ~/Documents/projects/saral-search
./ops/bin/start-dev.sh && ./ops/bin/init-db.sh && ./ops/bin/init-workbench.sh
uv run uvicorn csearch.api.app:app --port 8080
```

🔴 **There are TWO copies of the stylesheet.**

```
src/csearch/workbench/static/workbench/workbench.css     ← source
src/csearch/workbench/_static/workbench/workbench.css    ← collectstatic output
```

Both are 138 lines and identical. **Edit `static/`, never `_static/`.** Editing the
collected copy works until the next `collectstatic` silently reverts it. Confirm
before starting:

```bash
diff src/csearch/workbench/{static,_static}/workbench/workbench.css && echo "identical"
```

🔴 **Screenshots are the acceptance test.** This work has no unit tests worth
writing — a CSS variable rename cannot fail a pytest assertion in any useful way.
Before touching anything, capture the baseline:

```bash
# 9 screens, logged in, at 1440px
open http://localhost:8080/workbench/inspector/
```

Save to `/tmp/wb-before/<screen>.png`. Every phase below ends by re-capturing and
comparing. **A phase that cannot be seen did not happen.**

⚠️ Use the `browser-automation` skill to drive and screenshot the pages rather than
asking a human to look — that is what it is for.

---

## Phase 1 — Tokens, type, focus, container

**The 16 lines that carry most of the perceived quality.** One file, no templates.

### Task 1.1: Self-host the fonts

- [ ] **Step 1:** Download `Instrument Serif` (400) and `DM Mono` (400, 500) woff2
      into `src/csearch/workbench/static/workbench/fonts/`.

⚠️ Do NOT `@import` from `fonts.googleapis.com` as the console does. Anvi runs
inside the customer's infrastructure and its positioning is "no data leaves the
country"; a font CDN is an outbound request on every admin page load and a finding
in any security review.

- [ ] **Step 2:** Add `@font-face` blocks with `font-display: swap`.
- [ ] **Step 3:** Pick the body sans and self-host it too. It must be a real choice,
      not `system-ui` — that is item #1 in the spec's table.
- [ ] **Step 4:** Load. Confirm in devtools Network that **no request leaves the
      origin**.

### Task 1.2: Replace the token block

- [ ] **Step 1:** Replace `:root` in `static/workbench/workbench.css` with §2 of the
      spec, verbatim.
- [ ] **Step 2:** Keep the OLD names as aliases for one phase, so nothing breaks
      mid-flight:

```css
  --dim:  var(--ink-3);
  --miss: var(--ink-4);
  --bg:   var(--sunk);
```

- [ ] **Step 3:** Load every screen. Nothing should be visibly broken — this step
      changes hues slightly, not layout.
- [ ] **Step 4:** `rg -n "var\(--(dim|miss|bg)\)" static/workbench/workbench.css` —
      replace each with the new name, then delete the three aliases.

### Task 1.3: Body type and the container

- [ ] **Step 1:**

```css
body {
  font: 14px/1.6 "<body sans>", ui-sans-serif, system-ui, sans-serif;
  color: var(--ink);
  background: var(--paper);      /* was #fff */
  margin: 0;
  -webkit-font-smoothing: antialiased;
}
h1 { font-family: "Instrument Serif", Georgia, serif; font-size: 24px; font-weight: 400; }
.bar .tenant { font-family: "Instrument Serif", Georgia, serif; font-size: 16px; }
.wrap {
  max-width: 1180px;
  margin-inline: auto;           /* 🔴 THE ONE LINE. Content hugged the left */
  padding: var(--s5) var(--s6) var(--s7);
}
```

- [ ] **Step 2:** Reload the editor at 1440px. The layout must now be centred — this
      is the single most visible change in the phase.

### Task 1.4: Focus, hover, active

- [ ] **Step 1:**

```css
input, select, textarea {
  font: inherit; padding: 6px 9px;
  border: 1px solid var(--line); border-radius: var(--radius);
  background: var(--card); color: var(--ink);
  transition: border-color 120ms ease, box-shadow 120ms ease;
}
input:hover, select:hover, textarea:hover { border-color: var(--line-firm); }
input:focus, select:focus, textarea:focus {
  outline: none; border-color: var(--amber); box-shadow: var(--focus);
}
input::placeholder { color: var(--ink-4); }

button, .btn { transition: background 120ms ease, transform 120ms ease; }
button:hover, .btn:hover { filter: brightness(1.12); }
button:focus-visible, .btn:focus-visible { outline: none; box-shadow: var(--focus); }
button:active, .btn:active { transform: translateY(1px); }

.nav a { transition: color 120ms ease, border-color 120ms ease; }
.nav a:hover { color: var(--ink); }

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { transition: none !important; animation: none !important; }
}
```

- [ ] **Step 2:** **Tab through the editor with the keyboard.** Every control must
      show a visible ring. This is the item the spec calls out as appearing zero
      times in the original file.

### Task 1.5: The accent

- [ ] **Step 1:** Add an accent button and use it for the primary action on each
      screen — `Save`, `Apply`:

```css
button.accent, .btn.accent { background: var(--amber); color: #fff; }
```

- [ ] **Step 2:** Editor: `Save` → `.accent`. `Apply` in the bar → `.accent`.
      `Wagtail admin` → `.ghost`. `Delete this page` stays `.danger`.

⚠️ The screenshot shows four different button styles with no system. After this
there are exactly four *with* a system: accent = the primary action, ink = secondary,
ghost = tertiary, danger = destructive. **One accent per screen.**

### Task 1.6: Capture and compare

- [ ] Re-screenshot all 9 screens to `/tmp/wb-after-p1/`. Put before and after side
      by side. **If the difference is not obvious at a glance, the phase failed.**

---

## Phase 2 — Form controls

The `mm/dd/yyyy, --:-- --` in the editor screenshot is the loudest unstyled signal
in the product.

### Task 2.1: Select

- [ ] **Step 1:**

```css
select {
  appearance: none;
  padding-right: 28px;
  background-image: url("data:image/svg+xml,%3Csvg …chevron…%3E");
  background-repeat: no-repeat;
  background-position: right 9px center;
  background-size: 10px;
}
```

- [ ] **Step 2:** Check Firefox and Safari as well as Chrome — `appearance:none` on
      `select` behaves differently across all three.

### Task 2.2: Date and datetime inputs

- [ ] **Step 1:**

```css
input[type="date"], input[type="datetime-local"] {
  font-family: "DM Mono", ui-monospace, monospace;
  font-size: 13px;
}
input[type="date"]::-webkit-calendar-picker-indicator {
  opacity: .45; cursor: pointer;
}
input[type="date"]::-webkit-calendar-picker-indicator:hover { opacity: 1; }
```

- [ ] **Step 2:** ⚠️ The `mm/dd/yyyy` placeholder text itself is **drawn by the OS
      and cannot be restyled or replaced.** Monospace digits and a toned-down picker
      icon are the whole available fix. If it still reads as cheap, the real answer
      is a JS date component — record that decision here rather than fighting CSS.

### Task 2.3: Labels and control rows

- [ ] **Step 1:** `label` → `--ink-3`, 11px, `letter-spacing:.04em`,
      `text-transform:uppercase`. This alone makes a form row read as designed.
- [ ] **Step 2:** `.controls` → `--card` ground, `--shadow-card`, `gap: var(--s3)`.
- [ ] **Step 3:** Screenshot the editor. Compare the top bar with the baseline.

---

## Phase 3 — Delete the inline styles

74 attributes across 8 templates. **One template per task, screenshot before and
after each.** This phase changes rendering by accident more easily than any other.

| Task | Template | Inline styles |
|---|---|---|
| 3.1 | `health.html` | 16 |
| 3.2 | `preview.html` | 13 |
| 3.3 | `readiness.html` | 13 |
| 3.4 | `editor.html` | 11 |
| 3.5 | `timeline.html` | 9 |
| 3.6 | `facets.html` + `synonyms.html` | 5 + 5 |
| 3.7 | `tree.html` | 2 |

For each:

- [ ] **Step 1:** `rg -n "style=" src/csearch/workbench/templates/workbench/<file>`
- [ ] **Step 2:** Screenshot the screen to `/tmp/wb-p3/<file>-before.png`.
- [ ] **Step 3:** For each attribute, add a class to `workbench.css` named for its
      MEANING, not its appearance — `.metric-bar`, not `.w-120`. A class named for a
      pixel value is an inline style with extra steps.
- [ ] **Step 4:** Screenshot again. **Diff the two.** Any difference is a mistake
      unless it is one you intended and can name.
- [ ] **Step 5:** `rg -c "style=" <file>` → expect `0`.

- [ ] **Task 3.8:** Add a guard so this cannot silently return:

```python
# tests/workbench/test_no_inline_styles.py
def test_templates_carry_no_inline_styles():
    """74 inline style attributes bypassed the token system and are why parts of a
    screen drifted from the rest. A class named for its MEANING is reviewable; a
    style attribute is not."""
    offenders = {
        p.name: p.read_text().count("style=")
        for p in TEMPLATES.glob("*.html")
        if "style=" in p.read_text()
    }
    assert not offenders, f"inline styles returned: {offenders}"
```

⚠️ Written **last**, once the count is genuinely zero. Written first it is a red
test for the length of the phase, which trains everyone to ignore it.

---

## Phase 4 — Per-screen work

Styling alone will not fix a screen whose *content* is thin. One task each.

### Task 4.1: Editor — empty zones and the palette

- [ ] **Step 1:** An empty zone must not look like a full one:

```css
.zone .drop:empty::after {
  content: "Drag a widget here, or pick one from the palette";
  display: grid; place-items: center; min-height: 64px;
  color: var(--ink-4); font-size: 12px;
}
.zone:has(.drop:empty) { border-style: dashed; border-color: var(--line-firm); }
.zone .drop.over { background: var(--amber-soft); border-radius: var(--radius); }
```

- [ ] **Step 2:** The palette currently reads *"Click a zone to see what it accepts"*
      and is otherwise empty — dead space in the screenshot. Show every widget type
      by default, dimming the ones the focused zone rejects, with the reason on
      `title`. An empty panel teaches nothing.
- [ ] **Step 3:** `.chip:active { cursor: grabbing }`, `.chip:hover` lift 1px.

### Task 4.2: Health — lead with the fallback rate

- [ ] **Step 1:** `CLAUDE.md` records that Query Health *"should lead with the
      FALLBACK RATE, not the zero-result count it was specced around"* — because a
      nonsense query returns 207 results with `fell_back=yes`, so zero-result queries
      are rare **because the fallback hides them**.
- [ ] **Step 2:** Make fallback rate the largest number on the screen, in
      `Instrument Serif`, with the zero-result count secondary.

⚠️ This is a **content** change, not a styling one. Verify the number is real before
making it the headline.

### Task 4.3: Inspector — the verdict is the screen

- [ ] The resolution inspector is the screen the product doc calls *"the screen we
      have found no equivalent of in the products we looked at."* It should be the
      most polished, not the plainest. Give each verdict a left rule in its semantic
      colour, and set the winning candidate on `--card` with `--shadow-card`.

### Task 4.4: Tables

- [ ] Zebra `--sunk`, hover `--amber-soft`, `th` uppercase 11px `--ink-3` with a 2px
      `--line` bottom rule. Applies to timeline, synonyms, facets, readiness.

### Task 4.5: Scrollbar and selection

- [ ] 6px scrollbar with a `--line-firm` thumb; `::selection` in `--amber-soft`.
      Two rules, disproportionate polish.

---

## Phase 5 — One vocabulary

### Task 5.1: Console tokens renamed

- [ ] **Step 1:** In `api/static/console.html`, rename to the shared vocabulary:
      `--bg`→`--paper`, `--panel`→`--card`, `--panel-2`→`--sunk`, `--rule`→`--line`,
      `--ink-dim`→`--ink-3`, `--ink-faint`→`--ink-4`, `--phosphor`→`--hit`,
      `--brick`→`--err`, `--violet`→`--variant`.
- [ ] **Step 2:** 🔴 **The VALUES do not change.** The console keeps its dark
      appearance exactly. This task makes the two files speak one language so a
      future change lands in both; it is not a redesign of a surface that already
      works.
- [ ] **Step 3:** Screenshot the console before and after. **They must be identical.**
      Any visible difference is a mistake.

### Task 5.2: Move the API key out of the toolbar

- [ ] The console screenshot shows an API key input sitting in the toolbar beside
      Match and Rows. In a product screenshot that reads as a debug tool. Move it to
      a settings dialog, remembered in `localStorage`.

### Task 5.3: Update the product screenshots

- [ ] Re-capture all 9 into `docs/product/screens/`. They are what
      `docs/product/anvi.md` renders, so a stale one misrepresents the product.

---

## Phase 6 — Close

- [ ] **Step 1:** `uv run pytest -q` green — the workbench mount tests and the
      template tests must still pass. `uv run ruff check .` clean.
- [ ] **Step 2:** `diff` the two `workbench.css` copies. If they differ, run
      `collectstatic` so `_static/` matches — never the reverse.
- [ ] **Step 3:** Side-by-side before/after for all 9 screens in one document.
- [ ] **Step 4:** Update `CLAUDE.md`: the two stylesheet copies, edit `static/` only,
      the shared token vocabulary, and self-hosted fonts.
- [ ] **Step 5:** Append an execution record listing what the screenshots showed that
      the plan did not predict.

---

## Effort and order

| Phase | Scope | Effort | Visible? |
|---|---|---|---|
| **1** | Tokens, type, focus, container | ~2h | 🟢 **Most of the gain** |
| **2** | Form controls | ~2h | 🟢 High — kills `mm/dd/yyyy` |
| 3 | 74 inline styles, 8 templates | ~4h | ⚪ None if done right |
| 4 | Per-screen content and polish | ~4h | 🟢 High on editor + health |
| 5 | Shared vocabulary, console | ~2h | ⚪ None by design |
| 6 | Close | ~1h | — |

**Do Phase 1 and stop.** Look at it before committing to the rest — the direction is
a judgement call and 16 lines is a cheap place to find out it is wrong.

## Self-review

**Coverage.** Spec §2 tokens → 1.2. §2 typography → 1.1, 1.3. §3 components → 1.4,
1.5, 2.1–2.3, 4.1, 4.4, 4.5. §3 motion → 1.4. §4 inline styles → Phase 3. §1
direction → Phase 5.

**Placeholders.** Task 1.1 Step 3 leaves the body sans unchosen, and Task 2.1's SVG
chevron is elided. Both are deliberate: a typeface is a judgement to make while
looking at the rendered page, and the data-URI is mechanical.

**Known risk.** Phase 3 is the one that breaks rendering silently, which is why it is
one template per task with a screenshot diff at each step and the guard written last.

**Untested by design.** No pytest assertion can tell you a screen looks cheap. The
acceptance test is the screenshot pair, captured with `browser-automation`. Task 3.8
is the only automatable claim in this plan, and it checks a *rule*, not an
appearance.

---

## Execution record — 2026-08-18

Phases 1-5 executed. **1333 → 1351 passed**, exit 0, `ruff check .` clean.
`test_design_system.py`: **18 assertions, no xfail**. Every screen verified in a
real browser at 1440x900, not by reading the file.

### The tests earned their place three times

| | |
|---|---|
| 🔴 **Contrast rejected FOUR values from the spec** before any CSS changed: accent-on-paper 3.73, white-on-accent-button 3.90, label ink 4.31, disabled ink 2.44. All hand-picked, all asserted as passing. `#8a5c00` measures 5.57 and 5.81, so one token serves text and button ground |
| 🔴 **`var(--miss)` survived in timeline.html** after Phase 1 renamed the token — the schedule bars rendered with no background for a whole phase, because the token scan only read the stylesheet. It now scans templates too |
| 🔴 **The class merge created 20 duplicate `class=` attributes.** HTML honours only the first, so half the new classes were silently dropped. Found by grep immediately after the substitution, not by a test — worth a test if this is ever repeated |

### Three of my own measurements were wrong

1. **"The focus ring does not apply."** It does. I had used a scripted
   `element.focus()` inside `page.evaluate`; a real click gives
   `rgba(138,92,0,0.22) 0 0 0 3px`.
2. **"`/workbench/health/` returns 500."** It does not. I ran tests *after*
   restoring the schema, and the `db` fixture dropped it again — the trap
   `CLAUDE.md` warns about in red. Restoring gives 200.
3. **A source-scan test passing is not proof it renders.** Both of the above
   passed their file-level assertions while I was reporting the opposite.

### Two constraints met honestly rather than exempted

- **A data-URI cannot use `var()`**, so the select chevron's colour is written
  literally. Instead of exempting it, `test_data_uri_colours_match_a_token` asserts
  it EQUALS a declared token — change the token and the test fails until the URI
  follows.
- **A per-row value cannot be a static class.** The tree's depth and the timeline's
  bar positions pass through `style="--depth:…"` / `style="--at:…"`. The test allows
  a style attribute carrying ONLY custom properties, because that is data; the rule
  still lives in the stylesheet. `--depth`, `--at` and `--span` are declared in
  `:root` with defaults so the undefined-token check stays absolute.

### What is NOT done

- **Phase 6 screenshots into `docs/product/screens/`.** The captures live in
  `/tmp/wb-after/`; `docs/product/anvi.md` still renders the old ones.
- **`mm/dd/yyyy` is still visible.** The text is drawn by the OS and cannot be
  restyled. Monospaced digits and a muted unfilled state were the whole available
  fix; anything more needs a JS date component, which is a product decision.

### Phase 6 closed — 2026-08-18

All nine screenshots in `docs/product/screens/` regenerated at 1500x1000 against
REAL data, replacing captures the design work had made stale.

🔴 **Regenerating them was not a capture, it was a rebuild.** The dev environment
carries no data — the test fixture drops the schema and the ESCI collection was
empty — so the first attempt produced nine EMPTY screens, which would have been a
downgrade of the product document rather than an update. What it actually took:

1. `ops/bin/fetch-corpus.sh` — ESCI shards (already cached in `/tmp`, 836MB)
2. `tools/load_esci.py --products 5000` → **4,998 products into `catalog_esci_v1`**,
   not `catalog_test_v1`; the loader has its own `CSEARCH_ESCI_COLLECTION` default
   and the app must be pointed at it
3. `ops/bin/seed-demo.py` — 8 pages, 6 rules, 4 synonyms, and its own `demo` login
4. `ops/bin/apikey.py issue` — the console needs a real bearer key
5. 🔴 **`ops/bin/capability.py enable`** — the first console capture showed **7
   stages and "none matched"**, because tenant `acme` had no `tenant_capability`
   rows. That is the capability framework working exactly as designed, and it means
   **a demo environment now needs its capabilities provisioned** like a real tenant.
   With them on: 11 stages, 3 rules fired, a pinned result, two banners.

Record this in the demo runbook. Anyone regenerating these screenshots without step
5 will produce a screenshot of a correctly-degraded product.

### Two CSS gotchas worth keeping

- **`:empty` does not mean "no elements".** It matches only an element with no
  children at all, and a Django template leaves a newline inside the div — so the
  empty-zone prompt never fired and the rule looked broken. `:not(:has(*))` asks
  about ELEMENT children, which is the actual question.
- **`DEBUG=False` enables the cached template loader**, so a template edit needs a
  server restart before it renders. Cost one confused capture cycle.

### 🔴 One accident, recovered

Loading the corpus for screenshots **overwrote `tools/judged_set_esci.json`**: the
committed set of 26,416 queries / 502,289 judgements became the 191 queries that run
loaded. A strict subset — no value changed, 26,225 keys simply gone — written
silently by a step whose stated purpose was indexing products.

Caught by reading `git diff --stat` and seeing **554,767 deletions**, then proving it
by parsing HEAD's copy against the working one rather than assuming it was a
reformat. Restored with `git checkout --`. Recorded as trap #0 in `CLAUDE.md`.

The judged set is what every relevance number in this repo rests on. It survived
because it was committed.
