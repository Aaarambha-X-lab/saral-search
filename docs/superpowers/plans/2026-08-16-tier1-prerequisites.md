# Tier 1 — Prerequisites Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Read `2026-08-16-roadmap-three-tiers.md` first.** It defines the anti-silo
> contract and the testing standard every task here is written against.

**Goal:** Remove the three gaps that end a customer conversation before the
product's actual differentiators are reached — an unreplicated index, a search
box with no suggestions, and no way to see what search is doing.

**Architecture:** HA follows the path already chosen in the product document —
**not SolrCloud**. Postgres is the source of truth and search nodes hold no
state, so scaling is stateless API+Solr nodes behind a load balancer, each
rebuilt from Postgres. Autocomplete is a new pipeline-adjacent surface that
reuses the existing analyzer, entitlement filter and exclusion flag rather than
querying Solr its own way. Analytics extends Query Health rather than adding a
second dashboard.

**Tech Stack:** Python 3.13 / uv · FastAPI · SQLAlchemy Core · Solr 10 · Postgres 17 · pytest against live services, no mocks.

---

## Why these three, and why first

| Gap | Why it is a prerequisite, not a feature |
|---|---|
| **HA / replication** | `docs/product/anvi.md` states it plainly: replacing MDEX with an unreplicated single node "is a proposal a search architect should refuse — and we would rather say so here than in a proof-of-concept." Every other item on the roadmap is worthless if the index is not survivable. |
| **Autocomplete** | Every storefront search box has it. Its absence is visible in the first thirty seconds of a demo. We already index the terms and compute a vocabulary for the speller; there is simply no endpoint. |
| **Analytics** | A merchandiser cannot act on what they cannot see. Query Health exists and leads with fallback rate; there is no view of what is searched, what converts, or what a change did. |

**Current state, verified:**

- `SolrAdapter.build_projection` creates collections with `numShards=1,
  replicationFactor=1`.
- 22 HTTP routes; none is `/suggest` or `/autocomplete`.
- `Vocabulary.from_terms(adapter.terms("title_en", collection))` exists and
  feeds the speller only.
- `query_log` is best-effort, has no user/session/IP column by design, and a
  test enforces that.

---

## File Structure

**Created**

| File | Responsibility |
|---|---|
| `src/csearch/query/suggest.py` | `Suggester`: prefix suggestions over indexed terms and popular queries. Engine-agnostic; takes an adapter port. |
| `src/csearch/observe/analytics.py` | `SearchAnalytics`: aggregates over `query_log`, the numbers Query Health and the new screen both read. |
| `ops/bin/add-search-node.sh` | Build a second stateless node from Postgres and register it behind the proxy. |
| `ops/HA.md` | The operator runbook: add a node, drain a node, verify parity. |
| `tests/query/test_suggest.py` | Suggester behaviour. |
| `tests/api/test_suggest_api.py` | The route, its isolation, and its exclusions. |
| `tests/observe/test_analytics.py` | Aggregation correctness. |
| `tests/ha/test_node_parity.py` | Two nodes answer identically. `live`-marked. |

**Modified**

| File | Change |
|---|---|
| `src/csearch/index/adapter.py` · `solr.py` | `suggest_terms()` on the port and the implementation. |
| `src/csearch/api/app.py` · `schemas.py` · `deps.py` | `GET /suggest`, `GET /analytics/queries`. |
| `src/csearch/workbench/views.py` · `templates/` | Query Health gains the new numbers; a link from a failing query to the suggester. |
| `tests/api/test_isolation_boundary.py` | Two new routes classified with tests that prove isolation. |
| `tests/test_layering.py` | `observe` boundaries if not already present. |
| `docs/product/anvi.md` | The "honest gap" paragraph changes when HA lands. |

---

# PHASE 1 — Autocomplete

Deliberately first. It is the smallest, it is the most visible, and it exercises
the anti-silo contract end to end on a low-risk feature.

### Task 1: The adapter can return prefix terms

**Files:**
- Modify: `src/csearch/index/adapter.py`, `src/csearch/index/solr.py`
- Test: `tests/index/test_suggest_terms.py`

- [ ] **Step 1: Write the failing test**

Create `tests/index/test_suggest_terms.py`:

