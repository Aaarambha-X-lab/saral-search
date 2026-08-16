# Tier 2 — Commodity Capabilities Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Read `2026-08-16-roadmap-three-tiers.md` first** for the anti-silo contract
> and the testing standard. **Read Phase 0 of this document before writing any
> code** — three of the four features cannot start until a decision is made.

**Goal:** Close the four gaps every competitor already has — personalization,
learning-to-rank, recommendations, and connectors — without building four
disconnected subsystems on top of data we do not have.

**Architecture:** Three of the four are blocked on the same missing input:
behavioural events. The capture layer is **built, tested and off by default**
pending a DPIA. So this plan opens with that decision, then builds a single
`signals/` module that all three read from, rather than three features each
inventing their own aggregation. The fourth — connectors — is independent, and
the one that matters for our go-to-market is an **Endeca configuration importer**,
not a Shopify plug-in.

**Tech Stack:** Python 3.13 / uv · SQLAlchemy Core · Postgres 17 · Solr 10 · ONNX Runtime · pytest against live services, no mocks.

---

# PHASE 0 — The decision that gates everything

🔴 **Do not skip to Phase 1.** Personalization, learning-to-rank and
recommendations are all functions of the same input, and none of them can be
built honestly without it.

## What exists

`docs/PRIVACY.md` and the events module already implement:

- Behavioural capture, **off** unless `CSEARCH_EVENT_PEPPER` is set
- Consent as an **input with no default** — `unknown` is treated as denied,
  because consent is opt-in under GDPR and India's DPDP Act and silence is not
  permission
- `subject_id = HMAC(pepper, tenant‖raw)`, so the raw identifier is never stored
- DSAR export and erase, taking the identifier in the **body** (a URL path would
  log it)
- Events never reach Solr, enforced by a test — a rebuild would otherwise
  silently undo an erasure
- Retention enforced by `ops/bin/purge-query-log.py` from cron, not by a policy
  document

## What must be decided, and by whom

| Question | Who decides | Why it blocks code |
|---|---|---|
| Do we run a DPIA and turn capture on for a design-partner tenant? | Ajay | Without events there is nothing to personalize, train or recommend from |
| Which tenant, and with what consent surface? | Ajay + customer | Consent is per event, stated by the storefront |
| What retention period? | Ajay | It sets the training window, so it sets what LTR can learn |

⚠️ **Rotating the pepper orphans old rows and breaks erasure for them.** Decide
the rotation policy before the first event, not after.

⚠️ **Pseudonymisation is not anonymisation.** Under GDPR and DPDP a
pseudonymised record remains personal data. It reduces risk and contains
breaches; it does not remove obligations.

## The honest fallback if the answer is no

If capture stays off, this tier reduces to:

- **Recommendations** from **catalogue structure only** — same category, shared
  attributes, variant siblings, bundle components. Weaker than co-purchase, and
  it must be labelled as such in the workbench rather than presented as
  behavioural.
- **Personalization** from **segments only**, which already exists.
- **Learning to rank** — **not possible**. Say so and stop. A model trained on
  synthetic clicks is a model of nothing, which is the reason it was deferred in
  the first place.

- [ ] **Step 1: Get the decision in writing**

Record it in `docs/superpowers/specs/2026-08-16-behavioural-decision.md`: the
answer, the tenant, the consent surface, the retention period, the pepper
rotation policy, and the date. A decision nobody wrote down is a decision that
gets re-litigated.

- [ ] **Step 2: If the answer is yes, turn it on for ONE tenant and measure**

```bash
# after the DPIA, on the design-partner deployment only
export CSEARCH_EVENT_PEPPER="<from the secret store, never a literal>"
```

Then wait. **Do not build Phase 2 or 3 until there is real traffic** — the
volume thresholds are stated in each phase and they are not negotiable, because
a model below them is worse than the ranking it replaces.

---

# PHASE 1 — One signals module, not three

