# Attribute registry, facet recommendation, and business types

**Decided 2026-08-15 (Ajay):** facets are **recommended by a model, overridden by
the merchandiser in the workbench**, and everything is classified by
**e-commerce business type**.

---

## What is wrong today

Two specific things, both verified in the source rather than assumed.

**1. Attribute policy is authored and then thrown away.** `Attribute` carries
`facetable`, `searchable` and `is_variant_axis` (`model/document.py:45-47`).
**None of the three is emitted by `cpd_to_solr_doc`.** A merchandiser can mark an
attribute non-facetable and nothing anywhere honours it.

**2. The "standard navigation set" is a hardcoded list of three.**

```python
# model/context.py:48
default_factory=lambda: ["brand_exact", "primary_category", "attr_s_color"]
```

Every tenant, every category, every product type gets brand, category and
**colour**. A furniture category gets colour and not material or dimensions; an
electronics category gets no screen size. A merchandiser cannot change it,
because it is a Python default.

The escape hatch — a client passing `facet_fields` — is worse than the problem:
it moves the whole attribute policy into the storefront, so every storefront
reimplements it and the workbench has no say at all.

**The gap is not "more fields".** The Solr schema is already dynamic
(`attr_s_*`, `attr_i_*`, `attr_f_*`, `attr_b_*`, `attr_t_*`), so attributes are
effectively unlimited. What is missing is a **registry**: attribute definitions,
governed, separate from the documents that carry values.

---

## The registry

Tenant-scoped, in Postgres, editable in the workbench, projected to Solr like
everything else. One row per attribute definition.

| Group | Fields |
|---|---|
| **Identity** | `key`, display name per locale, data type, unit |
| **Applicability** | business type, product types, category paths it applies to |
| **Behaviour** | searchable (+ field weight), filterable, facetable, sortable, displayable |
| **Facet presentation** | `terms` / `range` / `hierarchical` / `swatch`, ordering (count / alpha / manual), limit, show-more threshold, collapsed by default |
| **Normalisation** | unit canonicalisation — `16GB` = `16 GB` = `16384MB`; inches vs cm. **An indexing concern, not a display one** |
| **Value governance** | allowed values, per-value synonyms (`navy` = `dark blue`), display order, swatch image |
| **Ranking role** | is it a variant axis; does it contribute to relevance |

Two things already in the codebase land here rather than being separate
features: `Image.variant_axis_value` (the swatch, currently unindexed) is
**value governance**, and multi-tier pricing is **attribute policy over
`price_grp_f_*`**, not a bespoke subsystem.

---

## The recommender

> **"ML or some tool"** — and today the honest answer is the tool, because we
> have no click data to train on. Behavioural capture is off by default and
> needs a DPIA (Phase 4). A model trained on synthetic refinements would be a
> model of nothing, which is the same reason learning-to-rank is deferred.

So: a **statistical scorer first**, an ML model when events exist. The scorer is
computed over the actual result set for a category and scores each candidate
attribute on four terms, every one of which is explainable in a sentence:

| Term | What it measures | Why it matters |
|---|---|---|
| **Coverage** | share of products carrying the attribute | a facet that applies to 4% of the set is noise |
| **Cardinality** | distinct values | 1 value discriminates nothing; 500 is unusable |
| **Balance** | normalised entropy across values | one value holding 95% of products is nearly useless |
| **Selectivity** | how much the median value reduces the set | the point of a refinement |

Later, when events exist, a fifth term: **engagement** — do shoppers actually
use it. That is the term that turns the scorer into a model, and it is the only
one that needs data we do not have.

### The part that is the differentiator

**The recommendation must explain itself.** Not "here are your facets" but:

> *Material — recommended. Present on 87% of the 1,240 products in this category,
> 6 distinct values, splits the set 31/24/18/12/9/6. Clicking the median value
> removes 76% of results.*
>
> *Warranty Length — not recommended. Present on 91%, but 94% of those hold the
> same value, so it separates almost nothing.*

Auto-faceting exists elsewhere — Constructor and Bloomreach both do it — as a
**black box**. A merchandiser asking "why is Material showing and Finish not?"
gets no answer. This is exactly the ground the resolution inspector already
took, applied to facets: the same product, the same philosophy, a second surface
where nobody else will answer the question.

---

## Business types

The classification the merchandiser starts from. Each carries a baseline
profile: which attribute archetypes matter, default facet types, whether exact
match or semantic dominates, whether variants matter, whether pricing is tiered.

| Business type | Attribute character | What it forces |
|---|---|---|
| **Apparel & footwear** | size, colour, fit, material | variant rollup and **swatches** are mandatory, not optional |
| **Consumer electronics** | dense numeric specs | range facets, unit normalisation, comparison |
| **Home & furniture** | dimensions, material, room, style | ranges with units; bundles ("room sets") are real |
| **Grocery & FMCG** | pack size, dietary, brand | unit pricing (per litre), very high update velocity |
| **Health & beauty** | ingredients, skin type, concern | regulatory text, ingredient search |
| **Industrial / MRO (B2B)** | part numbers, technical specs | **exact match dominates**, contract pricing, entitlements |
| **Auto parts** | fitment: year / make / model | fitment is its own hard problem, not an ordinary facet |
| **Media & books** | author, format, series | hierarchical series, many near-duplicates |
| **Marketplace** | seller, condition | multi-vendor dedupe, per-seller price and stock |

Two payoffs beyond the facet defaults:

1. **Onboarding.** A new deployment picks its business type and starts with a
   sensible registry instead of a blank page.
2. **The Endeca importer gets better.** Business type predicts what a given
   dimension probably means, which raises the share of a customer's
   configuration we can map automatically — and that share is the number the
   importer's coverage report exists to print.

---

## The workbench surface

A ninth screen. It shows, per category: the recommendation, **its reasoning**,
what the merchandiser has overridden, and the resulting live facet set. Pin,
hide, reorder, change facet type, set limits.

Consistent with the existing rule: the recommendation is a **default**, the
override is **data**, and both are visible in one place — the same shape as page
resolution, where a page is chosen by rule and a merchandiser can see exactly
why.

---

## Open questions

- Which business types to build first. Apparel exercises variants and swatches;
  industrial B2B exercises contract pricing and entitlements. They are the two
  ends of the product and pull the design in different directions.
- Whether `product_type` is a flat list or a taxonomy with inheritance. Nothing
  in the model carries it today — `RecordType` describes structure
  (simple / variant / bundle), not category character.
- Where recommendation runs: online per request, or precomputed per category and
  refreshed on reindex. Precomputed is almost certainly right — the scorer needs
  the whole category, not one page of it.