```python
"""Prefix terms from the index itself.

Not a separate suggestion dictionary: a suggester with its own vocabulary
suggests words the catalogue no longer contains, which is exactly the failure
the speller's docstring already warns about ("a speller suggesting terms that no
longer exist is worse than no speller").
"""

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


def product(sku: str, title: str) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="suggest", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": title}, brand="Acme"),
    )


@pytest.fixture
def adapter(solr_url):
    a = SolrAdapter(solr_url)
    try:
        a.build_projection(COLLECTION, "catalog")
    except Exception:
        pass
    a.upsert([product("SG1", "Bathroom Ceiling Fan"),
              product("SG2", "Bathroom Cabinet"),
              product("SG3", "Garden Hose")], COLLECTION)
    a.commit(COLLECTION)
    yield a
    a.delete_by_query(COLLECTION, "tenant_id:suggest")


def test_a_prefix_returns_terms_that_start_with_it(adapter):
    terms = adapter.suggest_terms("title_en", "bath", COLLECTION, limit=10)
    assert terms, "no terms returned for a prefix that is in the index"
    assert all(t.startswith("bath") for t in terms), (
        f"terms not matching the prefix came back: {terms}"
    )


def test_every_suggested_term_actually_exists_in_the_index(adapter):
    """The discriminator. A suggester that invents plausible words is worse than
    none: the shopper clicks a suggestion and gets zero results."""
    from csearch.model.plan import LexicalStrategy, RetrievalPlan

    for term in adapter.suggest_terms("title_en", "bath", COLLECTION, limit=10):
        hits = adapter.query(RetrievalPlan(
            strategies=[LexicalStrategy(fields={"title_en": 1.0}, query=term)],
            match_mode="any", rows=1), COLLECTION).total
        assert hits > 0, f"suggested {term!r}, which matches nothing"


def test_a_prefix_with_no_match_returns_empty_not_noise(adapter):
    assert adapter.suggest_terms("title_en", "zzqx", COLLECTION, limit=10) == []


def test_the_limit_is_respected(adapter):
    assert len(adapter.suggest_terms("title_en", "", COLLECTION, limit=2)) <= 2
```

- [ ] **Step 2: Run it to verify it fails**

Run: `uv run pytest tests/index/test_suggest_terms.py -v`

Expected: `AttributeError: 'SolrAdapter' object has no attribute 'suggest_terms'`

- [ ] **Step 3: Add it to the port, then the implementation**

In `src/csearch/index/adapter.py`, beside `terms()`:

```python
    def suggest_terms(self, field: str, prefix: str, collection: str,
                      limit: int = 10) -> list[str]:
        """Indexed terms beginning with `prefix`, most frequent first.

        Terms come from the INDEX, not from a separate dictionary, for the same
        reason the speller's vocabulary does: a suggester with its own word list
        offers words the catalogue no longer contains.
        """
        ...
```

In `src/csearch/index/solr.py`:

```python
    def suggest_terms(self, field: str, prefix: str, collection: str,
                      limit: int = 10) -> list[str]:
        r = self._client.get(
            f"{self._base}/{collection}/terms",
            params={
                "terms.fl": field,
                "terms.prefix": prefix,
                "terms.limit": limit,
                "terms.sort": "count",   # frequency, not alphabetical
                "wt": "json",
            },
        )
        r.raise_for_status()
        flat = r.json().get("terms", {}).get(field, [])
        # Solr returns a flat [term, count, term, count, ...] array.
        return [flat[i] for i in range(0, len(flat), 2)]
```

- [ ] **Step 4: Run it to verify it passes**

Run: `uv run pytest tests/index/test_suggest_terms.py -v`

Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add src/csearch/index/adapter.py src/csearch/index/solr.py tests/index/test_suggest_terms.py
git commit -m "feat(index): prefix terms from the index for autocomplete

Terms come from the index rather than a separate dictionary, for the same reason
the speller's vocabulary does: a suggester with its own word list offers words
the catalogue no longer contains."
```

---

### Task 2: The `Suggester`, and the exclusions it must honour

🔴 **This is where autocomplete stops being a silo.** A suggester that queries
Solr its own way bypasses entitlements and `exclude_from_search_b`, and a
merchandiser's exclusion that leaks through the search box is the same defect as
one that leaks through search.

**Files:**
- Create: `src/csearch/query/suggest.py`
- Test: `tests/query/test_suggest.py`

- [ ] **Step 1: Write the failing test**

Create `tests/query/test_suggest.py`:

```python
"""Suggestions obey every rule search obeys.

A suggester that queries the index its own way is a second retrieval path with
its own bugs. The three that matter:

  tenant isolation      trap #8 was two tenants sharing a site_id
  entitlements          applied during retrieval, never after
  exclude_from_search   a merchandiser's exclusion must not leak through the
                        search box
"""

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Merchandising, Scope
from csearch.model.enums import RecordType
from csearch.query.suggest import Suggester

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