🔴 **The anti-silo requirement of this tier.** Personalization, LTR and
recommendations all need "what did shoppers do with this product". Built
separately, they produce three aggregation paths that disagree, and the first
production question — "why did the recommender and the ranker rank this
differently?" — becomes unanswerable.

### Task 1: `signals/` — aggregates over events, read by everything downstream

**Files:**
- Create: `src/csearch/signals/__init__.py`, `model.py`, `schema.py`, `store.py`
- Test: `tests/signals/test_signal_store.py`
- Modify: `tests/conftest.py`, `ops/bin/init-db.sh`, `tests/test_layering.py`, `src/csearch/api/app.py` (health buckets)

- [ ] **Step 1: Write the failing test**

Create `tests/signals/test_signal_store.py`:

```python
"""Behavioural aggregates, computed once and read by three features.

Built separately, personalization, LTR and recommendations produce three
aggregation paths that disagree, and "why did the recommender and the ranker
rank this differently?" becomes unanswerable.
"""

import pytest

from csearch.signals.store import SignalStore


@pytest.fixture
def signals(db):
    return SignalStore(db)


def test_a_product_accumulates_views_and_purchases(signals, recorded_events):
    recorded_events("acme", doc_id="acme!US!S1", views=10, purchases=2)
    s = signals.for_doc("acme", "acme!US!S1")
    assert s.views == 10
    assert s.purchases == 2


def test_conversion_rate_is_purchases_over_views(signals, recorded_events):
    recorded_events("acme", doc_id="acme!US!S1", views=10, purchases=2)
    assert signals.for_doc("acme", "acme!US!S1").conversion_rate == pytest.approx(0.2)


def test_a_product_with_no_views_has_a_conversion_rate_of_zero_not_an_error(
        signals):
    assert signals.for_doc("acme", "acme!US!NEW").conversion_rate == 0.0


def test_a_product_with_ONE_view_and_one_purchase_is_not_ranked_perfect(
        signals, recorded_events):
    """🔴 The trap that makes naive behavioural ranking worse than none. A raw
    rate puts a 1-of-1 product above a 900-of-5000 product, so the newest and
    least-known item ranks first for every query."""
    recorded_events("acme", doc_id="acme!US!LUCKY", views=1, purchases=1)
    recorded_events("acme", doc_id="acme!US!PROVEN", views=5000, purchases=900)
    lucky = signals.for_doc("acme", "acme!US!LUCKY").smoothed_conversion
    proven = signals.for_doc("acme", "acme!US!PROVEN").smoothed_conversion
    assert proven > lucky, (
        f"a 1-of-1 product ({lucky:.4f}) outranked a 900-of-5000 product "
        f"({proven:.4f}); the rate is not smoothed"
    )


def test_signals_are_scoped_per_tenant(signals, recorded_events):
    recorded_events("acme", doc_id="shared!US!S1", views=10)
    assert signals.for_doc("globex", "shared!US!S1").views == 0


def test_co_occurrence_is_symmetric(signals, recorded_events):
    """A viewed with B is B viewed with A. An asymmetric table means the
    recommendation depends on which product the shopper happened to open
    first."""
    recorded_events("acme", session="s1", viewed=["A", "B"])
    assert signals.co_viewed("acme", "A") == ["B"]
    assert signals.co_viewed("acme", "B") == ["A"]


def test_a_single_session_does_not_create_a_recommendation(signals,
                                                           recorded_events):
    """🔴 One co-view is coincidence. Recommending from it exposes one
    shopper's session to everyone, which is a privacy leak dressed as a
    feature."""
    recorded_events("acme", session="s1", viewed=["A", "RARE"])
    assert "RARE" not in signals.co_viewed("acme", "A", min_sessions=2)
```

⚠️ `recorded_events` must write through the **real** event store, so the
aggregates are computed over the shape production actually produces. Put it in
`tests/signals/conftest.py`.

- [ ] **Step 2: Run to verify failure, then implement**

