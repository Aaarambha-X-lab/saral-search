# Roadmap: three tiers, and the contract that stops them becoming silos

> **Read this before any of the three tier plans.** It is the spine. Each tier
> plan implements features; this document says what "done" means, what every
> feature must connect to, and what a real test looks like here.

**Goal:** Close the nine capability gaps against Coveo / Algolia / Constructor
without building nine disconnected features.

**The three tier plans:**

| Plan | Contains |
|---|---|
| `2026-08-16-tier1-prerequisites.md` | HA/replication · autocomplete · analytics |
| `2026-08-16-tier2-commodity.md` | behavioural capture → personalization, LTR, recommendations · Endeca importer |
| `2026-08-16-tier3-frontier.md` | capability contract + MCP · agent-readiness score · negotiable retrieval · agent-query evaluation |

---

## Why this order, and what depends on what

```
  TIER 1                      TIER 2                     TIER 3
  prerequisites               commodity                  frontier

  HA / replication ─────────────────────────────────────► everything
       (nothing ships on an unreplicated node)

  autocomplete ──────────────► query suggestions
       │                       from behavioural data
       └───────────────────────────────────────────────► agent query surface

  analytics ◄──────────────── behavioural capture ──┬──► personalization
                                    │                ├──► learning to rank
                                    │                └──► recommendations
                                    │
                                    └──────────────────► agent-query eval set

  Endeca importer ───────────────────────────────────► the migration wedge
                                                        (independent of all)
```

**One decision gates three features.** Personalization, learning-to-rank and
recommendations are all blocked on the same missing input: behavioural events.
The capture layer is built, tested and **off by default** pending a DPIA. Tier 2
opens with that decision, not with code.

**HA gates everything commercially.** The product document already says an
unreplicated single node replacing Endeca's MDEX "is a proposal a search
architect should refuse". Nothing else on this roadmap matters if the index is
not survivable.

---

## 🔴 The anti-silo contract

Every feature in every tier is **not done** until it satisfies all of these.
This exists because six modules were built, tested and committed on 2026-08-16
with zero callers in production code, and Lane A ran eight steps while the
pipeline document said twelve.

### 1 · It must be reachable from a running surface

`tests/test_module_reachability.py` fails the build when a module has no
importer in `src/`. That is the floor, not the bar. A feature is reachable when
a **user or an agent can trigger it** — an HTTP route, a workbench screen, or a
lane step that runs on real ingestion.

**Checklist per feature:**

- [ ] Named in an HTTP route, a workbench view, or a lane step
- [ ] `tests/test_module_reachability.py` passes with no new `NO_CALLER_EXPECTED` entry
- [ ] A test drives it through that surface, not through the class directly

### 2 · It must appear where the system describes itself

We have three generated or checked self-descriptions, and a feature absent from
all three is invisible to everyone who did not write it.

| Surface | When it applies | How |
|---|---|---|
| `docs/CAPABILITIES.md` | the feature adds or changes an indexed field | regenerate; the count must change |
| `GET /health` | the feature adds a Postgres table | classify it in `HEALTH_REQUIRED_TABLES` or `HEALTH_OPTIONAL_TABLES` with a reason |
| `diag.notes` | the feature can silently not happen | name which path answered, as `facet_source` does |

That last row is the important one. **Anything with a fallback must say which
branch ran.** `facet_source` exists because an unconfigured registry would
otherwise look identical to a registry that said "these facets".

### 3 · It must respect the boundaries that already exist

- [ ] **Tenant isolation.** A new route needs an entry in `ISOLATION_TESTED`
      naming a test that *proves* isolation, or in `NO_TENANT_DATA` with a
      reason. The build fails otherwise. Trap #8 was two tenants sharing a
      `site_id` and seeing each other's products.
- [ ] **Layering.** A new module goes in `FORBIDDEN` in `tests/test_layering.py`.
      `registry/` was added without one and nothing checked it stayed
      engine-agnostic for a day.
- [ ] **Entitlements.** Anything that returns products applies
      `entitlement_tokens` **during retrieval**, never as a post-filter.
- [ ] **`exclude_from_search_b`.** Anything that returns or suggests a product
      honours it. A merchandiser's exclusion that leaks through autocomplete is
      the same defect as one that leaks through search.
- [ ] **Audit.** Anything a merchandiser changes is audited with a required
      actor, inside the changing store's transaction.

### 4 · It must connect to the surfaces a merchandiser already uses

A feature reachable only by API is a silo with an HTTP interface.