def product(tenant: str, sku: str, title: str, excluded: bool = False,
            tokens: list[str] | None = None) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id=tenant, site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": title}, brand="Acme"),
        merchandising=Merchandising(exclude_from_search=excluded),
        eligibility=__import__("csearch.model.document", fromlist=["Eligibility"])
            .Eligibility(entitlement_tokens=tokens or ["public"]),
    )


@pytest.fixture
def suggester(solr_url):
    adapter = SolrAdapter(solr_url)
    try:
        adapter.build_projection(COLLECTION, "catalog")
    except Exception:
        pass
    adapter.upsert([
        product("sug_a", "SA1", "Zephyr Bathroom Fan"),
        product("sug_a", "SA2", "Zephyr Secret Prototype", excluded=True),
        product("sug_a", "SA3", "Zephyr Trade Only", tokens=["trade"]),
        product("sug_b", "SB1", "Zephyr Rival Product"),
    ], COLLECTION)
    adapter.commit(COLLECTION)
    yield Suggester(adapter, COLLECTION)
    for t in ("sug_a", "sug_b"):
        adapter.delete_by_query(COLLECTION, f"tenant_id:{t}")


def _titles(results) -> list[str]:
    return [r.text for r in results]


def test_a_prefix_returns_a_matching_product(suggester):
    out = suggester.suggest("zephyr bath", tenant_id="sug_a",
                            entitlement_tokens=["public"])
    assert any("Bathroom Fan" in t for t in _titles(out)), _titles(out)


def test_an_excluded_product_never_appears(suggester):
    """THE discriminator. 'Secret Prototype' is in the index and matches the
    prefix; a suggester that queries Solr its own way would offer it."""
    out = suggester.suggest("zephyr", tenant_id="sug_a",
                            entitlement_tokens=["public"])
    assert not any("Secret Prototype" in t for t in _titles(out)), (
        "an excluded product was suggested -- the exclusion is applied to search "
        "and not to autocomplete, which is the same leak through a second door"
    )


def test_a_product_the_caller_is_not_entitled_to_never_appears(suggester):
    out = suggester.suggest("zephyr", tenant_id="sug_a",
                            entitlement_tokens=["public"])
    assert not any("Trade Only" in t for t in _titles(out))


def test_an_entitled_caller_DOES_see_it(suggester):
    """The guard on the guard: without this, the previous test would pass on a
    suggester that returns nothing at all."""
    out = suggester.suggest("zephyr", tenant_id="sug_a",
                            entitlement_tokens=["public", "trade"])
    assert any("Trade Only" in t for t in _titles(out))


def test_another_tenants_product_never_appears(suggester):
    out = suggester.suggest("zephyr", tenant_id="sug_a",
                            entitlement_tokens=["public"])
    assert not any("Rival Product" in t for t in _titles(out))


def test_an_empty_prefix_returns_nothing_rather_than_the_catalogue(suggester):
    """A blank box must not stream the whole index."""
    assert suggester.suggest("", tenant_id="sug_a",
                             entitlement_tokens=["public"]) == []


def test_a_single_character_is_refused(suggester):
    """One letter matches most of the catalogue and costs a full scan for a
    suggestion nobody can use."""
    assert suggester.suggest("z", tenant_id="sug_a",
                             entitlement_tokens=["public"]) == []


def test_results_are_capped(suggester):
    out = suggester.suggest("zephyr", tenant_id="sug_a",
                            entitlement_tokens=["public"], limit=1)
    assert len(out) <= 1