`src/csearch/signals/model.py` must include smoothing. State the prior
explicitly:

```python
# Bayesian smoothing toward the catalogue mean. Without it, a product with one
# view and one purchase has a 100% conversion rate and outranks everything --
# so the newest and least-known item wins every query, which is the opposite of
# what behavioural ranking is for.
#
# PRIOR_STRENGTH is how many "average" observations a product is credited with
# before its own data counts. 50 is a starting point, NOT a measured value:
# tune it against nDCG on the human judged set and record what you measured.
PRIOR_STRENGTH = 50
```

- [ ] **Step 3: Wire the boundaries**

- `tests/test_layering.py`: add `"signals": ("csearch.index", "csearch.query",
  "httpx", "sqlalchemy")` to `FORBIDDEN`, exempting `signals/store.py` and
  `signals/schema.py` — the same arrangement as `rules/` and `registry/`.
- `tests/conftest.py` and `ops/bin/init-db.sh`: import `csearch.signals.schema`.
- `src/csearch/api/app.py`: classify the new tables in `HEALTH_OPTIONAL_TABLES`
  with the reason — search must keep serving when signals are absent.
- `tests/api/test_health_covers_schema.py`: add the import to `_all_tables()`.

- [ ] **Step 4: Verify and commit**

```bash
uv run pytest tests/signals tests/test_layering.py tests/api/test_health_covers_schema.py -v
git add src/csearch/signals/ tests/signals/ tests/conftest.py ops/bin/init-db.sh tests/test_layering.py tests/api/ 
git commit -m "feat(signals): one aggregation path for personalization, LTR and recommendations

Built separately they would produce three paths that disagree, and 'why did the
recommender and the ranker rank this differently?' becomes unanswerable.

Conversion is smoothed toward the catalogue mean: a raw rate puts a 1-of-1
product above a 900-of-5000 product, so the newest item wins every query."
```

---

# PHASE 2 — Recommendations

**Volume threshold:** at least **10,000 sessions** with two or more product
views. Below that, co-occurrence is noise and the catalogue-structure fallback
is genuinely better. Measure before building.

### Task 2: A recommender with an offline evaluation, before an endpoint

🔴 **Order matters here.** Build the evaluation first, then the recommender. A
recommender shipped without one is a black box whose quality nobody can argue
about — which is exactly what the product document criticises competitors for.

**Files:**
- Create: `tools/eval_recommendations.py`, `src/csearch/recommend/engine.py`
- Test: `tests/recommend/test_engine.py`

- [ ] **Step 1: Write the evaluation harness first**

`tools/eval_recommendations.py` must:

1. Hold out the **last** product view of each session (not a random one — the
   task is predicting what comes next, and a random hold-out leaks the future).
2. Ask the recommender for K products given everything before it.
3. Report **hit-rate@K** and **MRR**.
4. Report the same metrics for two baselines: **most-popular** and
   **same-category-random**.

🔴 **A recommender that does not beat most-popular is not a recommender.** That
comparison is the whole point of the harness, and it is the number that decides
whether Phase 2 ships at all.

- [ ] **Step 2: Write the failing tests**

