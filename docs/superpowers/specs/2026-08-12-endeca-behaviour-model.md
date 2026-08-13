# The Endeca Behaviour Model — what we are actually replacing

Status: **capture in progress.** Source: Ajay, from direct Endeca experience, 2026-08-12.

This is the most important document in the repo for the Experience Layer, because none of it is
derivable from our code, from the Endeca manuals we cited, or from either Gemini consult. It came
from someone who ran the thing. **Everything here is a requirement, not a suggestion.**

⚠️ Incomplete. Open questions are marked and must be answered before design continues.

---

## 1. The request lifecycle Endeca actually had

```
  incoming URL   /mens/shoes/running-shoes
        │
        ▼
  ① SEO URL RESOLUTION          ← we have NO equivalent stage
        │
        ├─► page_type   = category | search | plp | pdp | typeahead
        └─► nav_state   = mens > shoes > running
        │
        ▼
  ② RULE TRIGGER MATCH          ← triggers fire on nav_state + page_type + profile
        │                          (a rule with NO trigger condition = the DEFAULT page)
        ▼
  ③ PAGE CONFIG                 ← which widgets, in which zones, with which relevancy
        │
        ▼
  ④ RETRIEVE + RENDER
```

**The platform owned URL semantics.** The storefront did not tell Endeca what page it was on;
Endeca worked it out from the URL, and that answer was the input to everything downstream.

Our pipeline begins at `parse` on a query string and takes `page_id` and filters **from the
client**. That is inverted relative to Endeca on both counts.

**SEO is bidirectional.** Resolution is only half:
- **inbound** — URL → page_type + nav_state
- **outbound** — every refinement link, facet link and canonical URL must be *generated* as an SEO
  URL, plus 301s when a URL changes. Our `nav` stage produces refinements but no URLs.

---

## 2. Page templates

Templates exist per surface, and **each template binds its own widgets**:

| Template | Notes |
|---|---|
| `search` | keyword search results |
| `plp` | product listing |
| `pdp` | product detail |
| `category` | category landing |
| `typeahead` | **autocomplete is a templated surface too** — not just a term list |

A merchandiser authoring a PDP is not offered a search-results grid, because the template
constrains which widgets are valid.

**What we have instead:** `Page` accepts any zone name and any cartridge in any zone, and
`_ZONE_ORDER` is one global list. Zones must become per-template, and the cartridge registry needs
template affinity.

### 2.1 Lego, not a page tree — ANSWERED

Ajay's description: *"template mein define hota hai ki left nav mein kya kya dikhega,
recommendation widget, sab — like Lego."*

The template is the **baseplate**: it declares the slots a surface has (left nav, main, a
recommendations rail, and so on) and which widget types may be snapped into each. The business
then composes — chooses widgets, their order, and their content — but cannot invent a new slot.

So the answer is **A/C, not B**: developers own templates and widget *types*; the business owns
composition. Templates are therefore **code, in git, versioned and deployed**; pages and their
widget composition are **data, in Postgres, editable at runtime**. This is exactly the
workspace-versus-locked split observed in brXM, and it is now a requirement rather than a
borrowed idea.

### 2.2 🔴 Left navigation is a WIDGET

The single most damaging consequence for our current code. In Endeca, guided navigation is
**a widget the business places in a slot**, configured per template — not fixed page furniture.

What we built instead: `NavigateStage` computes refinements, and `PresentStage` appends them to a
hard-coded `refinements` slot on every page. Ours is furniture. Theirs is a Lego brick.

The same applies to **recommendations**, which is a widget type we have not modelled at all.

**Consequence:** the widget catalogue is not just content cartridges. It spans at least:

| Widget kind | Ours today |
|---|---|
| banner / rich text / carousel | ✅ built |
| guided navigation (left nav) | ❌ hard-coded into `PresentStage` |
| recommendations | ❌ does not exist |
| search results grid | ⚠️ hard-coded as the `main` slot |
| type-ahead panels | ❌ does not exist |

A cartridge registry that only holds *content* types is the wrong shape. Results, navigation and
recommendations have to be widgets too, or the business cannot compose the page.

---

## 3. What one Endeca rule carried

A single rule object held **all** of this:

```
trigger    page_type + nav_state (e.g. mens > shoes) + profile
schedule   start_time · end_time
status     draft | active | archived
A/B        variant configuration, inside the rule
effects    widgets · relevancy · content
```

**Three consequences that overturn decisions we had already taken:**

1. **Personalisation is not a separate subsystem.** `profile` is one more trigger dimension,
   alongside nav_state. We had scheduled it as phase 6 — a whole tier of its own.