```

- [ ] **Step 2: Run it to verify it fails**

Run: `uv run pytest tests/query/test_suggest.py -v`

Expected: `ModuleNotFoundError: No module named 'csearch.query.suggest'`

- [ ] **Step 3: Write the implementation**

Create `src/csearch/query/suggest.py`:

```python
"""Autocomplete, over the SAME retrieval path search uses.

Why not the Solr suggester component
------------------------------------
Solr's suggester builds its own dictionary from a field, and that dictionary
knows nothing about tenants, entitlements or `exclude_from_search_b`. Every
suggestion it produced would be a hole through three boundaries the rest of the
system checks. So this issues a real, filtered query and returns titles -- the
cost is a query rather than a dictionary lookup, and correctness is not
optional.

Product suggestions, not term suggestions
-----------------------------------------
A shopper typing "bath" wants "Bathroom Ceiling Fan", not the token "bathroom".
Terms are useful for the speller and useless in a search box.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan

MIN_PREFIX = 2


@dataclass(frozen=True)
class Suggestion:
    text: str
    doc_id: str


class Suggester:
    def __init__(self, adapter, collection: str) -> None:
        self._adapter = adapter
        self._collection = collection

    def suggest(self, prefix: str, tenant_id: str,
                entitlement_tokens: list[str] | None = None,
                site_id: str | None = None,
                limit: int = 8) -> list[Suggestion]:
        prefix = prefix.strip()
        if len(prefix) < MIN_PREFIX:
            # A blank box must not stream the catalogue, and one character
            # matches most of it for a suggestion nobody can use.
            return []

        filters = [Filter(field="tenant_id", values=[tenant_id])]
        if site_id:
            filters.append(Filter(field="site_id", values=[site_id]))
        if entitlement_tokens:
            filters.append(Filter(field="entitlement_tokens",
                                  values=list(entitlement_tokens)))

        plan = RetrievalPlan(
            strategies=[LexicalStrategy(
                fields={"title_en": 3.0, "brand_text": 1.0},
                # Trailing wildcard on the last token: "zephyr bath" should
                # match "Zephyr Bathroom Fan" before the shopper finishes.
                query=f"{prefix}*",
            )],
            filters=filters,
            match_mode="all_partial",
            exclude_from_search=True,
            rows=limit,
        )
        result = self._adapter.query(plan, self._collection)
        return [Suggestion(text=self._title_of(h), doc_id=h.doc_id)
                for h in result.hits if self._title_of(h)]

    @staticmethod
    def _title_of(hit) -> str:
        raw = hit.fields.get("display_min_s")
        if not raw:
            return ""
        try:
            return json.loads(raw).get("title", "") or ""
        except (ValueError, TypeError):
            return ""
```

⚠️ `RetrievalPlan` may not have an `exclude_from_search` flag. Read
`src/csearch/model/plan.py` and `src/csearch/query/stages/retrieve.py` to find
how the query pipeline excludes those products today, and use **that same
mechanism**. If retrieval applies it unconditionally, delete the argument and
note it in the docstring. Do not add a second way to express the same rule.

- [ ] **Step 4: Run it to verify it passes**

Run: `uv run pytest tests/query/test_suggest.py -v`

Expected: 8 passed

- [ ] **Step 5: Add the layering rule and commit**

`query` is already in `FORBIDDEN`, so no new entry is needed — confirm with
`uv run pytest tests/test_layering.py -q`.

```bash
git add src/csearch/query/suggest.py tests/query/test_suggest.py
git commit -m "feat(query): autocomplete over the same filtered retrieval path as search

NOT Solr's suggester component: its dictionary knows nothing about tenants,
entitlements or exclude_from_search_b, so every suggestion would be a hole
through three boundaries the rest of the system checks.

Suggests PRODUCTS, not terms. A shopper typing 'bath' wants 'Bathroom Ceiling
Fan', not the token 'bathroom'."
```

---

### Task 3: `GET /suggest`, isolated and classified

**Files:**
- Modify: `src/csearch/api/app.py`, `schemas.py`, `deps.py`
- Modify: `tests/api/test_isolation_boundary.py`
- Test: `tests/api/test_suggest_api.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/api/test_suggest_api.py`:

```python
"""The route. Note what is NOT asserted anywhere here: a bare 200."""

import pytest

pytestmark = pytest.mark.live


def test_a_suggestion_is_a_real_product_title(client, seeded_catalogue):
    r = client.get("/suggest", params={"q": "lagu"})
    assert r.status_code == 200
    texts = [s["text"] for s in r.json()["suggestions"]]
    assert texts, "no suggestions for a prefix that is in the catalogue"
    assert all(t.lower().startswith("lagu") or "lagu" in t.lower()
               for t in texts), texts


def test_every_suggestion_carries_the_doc_id_that_produced_it(client,
                                                              seeded_catalogue):
    """Without it a storefront cannot navigate straight to the product, which is
    the entire point of suggesting products rather than terms."""
    for s in client.get("/suggest", params={"q": "lagu"}).json()["suggestions"]:
        assert s["doc_id"]


def test_a_search_only_key_CAN_suggest(search_only_client, seeded_catalogue):
    """Autocomplete is a read. A storefront holds `search` alone and must be
    able to call it, or the feature is unusable where it is needed."""
    assert search_only_client.get("/suggest", params={"q": "lagu"}).status_code == 200


def test_an_anonymous_caller_cannot(anonymous_client):
    assert anonymous_client.get("/suggest", params={"q": "lagu"}).status_code == 401


def test_a_short_prefix_returns_an_empty_list_not_an_error(client):
    r = client.get("/suggest", params={"q": "l"})
    assert r.status_code == 200
    assert r.json()["suggestions"] == []
```

⚠️ `seeded_catalogue` does not exist. Read `tests/api/conftest.py` for how
existing API tests get products into the index and use that; if there is no
shared fixture, add one there rather than seeding inline in this file.

Add to `ISOLATION_TESTED` in `tests/api/test_isolation_boundary.py`:

```python
    ("GET", "/suggest"): "test_suggestions_never_cross_a_tenant_boundary",
```

And the test it names, in the same file:

```python
def test_suggestions_never_cross_a_tenant_boundary(client, rival_client,
                                                   seeded_catalogue):
    """Autocomplete is a second retrieval path, so it is a second place trap #8
    can happen: two tenants sharing a site_id and seeing each other's products.
    """
    mine = {s["text"] for s in client.get(
        "/suggest", params={"q": "lagu"}).json()["suggestions"]}
    theirs = {s["text"] for s in rival_client.get(
        "/suggest", params={"q": "lagu"}).json()["suggestions"]}
    assert mine, "the fixture produced no suggestions, so this proves nothing"
    assert not (mine & theirs), (
        f"both tenants were offered the same products: {mine & theirs}"
    )
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/api/test_suggest_api.py -v`

Expected: 404 on every route test.

- [ ] **Step 3: Add the schema, factory and route**

In `src/csearch/api/schemas.py`:

```python
class SuggestItem(BaseModel):
    text: str
    doc_id: str


class SuggestResponse(BaseModel):
    """`suggestions` is always present, even when empty. A storefront that has
    to distinguish "no key" from "no matches" will get it wrong."""

    suggestions: list[SuggestItem]
```

In `src/csearch/api/deps.py`, beside `vocabulary()`:

```python
    def suggester(self):
        """Uncached: it holds no state, and the adapter it wraps is shared."""
        from csearch.query.suggest import Suggester

        return Suggester(self.adapter, self.settings.collection)
```

In `src/csearch/api/app.py`:

```python
    @app.get("/suggest", response_model=SuggestResponse)
    def suggest(
        q: str,
        who: Annotated[Principal, Depends(searcher)],
        site_id: str | None = None,
        limit: int = 8,
    ) -> SuggestResponse:
        """Autocomplete. Requires `search`, not `admin`: a storefront holds
        `search` alone and is exactly who calls this.

        Tenant and entitlements come from the credential, as they do for
        /search. A suggester that took either as a parameter would be a second
        door into another tenant's catalogue.
        """
        items = services().suggester().suggest(
            q, tenant_id=who.tenant_id,
            entitlement_tokens=list(who.entitlement_tokens or ["public"]),
            site_id=site_id, limit=limit,
        )
        return SuggestResponse(
            suggestions=[SuggestItem(text=i.text, doc_id=i.doc_id) for i in items]
        )
```

⚠️ `searcher` and `who.entitlement_tokens` are guesses at existing names. Read
the `/search` route in `src/csearch/api/app.py` and copy exactly how it obtains
the principal and the entitlement tokens.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/api/test_suggest_api.py tests/api/test_isolation_boundary.py -v`

Expected: all pass, including the classification test.

- [ ] **Step 5: Full suite, restore, commit**

```bash
uv run pytest 2>&1 | tail -3
./ops/bin/init-db.sh && ./ops/bin/init-workbench.sh
git add src/csearch/api/ tests/api/
git commit -m "feat(api): GET /suggest, isolation-tested

Requires `search`, not `admin`: a storefront holds `search` alone and is exactly
who calls this. Tenant and entitlements come from the credential -- taking either
as a parameter would be a second door into another tenant's catalogue."
```

---

### Task 4: Measure it before claiming it

- [ ] **Step 1: Measure latency against the real catalogue**

```bash
uv run python - <<'PY'
import statistics, sys, time
sys.path.insert(0, "src")
from csearch.index.solr import SolrAdapter
from csearch.query.suggest import Suggester

s = Suggester(SolrAdapter("http://localhost:8983/solr"), "catalog_esci_v1")
samples = []
for prefix in ("bath", "ceil", "gard", "kitc", "offi", "blue", "stee", "wire"):
    t0 = time.perf_counter()
    out = s.suggest(prefix, tenant_id="acme", entitlement_tokens=["public"])
    samples.append((time.perf_counter() - t0) * 1000)
    print(f"{prefix:6} {len(out)} suggestions  {samples[-1]:6.1f} ms")
print(f"\nmedian {statistics.median(samples):.1f} ms  max {max(samples):.1f} ms")
PY
```

- [ ] **Step 2: Record it honestly**

Append the measurement to `docs/superpowers/specs/2026-08-15-field-audit.md`
under a new "Measured: autocomplete latency" heading, naming the machine and the
corpus size. 🔴 A suggester slower than ~50 ms is not usable in a search box —
if it is, say so and fix it rather than shipping the number quietly.

- [ ] **Step 3: Commit**

```bash
git add docs/superpowers/specs/2026-08-15-field-audit.md
git commit -m "docs: measured autocomplete latency on 4,998 products"
```

---

# PHASE 2 — Analytics a merchandiser can act on

### Task 5: `SearchAnalytics` over `query_log`

**Files:**
- Create: `src/csearch/observe/analytics.py`
- Test: `tests/observe/test_analytics.py`

- [ ] **Step 1: Write the failing test**

Create `tests/observe/test_analytics.py`:

```python
"""Aggregates over query_log.