```python
"""Recommendations, judged against baselines rather than eyeballed."""

import pytest

from csearch.recommend.engine import Recommender


def test_a_co_viewed_product_is_recommended(recommender, recorded_events):
    recorded_events("acme", sessions=[["A", "B"]] * 5)
    assert "B" in [r.doc_id for r in recommender.similar("acme", "A", limit=5)]


def test_the_seed_product_is_never_recommended_to_itself(recommender,
                                                         recorded_events):
    """It looks like a bug to a shopper and it wastes a slot."""
    recorded_events("acme", sessions=[["A", "B"]] * 5)
    assert "A" not in [r.doc_id for r in recommender.similar("acme", "A")]


def test_an_excluded_product_is_never_recommended(recommender, recorded_events,
                                                  excluded_product):
    """The same boundary autocomplete has to honour. A merchandiser's exclusion
    that leaks through a recommendation carousel is the same leak through a
    third door."""
    recorded_events("acme", sessions=[["A", excluded_product]] * 5)
    assert excluded_product not in [r.doc_id
                                    for r in recommender.similar("acme", "A")]


def test_an_out_of_stock_product_is_not_recommended(recommender,
                                                    recorded_events):
    """Recommending something unbuyable is worse than recommending nothing."""
    ...


def test_recommendations_do_not_cross_a_tenant_boundary(recommender,
                                                        recorded_events):
    recorded_events("acme", sessions=[["A", "B"]] * 5)
    assert recommender.similar("globex", "A") == []


def test_a_cold_product_falls_back_to_catalogue_structure(recommender):
    """A product with no behavioural data must still recommend SOMETHING --
    same category, shared attributes, variant siblings -- and must SAY that is
    what it did."""
    out = recommender.similar("acme", "acme!US!BRAND-NEW", limit=5)
    assert out
    assert all(r.reason == "catalogue_structure" for r in out)


def test_every_recommendation_carries_its_reason(recommender, recorded_events):
    """🔴 The differentiator, applied here. Auto-recommendation exists elsewhere
    as a black box; a merchandiser asking 'why is this showing?' gets no answer.
    Ours answers."""
    recorded_events("acme", sessions=[["A", "B"]] * 5)
    out = recommender.similar("acme", "A", limit=5)
    assert all(r.reason for r in out)
    assert any(r.reason == "co_viewed" for r in out)
```

- [ ] **Step 3: Implement, then MEASURE before exposing**

```bash
uv run python tools/eval_recommendations.py
```

Expected output shape:

```
sessions held out      : 12,431
hit-rate@10  most-popular      : 0.0xx   <- the bar
hit-rate@10  same-category     : 0.0xx
hit-rate@10  co-view           : 0.xxx
MRR          co-view           : 0.xxx
```

🔴 **If co-view does not beat most-popular, stop.** Record the number, ship the
catalogue-structure fallback labelled as such, and do not add the endpoint.

- [ ] **Step 4: Only then, the endpoint and the surface**

`GET /recommend/{doc_id}` — classified in `ISOLATION_TESTED` with a test that
proves a tenant cannot pull another's recommendations. And the workbench needs a
screen showing what is recommended for a product **and why**, or a merchandiser
cannot override it.

- [ ] **Step 5: Commit with the measurement in the message**

---

# PHASE 3 — Personalization and learning to rank

**Volume threshold for LTR:** at least **100,000 judged impressions** across at
least 5,000 distinct queries. Below that the model memorises head queries and
degrades the tail, and the tail is where search earns its keep.

### Task 3: Personalization as a ranking signal, measured like any other

Segment-based personalization already exists — a segment page beats a generic
page at the same depth. This adds behavioural affinity: a shopper who repeatedly
views one brand or category gets a ranking nudge.

🔴 **It must move nDCG@10 on the human judged set, or it does not ship.** That is
the repo's standing rule and personalization does not get an exemption because
it feels obviously good.

⚠️ **The measurement problem, stated plainly:** the ESCI judged set has no
per-shopper labels, so it cannot measure personalization at all. Either build a
session-held-out evaluation like Phase 2's, or state that personalization ships
on an A/B test rather than an offline metric — and then actually run the A/B.
Do not claim an offline number the harness cannot produce.

- [ ] **Step 1: Decide and write down which evaluation applies**
- [ ] **Step 2: Build the affinity signal in `signals/`, not in the ranker**
- [ ] **Step 3: Add it as one term in the existing ranking stack**
- [ ] **Step 4: Measure. Record the baseline it beat.**
- [ ] **Step 5: Expose the per-request toggle and name it in `diag.notes`** —
      a request must be able to say whether personalization applied, or a
      support ticket about "wrong results" is unanswerable.

### Task 4: Learning to rank — only above the threshold