2. **A/B testing is not a separate platform.** The merchandiser configured it on the same screen
   as the rule. We had planned GrowthBook as an external tool; that is a different mental model
   and a migrating merchandiser will notice immediately.
3. **Event capture is forced early, and not for analytics reasons.** If A/B lives inside the rule,
   the merchandiser expects to see the outcome on the rule screen. Without events, the A/B control
   is a switch with no readout.

That third point resolves a direct contradiction between our two consults: the anchored one said
"events on day one", the independent cold review said "nice to have, months 9–12". Neither knew the
rule model. **Events are required by the authoring model, not by a reporting requirement.**

**What our `Rule` has today:** `conditions · effects · priority · enabled · group · exclusive`.
**Missing:** `start_time`, `end_time`, `status`, `profile`, `experiment`.

**Our `ConditionKind` today:** `query_is`, `query_contains`, `filter_active`, `always`.
**Missing:** `page_type`, `nav_state` / category path.

---

## 4. Trigger resolution

There is a **default page** — a rule with no trigger condition, applying to everything — with more
specific rules layered against it.

**ANSWERED (Ajay): most specific wins, then walk up until something matches.**

```
mens > shoes   found → use it, STOP
mens           found → use it, STOP
default page   fallback
```

**One page wins. There is no composition.** `mens > shoes` outranks `mens` because it is deeper,
not because anyone gave it a priority number. Resolution walks up the navigation hierarchy until a
configured page is found, and the default page terminates the walk.

🔴 **This is not what our `RuleEngine` does.** Ours composes effects in priority order and lets an
`exclusive` rule close its group — a mix of "compose" and "explicit priority". Endeca's page
selection is neither: it is **depth-ordered single-winner selection with a fallback chain**.

The consequences are concrete:

- Specificity is **derived from the nav_state path depth**, not authored. A merchandiser never sets
  a priority number to make `mens > shoes` beat `mens`; it beats it by being deeper.
- A merchandiser who configures `mens > shoes` expects to see **exactly that page**. Our engine
  would merge the default's and `mens`'s widgets into it. That divergence appears on day one and is
  hard to debug, because both systems "work".
- The fallback chain must be **visible in `diag`**: which candidates were considered, which won and
  why. Otherwise "why is this page showing?" is unanswerable.

**ANSWERED (Ajay): there is only ONE resolution model, because boost and bury are widgets too.**

*"boost bury is one widget and you can have multiple widgets defined — pinned ya kuch aur."*

Boost/bury is not a rule effect that composes across rules. It is a **widget configured inside a
page**, and a page may carry several of them alongside a pinned-products widget and anything else.

So the whole model collapses to one shape:

```
URL ──► resolve ──► nav_state + page_type
                         │
                         ▼
              trigger match  (deepest wins; walk up; default terminates)
                         │
                         ▼
                    ONE page
                         │
                         └── widgets, composed within the page:
                             boost/bury · pinned products · left nav ·
                             recommendations · banner · results grid · type-ahead …
```

**Composition happens WITHIN the winning page, never ACROSS pages.** That is the single sentence
this entire document exists to record.

---

## 5. Profile — and how A/B actually worked

**ANSWERED (Ajay):** *"profile ATG mein hum DB se sync karte the. Profile is like a user segment,
so we can use it for A/B testing, or this segment can be anything — like based on state."*

- **A profile is a user segment**, owned and computed **outside** the search platform. In their
  deployment it was synced from Oracle ATG's database.