query_log is BEST EFFORT by design -- telemetry must never fail a shopper's
search -- so these numbers are directional and the API must say so rather than
implying a ledger.
"""

import pytest

from csearch.observe.analytics import SearchAnalytics


@pytest.fixture
def analytics(db):
    return SearchAnalytics(db)


def test_top_queries_are_ordered_by_volume(analytics, logged_queries):
    logged_queries("acme", [("shoes", 5), ("hat", 2), ("coat", 9)])
    top = analytics.top_queries("acme", limit=3)
    assert [t.query for t in top] == ["coat", "shoes", "hat"]


def test_zero_result_queries_are_reported_separately(analytics, logged_queries):
    """Not the same thing as low-volume. A query nobody runs is fine; a query
    that returns nothing is a gap in the catalogue or the synonyms."""
    logged_queries("acme", [("kettle", 3)], hits=0)
    assert [z.query for z in analytics.zero_result_queries("acme")] == ["kettle"]


def test_the_fallback_rate_counts_queries_that_only_matched_after_loosening(
        analytics, logged_queries):
    """🔴 The number Query Health leads with. A nonsense query returned 207
    results on production, so zero-result counts hide failures and the fallback
    rate does not."""
    logged_queries("acme", [("aaa", 1)], fell_back=True)
    logged_queries("acme", [("shoes", 3)], fell_back=False)
    assert analytics.fallback_rate("acme") == pytest.approx(0.25)


def test_metrics_are_scoped_per_tenant(analytics, logged_queries):
    logged_queries("acme", [("shoes", 5)])
    logged_queries("globex", [("boots", 5)])
    assert [t.query for t in analytics.top_queries("acme", limit=10)] == ["shoes"]


def test_an_empty_log_returns_zero_not_a_division_error(analytics):
    assert analytics.fallback_rate("acme") == 0.0
    assert analytics.top_queries("acme", limit=10) == []
```

⚠️ `logged_queries` does not exist. Write it as a fixture in
`tests/observe/conftest.py` that inserts rows through `PostgresQueryLog` — the
real writer — rather than with raw SQL. A fixture that writes rows the
application never writes tests a shape nothing produces.

- [ ] **Step 2: Run to verify failure, then implement**

Run: `uv run pytest tests/observe/test_analytics.py -v` → `ModuleNotFoundError`.

Read `src/csearch/observe/querylog.py` for the real column names before writing
`analytics.py`; the columns below are illustrative and **must** be checked.

```python
"""Read-side aggregates over query_log.