- [ ] **Step 1: Count. If below 100,000 judged impressions, stop and record it.**
- [ ] **Step 2: Build features from `signals/`, never from a second aggregation**
- [ ] **Step 3: Train offline, evaluate on the human judged set**
- [ ] **Step 4: 🔴 Ship behind a flag, default OFF, with the measured delta**

---

# PHASE 4 — The connector that matters

Independent of everything above. Can start any time.

### Task 5: The Endeca configuration importer

Every competitor has dozens of connectors. Building the twenty-first Shopify
plug-in wins nothing. **The importer that matters is the one that reads a
customer's existing Endeca configuration** — because that is the wedge the whole
product is positioned on, and "years of merchandising configuration would have
to be rebuilt" is named as the reason migrations die.

**Files:**
- Create: `src/csearch/migrate/endeca/`, `tools/endeca_coverage.py`
- Test: `tests/migrate/test_endeca_import.py`

- [ ] **Step 1: Write the failing tests**

```python
"""Reads an Endeca configuration and reports what it could and could NOT map.

The coverage REPORT is the product, not the importer. A migration tool that
silently drops 30% of a customer's configuration is worse than no tool, because
the gap is discovered in production by a merchandiser who trusted it.
"""

def test_a_dimension_becomes_an_attribute_definition(importer, endeca_fixture):
    ...

def test_a_dimension_value_ordering_is_preserved(importer, endeca_fixture):
    """Manual facet ordering is merchandising work someone did by hand. Losing
    it silently is losing the thing the customer was afraid of losing."""
    ...

def test_a_thesaurus_entry_becomes_a_synonym_set(importer, endeca_fixture):
    ...

def test_a_BROADER_thesaurus_relation_is_reported_as_UNMAPPABLE(importer,
                                                                endeca_fixture):
    """🔴 We have synonyms only -- equivalent sets and one-way expansion. The
    product document already admits a thesaurus is roadmap, not shipping. The
    importer must SAY so per entry rather than importing something adjacent."""
    report = importer.load(endeca_fixture)
    assert any(u.kind == "thesaurus_broader" for u in report.unmapped)


def test_the_coverage_report_names_every_unmapped_item_with_a_reason(
        importer, endeca_fixture):
    report = importer.load(endeca_fixture)
    assert all(u.reason for u in report.unmapped)


def test_the_coverage_percentage_is_computed_not_asserted(importer,
                                                          endeca_fixture):
    report = importer.load(endeca_fixture)
    assert report.coverage == pytest.approx(
        report.mapped_count / (report.mapped_count + len(report.unmapped)))
```

- [ ] **Step 2: Implement dimensions → registry, thesaurus → synonyms, rules → rules**
- [ ] **Step 3: The coverage report is the deliverable** — `tools/endeca_coverage.py`
      prints the percentage the product document says the importer exists to print.
- [ ] **Step 4: Commit**

---

## Definition of done for Tier 2

```
- [ ] The behavioural decision is written down, with tenant, consent surface,
      retention and pepper rotation
- [ ] signals/ is the ONLY aggregation path; layering and health wired
- [ ] Recommendations beat most-popular on hit-rate@10, or are not shipped
- [ ] Every recommendation carries its reason, and a merchandiser can see it
- [ ] Excluded, out-of-stock and other-tenant products never recommended
- [ ] Personalization and LTR each state which evaluation applies and what
      baseline they beat -- or state that they cannot be measured offline
- [ ] Endeca importer reports coverage and names every unmapped item
- [ ] Full suite green, ruff clean, dev environment restored
```

## Deliberately not in Tier 2

- **Real-time personalization within a session.** Needs a session store and a
  latency budget; batch affinity first, and measure whether real-time adds
  anything before paying for it.
- **Shopify / SFCC / ATG connectors.** The adapter contract is defined and
  stable. Build them when a customer needs one, not speculatively.
- **A recommendation model.** Co-occurrence with smoothing first. A neural
  recommender before co-occurrence has been beaten is optimising the wrong thing.
