# Feed Specification

**Status:** design, 2026-08-12. Companion to `2026-08-12-query-features-design.md`.

## 0. What a feed is here, and what it is not

A feed is **not** a product upload. It is a claim by one named source about one domain of one
record, at a stated version. `FragmentStore` keeps every claim; the Assembler decides which claim
wins per domain and folds the survivors into a Canonical Product Document.

That distinction is the whole design:

- An ERP can own price while a PIM owns copy and a WMS owns inventory, and **none of them can
  clobber the others** — a price feed physically cannot overwrite a title.
- A partial feed is normal, not an error. A price-only push is a first-class event.
- A stale event is dropped by the monotonic guard rather than silently winning a race.

**Consequence for anyone writing a feed:** send only what you own. A source that sends a whole
product because that was easier will take ownership of fields it has no business owning, and the
precedence config is the only thing standing between that and a bad title going live.

---

## 1. Transport

```
POST /feed/{domain}          one or more fragments for that domain
GET  /feed/status/{batch_id} what happened to a batch
```

`domain` is one of: `catalog`, `price`, `inventory`, `reviews`, `content`, `media`, `entitlement`.

**Why domain is in the path, not the body:** a batch that mixes domains cannot be authorised,
rate-limited or attributed per source, and a half-applied mixed batch leaves no clean thing to
retry. One domain per request keeps failure legible.

### Request envelope

```json
{
  "source_id": "erp",
  "batch_id": "2026-08-12T06:00:00Z-erp-001",
  "records": [ { "resolution_key": "...", "source_version": 1691827200, "payload": { } } ]
}
```

| Field | Meaning |
|---|---|
| `source_id` | Who is claiming. Must appear in the tenant's precedence config, or the feed is rejected — an unknown source silently outranking nothing is worse than a 400. |
| `batch_id` | Caller-supplied, echoed back. Makes a retry idempotent to reason about. |
| `resolution_key` | The identity this claim attaches to. See §2. |
| `source_version` | **Monotonic per (source, record, domain).** Epoch seconds or a source LSN. Anything lower than what is stored is DROPPED, not applied. |
| `payload` | Domain-shaped. See §3. |

`tenant_id` is **never** in the body. It comes from the authenticated caller, exactly as it does
for search — a feed that can name its own tenant can overwrite another tenant's catalogue.

### Response

```json
{"batch_id": "...", "accepted": 98, "dropped_stale": 2, "rejected": [{"resolution_key": "X", "reason": "..."}]}
```

🔴 **`dropped_stale` must be reported, never inferred from silence.** A source replaying an old
export would otherwise see `202 Accepted` and believe it had updated everything, when in fact the
monotonic guard discarded the lot. This has to be visible in the response and in the batch status.

---

## 2. Identity: `resolution_key`

Fragments from different systems have to meet somewhere. `resolution_key` is that meeting point,
and it is **the caller's job to state which identity space it is using**:

```
GTIN:00887961234567     global trade item number   (preferred)
MPN:NIKE:AZ-1234        manufacturer part number, brand-scoped
SKU:erp:100234          source-local SKU           (last resort)
```

**A prefixed key, always.** A bare `100234` from an ERP and a bare `100234` from a PIM are not the
same product, and nothing downstream can tell — the collision is invisible and permanent.

When a source can only offer `SKU:` keys, cross-source assembly for that record is impossible by
construction. That is a data problem to fix at the source, not something the Assembler can paper
over, and the ingestion report says so rather than quietly assembling half a product.

---

## 3. Payloads by domain

Only `catalog` is required for a product to exist. Every other domain enriches a record that may
not have arrived yet — see §4.

### 3.1 `catalog` — the PIM's claim

```json
{
  "record_type": "variant",
  "product_id": "P1001", "variant_id": "V3", "sku": "100234",
  "rollup_key": "P1001",
  "gtin": "00887961234567", "mpn": "AZ-1234",
  "site_id": "US", "catalog_id": "master", "locale": "en-US",
  "title":      {"en-US": "Ascend H12 Sit-In Kayak"},
  "short_desc": {"en-US": "12 ft sit-in kayak with adjustable seat"},
  "brand": "Ascend", "manufacturer": "White River Marine",
  "features": ["12 ft length", "Adjustable frame seat", "Rod holders"],
  "primary_category": "Boating > Kayaks > Sit-In Kayaks",
  "category_paths": ["Boating > Kayaks", "Fishing > Fishing Boats"],
  "attributes": [
    {"key": "color",  "value": "Sunrise",  "is_variant_axis": true},
    {"key": "length_ft", "value": 12,      "facetable": true},
    {"key": "hull_material", "value": "Polyethylene"}
  ]
}
```