Separate from PostgresQueryLog on purpose: that class must stay a fast,
best-effort writer on the search path, and an aggregate query is neither.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Engine, func, select

from csearch.observe.querylog import query_log


@dataclass(frozen=True)
class QueryCount:
    query: str
    count: int


class SearchAnalytics:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def top_queries(self, tenant_id: str, limit: int = 20) -> list[QueryCount]:
        stmt = (
            select(query_log.c.q, func.count().label("n"))
            .where(query_log.c.tenant_id == tenant_id)
            .group_by(query_log.c.q)
            .order_by(func.count().desc(), query_log.c.q)
            .limit(limit)
        )
        with self._engine.connect() as conn:
            return [QueryCount(q, n) for q, n in conn.execute(stmt)]

    def zero_result_queries(self, tenant_id: str,
                            limit: int = 20) -> list[QueryCount]:
        stmt = (
            select(query_log.c.q, func.count().label("n"))
            .where(query_log.c.tenant_id == tenant_id, query_log.c.hits == 0)
            .group_by(query_log.c.q)
            .order_by(func.count().desc(), query_log.c.q)
            .limit(limit)
        )
        with self._engine.connect() as conn:
            return [QueryCount(q, n) for q, n in conn.execute(stmt)]

    def fallback_rate(self, tenant_id: str) -> float:
        """The proportion of queries that only matched after the strict pass
        gave up. Query Health leads with this and not the zero-result count,
        because the pipeline loosens and a failing query returns the WRONG
        things rather than nothing -- which nobody reports as broken."""
        stmt = select(
            func.count().label("total"),
            func.count().filter(query_log.c.fell_back).label("loose"),
        ).where(query_log.c.tenant_id == tenant_id)
        with self._engine.connect() as conn:
            total, loose = conn.execute(stmt).one()
        return round(loose / total, 4) if total else 0.0