| If the feature… | it must appear in… |
|---|---|
| changes what shoppers see | the workbench, on a screen reachable from a related screen |
| can fail or fall back | Query Health (S7) |
| is configured | a screen, not only a Python API |
| produces a recommendation | with **its reasoning**, per the registry-design principle |

The existing rule holds: *"a screen that cannot be reached from the screen that
found the problem does not get used."*

### 5 · It must be measured, not asserted

- [ ] A ranking change moves nDCG@10 on `tools/judged_set_esci.json`
      (5,482 human judgements) or it is not a change worth making.
- [ ] 🔴 **Not `tools/eval_configs.py`** — that scores the *authored* 15-query
      set and reproduces the +0.206 gap this repo already retracted.
- [ ] A latency claim comes from a measurement, with the hardware named.
- [ ] A claim that something is faster/better states the baseline it beat.

---

## 🔴 The testing standard: "not 200"

A test that asserts a status code proves the route exists. It does not prove the
feature works. Every task in every tier plan carries tests that would **fail if
the feature were replaced with a plausible stub**.

### The rule

> For each test, ask: *what would make this fail?* If the answer is "only a
> crash", it is not a test.

This repo has paid for that rule five times, recorded as trap #9: a 2-element
vector fixture, `mm` tests whose query terms did not overlap, a pin test with no
baseline assertion, a judged set scoring 1.000 for everything, and a fast-lane
test asserting on a field the adapter never returns.

### What this looks like in practice

| ❌ Proves nothing | ✅ Proves the feature |
|---|---|
| `assert r.status_code == 200` | `assert "Panasonic WhisperCeiling" in [h.title for h in r.hits]` |
| `assert len(suggestions) > 0` | `assert every suggestion is a term that exists in the index` |
| `assert recommendations` | `assert hit-rate@10 on held-out sessions > the popularity baseline` |
| `assert response["score"]` | `assert the score names WHICH attribute is missing` |
| `assert search works` | `assert the same query returns the same set from node A and node B` |

### Three assertions every feature test set needs

1. **A positive** — the feature does the thing, named concretely.
2. **A discriminator** — something that WOULD be returned is correctly excluded.
   (An excluded product does not autocomplete. Another tenant's product is
   absent. A stale version is dropped.)
3. **A guard on the guard** — the test would fail if the fixture stopped
   discriminating. `test_the_check_can_actually_fail` in
   `tests/test_module_reachability.py` is the pattern.

### Live services, no mocks

The convention is TDD against live Postgres and Solr — it is how the core found
~14 defects. `live`-marked tests are **not** excluded from the default run; they
skip only when a service is down, so a broken Solr turns the suite red.

🔴 After every test run: `./ops/bin/init-db.sh && ./ops/bin/init-workbench.sh`.
The `db` fixture drops its tables at teardown and pytest-django flushes
Wagtail's root page. A green suite leaves the API serving 200s with no `rules`
table and the workbench answering 500 with `NoReverseMatch`.

🔴 The suite also empties **Postgres, the source of truth for the Solr
projection**. A rebuild run before reloading projects zero documents and reports
success. Reload with `tools/load_esci.py` before measuring anything.

---

## Definition of done, as a single checklist

Copy this into each task's final step.

```
- [ ] Reachable from a route, screen, or lane step — and a test drives it there
- [ ] test_module_reachability passes with no new exemption
- [ ] Self-describing: CAPABILITIES.md regenerated / table health-classified /
      diag.notes names the branch that ran
- [ ] Isolation: route classified with a test that PROVES it
- [ ] Layering: new module added to FORBIDDEN
- [ ] Entitlements and exclude_from_search_b honoured
- [ ] Merchandiser-visible where a merchandiser is affected
- [ ] Measured against the HUMAN judged set, baseline stated
- [ ] Tests carry a positive, a discriminator, and a guard on the guard
- [ ] Full suite green, ruff clean, dev environment restored
```

---

## What this roadmap does not decide

Stated so the boundary is deliberate:

- **Whether to turn on behavioural capture.** Tier 2 opens with it and cannot
  start without an answer. It needs a DPIA, and consent is opt-in with no
  default under GDPR and DPDP.
- **Which vertical sells first.** Field-audit section E sequences the model gaps
  — UoM, review text, contract pricing, compliance — by that answer, and it is a
  commercial call.
- **SaaS or on-premise.** The whole product currently rests on running inside
  the customer's infrastructure, which is what makes us not a processor. Tier 3's
  agentic work strengthens that argument; a SaaS pivot would invalidate it.