**`is_variant_axis` is not decoration.** It is what lets a size or colour become a refinement
rather than free text, and what a "same product, different colour" rollup depends on.

### 3.2 `price` — the ERP's claim

```json
{"prices": [
  {"price_group": "default", "currency": "USD", "list_price": 899.99, "sale_price": 749.99},
  {"price_group": "pro",     "currency": "USD", "list_price": 849.99}
]}
```

Price is its own domain so a price change costs no re-embedding: it does not touch `content_hash`,
so the enrichment orchestrator skips every model call. That is measured, not theoretical
(`test_price_change_triggers_no_re_embedding`).

### 3.3 `inventory` — the WMS's claim

```json
{"status": "in_stock", "inventory_total": 42,
 "inventory_by_location": {"store-0142": 3, "dc-east": 39}, "lead_time_days": 2}
```

Highest-churn domain by far. It exists separately so a stock tick does not rewrite a document.

### 3.4 `reviews`, `content`, `media`, `entitlement`

```json
{"rating_avg": 4.6, "rating_bayesian": 4.4, "rating_count": 231}
{"long_desc": {"en-US": "..."}, "features": ["..."]}
{"images": [{"url": "https://.../hero.jpg", "role": "hero", "alt_text": "..."}]}
{"entitlement_tokens": ["public"], "state_restrictions": ["CA", "NY"], "channel_visibility": ["web"]}
```

⚠️ **`entitlement` is a security domain.** `state_restrictions` on regulated goods — ammunition,
knives, certain optics — decides what may lawfully be shown. It must never be inferred from a
catalog payload, and its source must outrank everything in the precedence config.

---

## 4. Ordering, and the orphan problem

Feeds arrive out of order. A price for a product whose catalog fragment has not landed is normal
during backfill, not an error.

Such fragments go to `orphan_fragments` and are **replayed when the catalog record appears**. The
table already exists. What matters operationally:

🔴 **Orphan count is a health metric, not a debug table.** A permanently growing orphan count means
a source is using a `resolution_key` nobody else uses — the two feeds will never meet, and every
search will show a product missing its price with no error anywhere. Ingestion must report it.

---

## 5. What happens after acceptance

```
POST /feed/{domain}
   └─ FragmentStore.put            monotonic guard; stale claims dropped here
        └─ Assembler.assemble      precedence per domain -> one CPD
             └─ EnrichmentOrchestrator   hash-gated; unchanged content = zero model calls
                  └─ SolrAdapter.upsert  the projection
```

**Accept and project are deliberately separate.** The feed endpoint returns once the claim is
durable in Postgres. Projection into Solr is asynchronous, because a Solr outage must not reject
a valid feed — Postgres is the source of truth and Solr is a disposable projection.

### Reindex

`build_projection` and `swap_alias` exist and are tested, and **have zero callers outside tests** —
blue/green reindex is currently untriggerable. Ingestion must expose it:

```
POST /admin/reindex    build a new collection, project everything, verify, swap the alias
```

Verify **before** swapping. Swapping to a collection that failed to build is an outage delivered
by the tool meant to prevent one.

---

## 6. Sourcing real catalogue data

Realistic data matters: every measurement in §3.7.1 of the query spec is only as good as the
corpus behind it, and 40 hand-written titles cannot exercise attribute explosion, variant rollups
or category depth.

🔴 **Bass Pro Shops cannot be used as a source.** Measured 2026-08-12: `https://www.basspro.com/`,
`/sitemap.xml` and category pages all return **HTTP 403** from a WAF, with a browser User-Agent —
`robots.txt` itself is blocked, so their stated crawling terms cannot even be read. Working around
that would mean circumventing a deliberate access control without knowing what the owner permits.
**Not done.**

Legitimate routes, in order of preference:

1. **An affiliate or partner product feed.** Bass Pro runs an affiliate programme; partners receive
   a product feed built for exactly this. This is the intended path and it is licensed.
2. **A retailer that publishes machine-readable data** — an open sitemap plus JSON-LD `Product`
   markup, or a public API.
3. **An open product dataset** (e.g. Hugging Face retail datasets, Open Food Facts for grocery).
   Licensed, bulk, and no access-control question.
4. **A synthetic outdoor catalogue** generated in this feed's shape. Honest, immediate, and enough
   to prove ingestion — but **it must never be used to make a relevance claim**, because judged
   sets built on generated titles measure the generator.