```

- [ ] **Step 3: Verify and commit**

Run: `uv run pytest tests/observe/test_analytics.py -v` → 5 passed.

```bash
git add src/csearch/observe/analytics.py tests/observe/
git commit -m "feat(observe): read-side aggregates over query_log

Separate from PostgresQueryLog on purpose: that must stay a fast, best-effort
writer on the search path, and an aggregate query is neither."
```

---

### Task 6: Put the numbers where the merchandiser already looks

🔴 **The anti-silo step.** A second dashboard is a silo with charts. These
numbers belong in Query Health (S7), and every failing query must link to the
screen that fixes it.

**Files:**
- Modify: `src/csearch/workbench/views.py`, `services.py`, `templates/workbench/health.html`
- Test: `tests/workbench/test_health_screen.py`

- [ ] **Step 1: Write the failing test**

```python
"""Query Health shows the new numbers, and links to where they get fixed.

Driven through the MOUNT, not through django.test.Client: trap #10 was
hard-coded paths passing all 29 view tests and 404ing on every click, because
the test client talks to the URLconf directly at /inspector/ while the app
serves /workbench/inspector/.
"""

import pytest

pytestmark = pytest.mark.live


def test_the_screen_shows_the_top_queries(workbench_client, logged_queries):
    logged_queries("acme", [("ceiling fan", 7)])
    body = workbench_client.get("/workbench/health/").text
    assert "ceiling fan" in body


def test_a_zero_result_query_links_to_the_synonyms_screen(workbench_client,
                                                          logged_queries):
    """The connection is the point: 'a screen that cannot be reached from the
    screen that found the problem does not get used.'"""
    logged_queries("acme", [("trainers", 4)], hits=0)
    body = workbench_client.get("/workbench/health/").text
    assert "/workbench/synonyms/" in body
    assert "trainers" in body


def test_the_link_carries_the_failing_term_so_the_form_is_prefilled(
        workbench_client, logged_queries):
    logged_queries("acme", [("trainers", 4)], hits=0)
    body = workbench_client.get("/workbench/health/").text
    assert "term=trainers" in body, (
        "the link does not carry the term, so the merchandiser has to retype it "
        "and the connection between the screens is decorative"
    )


def test_the_screen_leads_with_the_fallback_rate(workbench_client,
                                                 logged_queries):
    logged_queries("acme", [("aaa", 1)], fell_back=True)
    body = workbench_client.get("/workbench/health/").text
    assert "fallback" in body.lower()
```

⚠️ `workbench_client` must drive the FastAPI mount. Read
`tests/api/test_workbench_mount.py` for the existing pattern and reuse it.

- [ ] **Step 2: Implement, verify, commit**

Read `src/csearch/workbench/services.py` — it is the **only** module allowed to
reach into `csearch`, so `SearchAnalytics` is constructed there, not in a view.

```bash
uv run pytest tests/workbench/test_health_screen.py -v
git add src/csearch/workbench/ tests/workbench/
git commit -m "feat(workbench): Query Health shows top and zero-result queries

Every failing query links to the synonyms screen with the term already filled
in. A screen that cannot be reached from the screen that found the problem does
not get used."
```

---

# PHASE 3 — High availability

🔴 **Read `docs/superpowers/specs/2026-08-15-field-audit.md` §3 first.** A
docValues change cannot be made in a live collection, so any schema change in
this phase is a blue/green rebuild, not an edit.

### Task 7: A second node, built from Postgres

**The design is already decided and is NOT SolrCloud.** Postgres is the source of
truth and search nodes hold no state, so scaling is horizontal: stateless
API+Solr nodes behind a load balancer, each rebuilt from Postgres, no ZooKeeper
ensemble.

**Files:**
- Create: `ops/bin/add-search-node.sh`, `ops/HA.md`
- Test: `tests/ha/test_node_parity.py`

- [ ] **Step 1: Write the failing test**

```python
"""Two nodes, one answer.

The claim HA makes is not "there are two boxes" -- it is "a query returns the
same thing from either, and killing one changes nothing a shopper sees." That is
what this asserts.

Skips unless CSEARCH_SOLR_URL_B names a second node, so a single-node dev
machine does not turn the suite red for an infrastructure gap.
"""

import os

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.plan import LexicalStrategy, RetrievalPlan

pytestmark = pytest.mark.live

NODE_B = os.environ.get("CSEARCH_SOLR_URL_B")
COLLECTION = "catalog_esci_v1"

