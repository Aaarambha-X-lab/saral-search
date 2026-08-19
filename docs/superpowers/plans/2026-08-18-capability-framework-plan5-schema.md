# Capability Framework — Plan 5: Schema correctness and discovery

**Covers:** R33 (cross-document attribute type conflict), R34 (`GET /schema/discovered`)

## Execution record — 2026-08-18

**1321 → 1333 passed**, exit 0, `ruff check .` clean. Evidence: **124 assertions
across 28 requirements, none non-passing.**

### The bug

`index/mapping.py::_attr_field` typed an attribute by the Python value of THAT
document:

```
doc1: size = 10      -> attr_i_size
doc2: size = "10.5"  -> attr_s_size
```

One attribute, two Solr fields. The facet shows half the catalogue, a range filter
matches half the documents, and nothing errors. On a 400k push it corrupts quietly.

### Scope, measured before designing

This can only happen on the **value-type fallback** path. When a registry policy
exists, `definition.solr_field` is stable per attribute by construction — and
`attributes_projected_by` already records which path ran. That halved the work and
is stated in the endpoint's own `scope` field, so a clean report cannot be misread
as "no conflicts anywhere".

### Design

| Piece | Where | Why there |
|---|---|---|
| `resolve_attribute_types()` + `TypeConflict` | `index/mapping.py` | PURE: no I/O, no database. `index/` is forbidden from sqlalchemy, and a mapper that read a table could not be reasoned about per document |
| `AttributeTypeLedger` | `registry/type_store.py` | It is attribute GOVERNANCE, beside the policy registry. One of the two files in `registry/` allowed to speak SQL |
| `known_types` parameter | mapper → adapter → feed | Passed IN, exactly as `policy` is |
| `GET /schema/discovered` | `api/app.py`, admin-only | A tenant's attribute vocabulary is commercially sensitive on its own |

**FIRST-SEEN WINS**, enforced by `ON CONFLICT DO NOTHING`: two concurrent workers
must not each decide the type, or the catalogue splits anyway. Conflicts are
recorded **once per key** — a 400k push with one bad attribute would otherwise
produce 400k rows, which is a second outage rather than a report. A conflicting
document is still ACCEPTED and projected to the first-seen field: losing a product
because one attribute disagreed would be worse than the disagreement.

### Two defects found by running it

| | |
|---|---|
| **`test_every_table_is_classified`** fired on `attribute_type_ledger`. Classified OPTIONAL — the feed reads it, no query stage does — but with the honest warning that its fallback is SILENT and restores the pre-fix split-field behaviour. An ingest keeps working and quietly stops protecting the schema |
| 🔴 **Trap #12, for the second time this week.** `AttributeTypeLedger` was imported LAZILY inside `FeedService.__init__`, so the table registered only once a FeedService happened to be constructed. The full suite passed by ordering; `test_health_covers_schema.py` run ALONE failed. Hoisted to module level, with the reason in a comment |

### What is not covered

`GET /schema/discovered` reports attributes that reached the ledger. It does not yet
list model fields that never reach the index at all — `docs/CAPABILITIES.md` already
tracks those, and merging the two reports is a follow-up, not a gap in R33.