- It therefore **arrives with the request**. Endeca did not evaluate shopper state ("cart value >
  5000", "third visit") itself.
- A segment can be anything the business defines: geography (state), loyalty tier, B2B account,
  or an arbitrary test bucket.

### 5.1 A/B testing was segment-triggered. There was no separate experiment object.

This is the consequence, and it closes the other open question at the same time. To run an A/B
test, the business created segments ("Test A", "Test B"), users were assigned to them upstream, and
two pages were configured with the **same nav_state trigger** but **different profiles**.

```
nav_state = mens > shoes  +  profile = test_a   →  page A
nav_state = mens > shoes  +  profile = test_b   →  page B
```

The experiment *is* the trigger. Nothing else exists.

**What this changes for us:**

1. 🔴 **GrowthBook is not needed for assignment.** Assignment happens upstream, in the commerce
   platform or CRM, and reaches us as a segment on the request. What we need is a way to **receive
   and trigger on** segment membership, not to compute it.
2. 🔴 **Personalisation and A/B are the same mechanism.** Both are "trigger on profile". We had
   these as two separate phases (5 and 6). They are one field.
3. ✅ **Measurement is still ours.** Assignment is external, but "did page A beat page B" can only
   be answered from our own events, joined on the segment. This is the second, independent reason
   event capture must land early — and it does not depend on the earlier A/B-inside-the-rule
   reasoning being right.
4. **A segment sync mechanism is in scope; a segment *computation* engine is not.** That is a large
   scope reduction, and it should be stated plainly in the design.

### 5.1a A trigger matches on TEXT or on CATEGORY ID — both are supported

**Ajay, 2026-08-13:** *"mens>shoes generates a category id"* … *"we use this
based on text or category id, both."*

So it is not either/or, and an earlier version of this section had it wrong by
saying the id replaces the path. A trigger may be authored **either** way:

| Authored as | Matches | Use |
|---|---|---|
| **text path** `mens > shoes` | the navigation path | readable, survives a taxonomy id change |
| **category id** `cat_4471` | the resolved category | stable, and collapses several URLs onto one page |

The SEO URL resolves to both — a path AND a category identifier — and the
trigger declares which of them it keys on. Combined with the match modes of
§7.1 (exact · partial · any), the trigger space is two dimensions, not one.

Our current model carries only the string tuple:

```
/mens/shoes/running   ── SEO resolve ──►  category_id = cat_4471
                                              │
                                    trigger matches THIS
```

**Three consequences, and they are not small:**

1. **Specificity comes from the CATEGORY TREE, not from string path length.** The
   walk goes up the taxonomy's parent chain, not up a path by dropping segments.
   Our `PageTrigger.depth` is currently `len(nav_state)` -- string length standing
   in for taxonomy depth. It happens to agree when the URL mirrors the taxonomy,
   and silently disagrees when it does not.

2. **Commerce taxonomy is a GRAPH, not a tree.** "Running Shoes" can sit under
   both "Sportswear" and "Footwear" -- flagged independently by both consults. If
   the trigger keys on a category id, several URLs collapse to ONE page, which is
   the behaviour a merchandiser wants. Keying on the string path would give them
   two pages to keep in sync, and they would drift.

3. **The parent chain may not be unique.** If a category has two parents, "walk
   up" has two answers. Endeca must have had a rule for this -- primary parent,
   or the path the shopper actually navigated. **Unresolved, and it blocks the
   resolver rewrite.**

The CPD already carries what this needs: `taxonomy.category_paths`,
`taxonomy.primary_category`, and `taxonomy.position_in_category`. The trigger
does not use any of it yet.

### 5.1b DECIDED: text-based now, category id later

**Ajay, 2026-08-13:** *"we generally have hierarchical category and we give
traversal options in the trigger, and internally it resolves with category id --
but we will see, else keep text based."*

**Decision: the trigger stays TEXT-BASED. Category id is deferred.**

Two things follow, and both are good:

1. **The multi-parent problem goes away for now.** A text path has exactly one
   parent chain -- drop the last segment. The graph problem only appears when
   the trigger keys on a category id, and that is deferred with it. What was
   blocking the resolver rewrite no longer blocks it.

2. **`PageTrigger.depth = len(nav_state)` is CORRECT, not a stand-in.** The
   earlier note in §5.1a called it a simplification. Under a text-based trigger
   it is simply the definition, and the shipped implementation is right.

"Traversal options in the trigger" is the match-mode dimension (§7.1): exact,
partial, any are ways of traversing the hierarchy from a trigger's path. That
dimension is still real and still unimplemented -- only the id-versus-text
dimension is deferred.

**What is still to build,** narrowed from two dimensions to one:

```
candidates() must enumerate  exact · partial · any   over TEXT paths.
It must NOT yet handle category ids.
```

When category id arrives, the escape route is already visible: the trigger gains
a `match_on: text | category_id` field, and `candidates()` branches once. The
multi-parent question returns at that point and not before.

### 5.2 The complete trigger

```
trigger = page_type + category_id + profile
```

Three dimensions, all resolved before the rule engine runs. Two of the three (page_type,
category_id) come from SEO URL resolution; the third (profile) comes in with the request.

⚠️ The implementation currently uses a string `nav_state` tuple in place of `category_id`
(§5.1a). That is a known simplification, not the model. It is correct only while the URL
path mirrors the taxonomy exactly.

---

## 6. What this means for what we have built

Phase 1 is **not wasted**: typed cartridges, the pluggable registry, the `PageRepository` Protocol
and `PageStage` are all still required under any of the answers above.

What must change is **how a page gets selected**. Today the client passes `page_id`. In the Endeca
model the system resolves it, from the URL, through a trigger match, against a default. That is a
different mechanism, and it sits upstream of everything we wrote.