QUERIES = ["bathroom fan", "ceiling light", "garden hose", "office chair"]


@pytest.fixture
def nodes(solr_url):
    if not NODE_B:
        pytest.skip("CSEARCH_SOLR_URL_B is not set; single-node environment")
    return SolrAdapter(solr_url), SolrAdapter(NODE_B)


def _hits(adapter, q):
    plan = RetrievalPlan(
        strategies=[LexicalStrategy(fields={"title_en": 3.0}, query=q)],
        match_mode="all_partial", rows=20)
    return [h.doc_id for h in adapter.query(plan, COLLECTION).hits]


def test_both_nodes_hold_the_same_document_count(nodes):
    a, b = nodes
    ca = a.query(RetrievalPlan(rows=0), COLLECTION).total
    cb = b.query(RetrievalPlan(rows=0), COLLECTION).total
    assert ca == cb, f"node A has {ca} documents, node B has {cb}"
    assert ca > 0, "both nodes are empty, so this comparison proves nothing"


@pytest.mark.parametrize("q", QUERIES)
def test_both_nodes_return_the_same_results_in_the_same_order(nodes, q):
    """Same SET is not enough. Two nodes with different IDF return the same
    products in a different order, and a shopper paging through sees duplicates
    and gaps."""
    a, b = nodes
    assert _hits(a, q) == _hits(b, q), f"ranking diverged for {q!r}"


def test_the_comparison_can_actually_fail(nodes):
    """A guard on the guard: if the queries matched nothing, every assertion
    above would compare two empty lists."""
    a, _ = nodes
    assert any(_hits(a, q) for q in QUERIES)
```

- [ ] **Step 2: Write the node builder**

Create `ops/bin/add-search-node.sh`. It must:

1. Create the collection on the new node from the SAME configset, via
   `push-solr-config.sh`, not by copying files.
2. Project every document from Postgres using `IngestService.reindex()`.
   🔴 **Not `load_esci.py` and not `ingest()`** — the monotonic guard drops
   everything Postgres already holds, and the node comes up silently short.
   That was measured: `3,998 ingested, 1,000 dropped as stale`, exit 0.
3. Verify the count matches node A before reporting success.
4. Refuse to register the node with the proxy if the counts differ.

- [ ] **Step 3: Write `ops/HA.md`**

The operator runbook: add a node, drain a node for maintenance, verify parity,
and what to do when parity fails. State plainly that a node is rebuilt from
Postgres and never copied, so a corrupted index is fixed by rebuilding rather
than by repairing.

- [ ] **Step 4: Verify parity with a real second node**

```bash
CSEARCH_SOLR_URL_B=http://localhost:8984/solr uv run pytest tests/ha -v
```

- [ ] **Step 5: Update the product document**

`docs/product/anvi.md` currently says: *"The current deployment is a single Solr
node, a single shard, and no replication."* Change it only when it is no longer
true, and state exactly what IS true — how many nodes, behind what, rebuilt how.
🔴 Do not soften it into "highly available" without naming the arrangement.

- [ ] **Step 6: Commit**

```bash
git add ops/bin/add-search-node.sh ops/HA.md tests/ha/ docs/product/anvi.md
git commit -m "feat(ops): a second search node, built from Postgres and verified

Not SolrCloud: Postgres is the source of truth and search nodes hold no state,
so a node is REBUILT rather than replicated, and a corrupt index is fixed by
rebuilding.

The parity test asserts identical ORDER, not just an identical set: two nodes
with different IDF return the same products in a different order, and a shopper
paging through sees duplicates and gaps."
```

---

## Definition of done for Tier 1

```
- [ ] GET /suggest reachable, isolation-tested, honours entitlements and
      exclude_from_search_b, latency measured and recorded
- [ ] Query Health shows top / zero-result / fallback, each linking to the
      screen that fixes it, with the term prefilled
- [ ] Two nodes return identical results in identical order; the parity test
      skips rather than fails on a single-node machine
- [ ] docs/product/anvi.md states what is actually deployed
- [ ] test_module_reachability passes with no new exemption
- [ ] Full suite green, ruff clean, dev environment restored, ESCI reloaded
```

## Deliberately not in Tier 1

- **Query suggestions from popular searches.** Needs `query_log` volume and
  belongs with the behavioural work in Tier 2. Prefix-over-catalogue ships first
  because it works on day one with no data.
- **Revenue attribution.** Needs events. Tier 2.
- **Automatic failover and load-balancer configuration.** This plan produces a
  second node that provably agrees with the first; routing between them is the
  customer's proxy, and `ops/HA.md` documents the contract rather than shipping
  a load balancer.
