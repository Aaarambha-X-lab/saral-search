# Indexing Truth and Write-Path Safety Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the capability manifest report what Solr actually does, correct every document and consult brief that repeated its errors, make the fast-lane write path incapable of silent data loss, and produce the field audit that Lane B is blocked on.

**Architecture:** Four phases, strictly ordered by dependency. Phase 0 fixes the measuring instrument — two verified defects in `tools/gen_capability_manifest.py`, plus a new shared module so the adapter and the tool resolve Solr field flags the same way. Phase 1 propagates the corrected numbers into the specs and the consult brief. Phase 2 makes `SolrAdapter.patch()` incapable of silently destroying fields, while it still has zero callers. Phase 3 is the field audit, which every later phase depends on, plus one cheap relevance experiment that may reorder the roadmap. Phases 4+ are separate plans; their entry criteria are stated at the end.

**Tech Stack:** Python 3.13 / uv · pydantic v2 · Solr 10 (local `~/opt/solr-10.0.0`, SolrCloud with embedded ZK, no Docker) · Postgres 17 (brew) · pytest against live services, no mocks.

---

## Why this plan exists — the verified findings

Every number below was produced by running code against the live index, not by reading prose. An implementer should not have to re-derive them, but should not trust them blindly either: each row names how to reproduce it.

| Finding | Evidence |
|---|---|
| `gen_capability_manifest.py:195` reads `spec.get("docValues")` from `/schema/fields`, which returns **only what was set on the field**. Every `string`/`pint`/`pfloat`/`plong`/`pdate` field inherits `docValues="true"` from its **fieldType**, so the column reads `no` for fields Solr reports as `D`. | `curl .../schema/fieldtypes` shows `string docValues=True`; Luke reports `tenant_id flags=I-SDU-----OF-----l` — `D` present |
| Affected fields include `tenant_id`, `availability_s`, `brand_exact`, `category_paths` | same |
| That wrong column was copied into `attribute-schema.md:62` (`tenant_id … y·y·n`) and `:164` (`availability_s … y·y·n`), then into the consult brief, where DeepSeek called `tenant_id` a "memory bomb" and made fixing it priority #1. It was never broken. | `docs/CONSULTS/2026-08-15_indexing-deepseek.md:13-16` |
| The survival test matches by **value**, and the fixture reuses values, so five dropped fields were reported as surviving | verified by re-running with unique sentinels: `MISSING: 30 → 33` |
| Newly detected as dropped: `availability.inventory_by_location`, `eligibility.channel_visibility`, `eligibility.country_of_origin`, `signals.rating_count`, `images[].variant_axis_value` | `"US"` collided with `site_id`; `["web"]` with `scope.channel`; `5` with `inventory_total`; `10` with `attr_i_size`; `"Red"` with `attr_s_colour` |
| Two were false alarms — they survive encoded in the **field name**, not as a value | `attributes[].key` → `attr_s_colour`; `prices[].price_group` → `price_grp_f_default` |
| `SolrAdapter.patch()` promises "docValues-only fields" in its docstring and enforces nothing. Four field groups are `indexed=true` with neither `stored` nor `docValues`, so a non-in-place atomic update **silently deletes** them | `title_es`, `brand_text`, `attr_t_*`, `exclude_from_search_b`; Luke: `title_es flags=IT--U...`, `exclude_from_search_b flags=I---U...` |
| `patch()` has **zero callers** today | `grep -rn "\.patch(" src/ tests/ tools/` |

**The counts this plan must end with:** 37 Solr fields emitted, 8 of them not indexed, **33** model fields never reaching the index, 14 request knobs.

---

## File Structure

**Created**

| File | Responsibility |
|---|---|
| `src/csearch/index/schema_flags.py` | Resolve a Solr field's *effective* `indexed`/`stored`/`docValues` by merging the field entry over its fieldType. The single place that knows flags are inherited. Imported by both the manifest tool and `SolrAdapter`. |
| `tests/index/test_schema_flags.py` | Unit tests for the merge rule. No network. |
| `tests/index/test_schema_flags_live.py` | Asserts `schema_flags` agrees with Solr's own Luke handler. `live`-marked. |
| `tests/index/test_patch_guard.py` | Asserts `patch()` refuses fields that cannot be updated in place. |
| `docs/superpowers/specs/2026-08-15-field-audit.md` | Phase 3 deliverable: per-field I/S/D decision. |

**Modified**

| File | Change |
|---|---|
| `tools/gen_capability_manifest.py` | Use `schema_flags`; unique sentinels in the fixture; name-aware survival; export a shared `dropped_paths()` so the test stops duplicating it. |
| `tests/test_capability_manifest.py` | Import `dropped_paths`; update `KNOWN_UNINDEXED` (−2, +5). |
| `docs/CAPABILITIES.md` | Regenerated. |
| `src/csearch/index/solr.py` | `patch()` gains an in-place eligibility guard. |
| `ops/solr/configsets/catalog/conf/managed-schema.xml` | `exclude_from_search_b` gains `docValues="true"`. |
| `docs/superpowers/specs/2026-08-15-attribute-schema.md` | Corrected `I·S·D` column. |
| `docs/superpowers/specs/2026-08-15-indexing-steps.md` | Corrected counts, unsupported citation removed, three open questions added. |
| `tools/consult_indexing.py` | Corrected brief, so a re-take is not briefed on fiction. |

**Note on `tests/index/`:** the directory does not exist yet. `tests` is not a package (see the comment in `tests/conftest.py`), so no `__init__.py` is needed — pytest's rootdir config handles collection. Follow the existing `tests/api/`, `tests/query/`, `tests/audit/` pattern.

---

# PHASE 0 — Fix the measuring instrument

Nothing downstream is trustworthy until this lands.

### Task 1: A single place that knows Solr flags are inherited

**Files:**
- Create: `src/csearch/index/schema_flags.py`
- Test: `tests/index/test_schema_flags.py`

- [ ] **Step 1: Write the failing test**

Create `tests/index/test_schema_flags.py`:

```python
"""Solr field flags are INHERITED from the fieldType, and every tool that
forgets it produces a plausible, wrong answer.

`/schema/fields` returns only the attributes set on the FIELD. This schema sets
`docValues="true"` on <fieldType name="string"> and on every point type, so a
reader that looks at the field entry alone reports docValues=no for tenant_id,
availability_s, brand_exact and category_paths -- all of which Solr's own Luke
handler reports as `D`.

That single wrong column reached the attribute-schema spec and then a consult,
which called the partition key a memory bomb and made "fixing" it priority one.
It was never broken.
"""

from csearch.index.schema_flags import FieldFlags, effective, resolve_flags

TYPES = {
    "string": {"name": "string", "class": "solr.StrField", "docValues": True},
    "boolean": {"name": "boolean", "class": "solr.BoolField"},
    "text_en": {"name": "text_en", "class": "solr.TextField"},
}


def test_a_flag_set_on_the_field_wins():
    spec = {"name": "display_min_s", "type": "string", "indexed": False,
            "stored": True}
    assert effective(spec, TYPES, "indexed") is False


def test_a_flag_absent_from_the_field_falls_back_to_the_fieldtype():
    """The whole point. tenant_id never says docValues; its type does."""
    spec = {"name": "tenant_id", "type": "string", "indexed": True,
            "stored": True}
    assert effective(spec, TYPES, "docValues") is True


def test_a_flag_absent_from_both_is_false():
    spec = {"name": "exclude_from_search_b", "type": "boolean",
            "indexed": True, "stored": False}
    assert effective(spec, TYPES, "docValues") is False


def test_a_field_explicitly_disabling_an_inherited_flag_wins():
    """Inheritance must not be a one-way ratchet, or a field can never opt out."""
    spec = {"name": "odd_one", "type": "string", "indexed": True,
            "stored": True, "docValues": False}
    assert effective(spec, TYPES, "docValues") is False


def test_an_unknown_fieldtype_does_not_explode():
    spec = {"name": "mystery", "type": "not_declared", "indexed": True}
    assert effective(spec, TYPES, "docValues") is False


def test_resolve_flags_returns_the_three_that_matter():
    spec = {"name": "tenant_id", "type": "string", "indexed": True,
            "stored": True}
    assert resolve_flags(spec, TYPES) == FieldFlags(
        indexed=True, stored=True, doc_values=True
    )


def test_in_place_updatable_requires_docvalues_only():
    """Solr's rule: a field can be updated in place only when it is NOT indexed,
    NOT stored, and HAS docValues. Anything else forces a full document
    reconstruction, which is where silent field loss comes from."""
    inv_total = FieldFlags(indexed=False, stored=False, doc_values=True)
    availability = FieldFlags(indexed=True, stored=True, doc_values=True)
    title_es = FieldFlags(indexed=True, stored=False, doc_values=False)

    assert inv_total.in_place_updatable is True
    assert availability.in_place_updatable is False
    assert title_es.in_place_updatable is False


def test_survives_reconstruction_needs_stored_or_docvalues():
    """An atomic update rebuilds the document from the index. A field Solr
    cannot read back is dropped, and nothing reports it."""
    title_es = FieldFlags(indexed=True, stored=False, doc_values=False)
    title_en = FieldFlags(indexed=True, stored=True, doc_values=False)
    inv_total = FieldFlags(indexed=False, stored=False, doc_values=True)

    assert title_es.survives_reconstruction is False
    assert title_en.survives_reconstruction is True
    assert inv_total.survives_reconstruction is True
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/index/test_schema_flags.py -v`

Expected: collection error — `ModuleNotFoundError: No module named 'csearch.index.schema_flags'`

- [ ] **Step 3: Write the implementation**

Create `src/csearch/index/schema_flags.py`:

```python
"""What Solr will ACTUALLY do with a field, as opposed to what the field entry
says.

Solr field properties are inherited from the fieldType, and `/schema/fields`
returns only the properties set on the field itself. Reading that endpoint
alone is how `tools/gen_capability_manifest.py` came to report docValues=no for
tenant_id, availability_s, brand_exact and category_paths -- every one of which
Solr's Luke handler reports as `D`, because <fieldType name="string"> sets
docValues="true" for all of them.

That wrong column was copied into the attribute-schema spec and then into a
consult brief, which called the partition key a memory bomb. The claim survived
because nothing ever asked Solr.

This module is the ONE place that knows about inheritance. The manifest tool and
SolrAdapter both import it, so they cannot disagree about whether a field is
updatable in place.
"""

from __future__ import annotations

from dataclasses import dataclass

_FLAGS = ("indexed", "stored", "docValues")


def effective(spec: dict, types: dict[str, dict], prop: str) -> bool:
    """The value Solr uses: the field's own setting if it has one, else the
    fieldType's, else False.

    `prop in spec` rather than `spec.get(prop)`, because a field that
    explicitly sets docValues=false must be able to override a fieldType that
    sets it true. Inheritance is not a ratchet.
    """
    if prop in spec:
        return bool(spec[prop])
    return bool(types.get(spec.get("type", ""), {}).get(prop, False))


@dataclass(frozen=True)
class FieldFlags:
    indexed: bool
    stored: bool
    doc_values: bool

    @property
    def in_place_updatable(self) -> bool:
        """Solr performs an in-place update only when the target field is
        docValues-only. Any other shape is a full atomic update, which
        reconstructs the whole document."""
        return self.doc_values and not self.indexed and not self.stored

    @property
    def survives_reconstruction(self) -> bool:
        """Whether an atomic update on some OTHER field can preserve this one.
        Solr rebuilds the document from the index; a field it cannot read back
        is silently dropped."""
        return self.stored or self.doc_values


def resolve_flags(spec: dict, types: dict[str, dict]) -> FieldFlags:
    indexed, stored, doc_values = (effective(spec, types, p) for p in _FLAGS)
    return FieldFlags(indexed=indexed, stored=stored, doc_values=doc_values)
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `uv run pytest tests/index/test_schema_flags.py -v`

Expected: 8 passed

- [ ] **Step 5: Lint**

Run: `uv run ruff check src/csearch/index/schema_flags.py tests/index/test_schema_flags.py`

Expected: `All checks passed!`

- [ ] **Step 6: Commit**

```bash
git add src/csearch/index/schema_flags.py tests/index/test_schema_flags.py
git commit -m "feat(index): resolve effective Solr field flags, inheritance included

Field properties are inherited from the fieldType, and /schema/fields returns
only what the field itself sets. Reading it alone reported docValues=no for
tenant_id, availability_s, brand_exact and category_paths -- all of which Luke
reports as D, because <fieldType name=string> sets docValues=true.

One module so the manifest tool and SolrAdapter cannot disagree about whether a
field can be updated in place."
```

---

### Task 2: Prove the flags match what Solr reports

A unit test on a hand-written dict proves the merge rule, not that the rule
matches Solr. This asks Solr.

**Files:**
- Test: `tests/index/test_schema_flags_live.py`

- [ ] **Step 1: Write the failing test**

Create `tests/index/test_schema_flags_live.py`:

```python
"""The merge rule must agree with Solr, not just with itself.

Luke is the arbiter because it reports the flags Lucene actually ended up with.
Its `flags` string is positional -- one letter per property, `-` when absent --
so `"D" in flags` is a safe test: each letter appears only in its own slot.

    I indexed · T tokenized · S stored · D docValues · M multiValued
"""

import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from gen_capability_manifest import SOLR, solr_fields, solr_fieldtypes  # noqa: E402

from csearch.index.schema_flags import effective  # noqa: E402

pytestmark = pytest.mark.live

_LETTER = {"indexed": "I", "stored": "S", "docValues": "D"}


def _luke_flags() -> dict[str, str]:
    r = httpx.get(
        f"{SOLR}/admin/luke",
        params={"show": "schema", "numTerms": 0},
        timeout=30.0,
    )
    r.raise_for_status()
    return {
        name: spec.get("flags", "")
        for name, spec in r.json()["schema"]["fields"].items()
    }


def test_effective_flags_agree_with_luke(solr_url):
    """solr_url is taken only as an availability gate -- it skips the test when
    Solr is down. The collection under test is the tool's own SOLR constant, so
    the manifest and this check can never diverge."""
    schema, types = solr_fields(), solr_fieldtypes()
    mismatches = []

    for name, flags in _luke_flags().items():
        spec = schema.get(name)
        if spec is None:
            continue  # Luke also lists internal fields the schema API omits
        for prop, letter in _LETTER.items():
            ours, solrs = effective(spec, types, prop), letter in flags
            if ours != solrs:
                mismatches.append(f"{name}.{prop}: ours={ours} solr={solrs}")

    assert not mismatches, (
        "the manifest would report flags Solr disagrees with: "
        f"{sorted(mismatches)}"
    )


def test_the_check_can_actually_fail(solr_url):
    """A guard on the guard. If Luke returned nothing, or every field were
    absent from the schema API, the test above would pass vacuously."""
    schema = solr_fields()
    checked = [n for n in _luke_flags() if n in schema]
    assert len(checked) >= 20, (
        f"only {len(checked)} fields were compared; the assertion above proves "
        "nothing at this size"
    )


def test_string_fields_inherit_docvalues(solr_url):
    """The specific case that was wrong. Named explicitly so a regression says
    what broke rather than dumping a diff of forty fields."""
    schema, types = solr_fields(), solr_fieldtypes()
    for name in ("tenant_id", "availability_s", "brand_exact", "category_paths"):
        assert effective(schema[name], types, "docValues") is True, (
            f"{name} must report docValues=True -- it is a string field and "
            "<fieldType name='string'> sets docValues='true'"
        )
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/index/test_schema_flags_live.py -v`

Expected: FAIL — `ImportError: cannot import name 'solr_fieldtypes' from 'gen_capability_manifest'`

If Solr is not running, all three tests **skip** instead. Start it first: `./ops/bin/start-dev.sh`. A skipped test proves nothing here.

- [ ] **Step 3: Add `solr_fieldtypes()` to the tool**

In `tools/gen_capability_manifest.py`, immediately after `solr_fields()` (which ends at line 125), add:

```python
def solr_fieldtypes() -> dict[str, dict]:
    """The other half of the schema. Field flags are inherited from the
    fieldType, and `/schema/fields` does not tell you so."""
    with urllib.request.urlopen(f"{SOLR}/schema/fieldtypes?wt=json", timeout=60) as r:
        return {ft["name"]: ft for ft in json.load(r)["fieldTypes"]}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `uv run pytest tests/index/test_schema_flags_live.py -v`

Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add tools/gen_capability_manifest.py tests/index/test_schema_flags_live.py
git commit -m "test(index): pin effective field flags against Solr's Luke handler

The unit test proves the merge rule is self-consistent. This proves it matches
Solr, which is the claim that actually failed."
```

---

### Task 3: Make the manifest use the shared flag resolution

**Files:**
- Modify: `tools/gen_capability_manifest.py:179-196`

- [ ] **Step 1: Import the shared module**

In `tools/gen_capability_manifest.py`, add to the import block after line 42
(`from csearch.index.mapping import cpd_to_solr_doc`):

```python
from csearch.index.schema_flags import effective  # noqa: E402
```

- [ ] **Step 2: Use it in `main()`**

Replace lines 182 and 190-196. The current code reads:

```python
    schema = solr_fields()

    rows, missing = [], []
    for name in sorted(emitted):
        spec = resolve(name, schema)
        if spec is None:
            rows.append((name, "🔴 NO SCHEMA FIELD", "-", "-", "-"))
            continue
        rows.append((
            name,
            spec.get("type", "?"),
            "yes" if spec.get("indexed") else "**no**",
            "yes" if spec.get("stored") else "no",
            "yes" if spec.get("docValues") else "no",
        ))
```

Replace with:

```python
    schema = solr_fields()
    types = solr_fieldtypes()

    rows, missing = [], []
    for name in sorted(emitted):
        spec = resolve(name, schema)
        if spec is None:
            rows.append((name, "🔴 NO SCHEMA FIELD", "-", "-", "-"))
            continue
        rows.append((
            name,
            spec.get("type", "?"),
            "yes" if effective(spec, types, "indexed") else "**no**",
            "yes" if effective(spec, types, "stored") else "no",
            "yes" if effective(spec, types, "docValues") else "no",
        ))
```

- [ ] **Step 3: Run the generator and read the docValues column**

Run: `uv run python tools/gen_capability_manifest.py && git diff --stat docs/CAPABILITIES.md`

Expected: the summary counts are unchanged for now —

```
  solr fields emitted        : 37
  of which NOT indexed       : 8
  model fields never indexed : 30
```

`indexed` and `stored` are set explicitly on every field in `managed-schema.xml`,
so only the docValues column moves. Confirm with:

Run: `git diff docs/CAPABILITIES.md | grep -c '^+.*| yes |$'`

Expected: a non-zero count — roughly 25 rows flip their last column from `no` to `yes`.

- [ ] **Step 4: Commit**

```bash
git add tools/gen_capability_manifest.py docs/CAPABILITIES.md
git commit -m "fix(tools): manifest reported docValues=no for 25 fields that have it

It read the field entry from /schema/fields, which returns only what the field
itself sets. Every string and point field in this schema inherits docValues from
its fieldType.

This is the origin of 'tenant_id is y.y.n' in the attribute schema spec, and of
the consult finding that called the partition key a memory bomb."
```

---

### Task 4: Unique sentinels, and survival by name as well as value

The generator matches a model field's *value* against the emitted document to
decide whether it survived. The comment at lines 198-207 explains why: an
earlier name-based version produced false positives. But the fixture reuses
values across fields, so collisions hide real drops — and two fields survive
encoded in a field *name*, which value-matching can never see.

**Files:**
- Modify: `tools/gen_capability_manifest.py:67-115` (fixture), `:170-176` (`_survives`), `:198-229` (extract `dropped_paths`)
- Modify: `tests/test_capability_manifest.py`

- [ ] **Step 1: Write the failing test**

Add to the end of `tests/test_capability_manifest.py`:

```python
def test_the_fixture_gives_every_field_a_distinct_value():
    """Survival is decided by matching values, so two fields sharing a value
    make one of them undetectable.

    Five real drops hid this way. `eligibility.country_of_origin` was "US" and
    so was `scope.site_id`; `signals.rating_count` was 10 and so was the size
    attribute; `images[].variant_axis_value` was "Red" and so was the colour
    attribute. Each looked like it reached the index. None of them did.
    """
    doc = fully_populated_cpd()
    seen: dict[str, str] = {}
    clashes = []
    for path in leaf_paths(doc):
        value = value_at(doc, path)
        if value in (None, [], {}, ""):
            continue
        if path.split(".")[-1].replace("[]", "") in ("text_vector", "image_vector"):
            continue
        for item in (value.values() if isinstance(value, dict)
                     else value if isinstance(value, list) else [value]):
            key = str(item)
            if key in seen and seen[key] != path:
                clashes.append(f"{seen[key]} and {path} both carry {key!r}")
            seen.setdefault(key, path)
    assert not clashes, (
        f"the fixture cannot discriminate between these fields: {sorted(clashes)}"
    )


def test_a_field_encoded_in_a_field_NAME_counts_as_surviving():
    """`attributes[].key` becomes part of `attr_s_colour` and
    `prices[].price_group` becomes part of `price_grp_f_default`. Both reach the
    index; neither can ever appear as a value. Reporting them as dropped is the
    same class of false claim this tool exists to prevent."""
    doc = fully_populated_cpd()
    dropped = dropped_paths(doc, cpd_to_solr_doc(doc))
    assert "attributes[].key" not in dropped
    assert "prices[].price_group" not in dropped
```

Update the import block at the top of the same file — replace:

```python
from gen_capability_manifest import (  # noqa: E402
    _survives,
    fully_populated_cpd,
    leaf_paths,
    value_at,
)
```

with:

```python
from gen_capability_manifest import (  # noqa: E402
    dropped_paths,
    fully_populated_cpd,
    leaf_paths,
    value_at,
)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_capability_manifest.py -v`

Expected: collection error — `ImportError: cannot import name 'dropped_paths'`

- [ ] **Step 3: Give the fixture unique values**

In `tools/gen_capability_manifest.py`, replace the whole body of
`fully_populated_cpd()` (lines 70-115) with:

```python
    return CPD(
        identity=Identity(
            record_type=RecordType.VARIANT, product_id="idprod",
            variant_id="idvar", sku="idsku", rollup_key="idroll",
            gtin="idgtin", upc="idupc", mpn="idmpn", legacy_id="idlegacy",
        ),
        scope=Scope(
            tenant_id="scptenant", site_id="scpsite", catalog_id="scpcat",
            locale="en-US", channel="scpchan", market="scpmkt",
        ),
        content=Content(
            title={"en-US": "cntitle"}, short_desc={"en-US": "cnshort"},
            long_desc={"en-US": "cnlong"}, brand="cnbrand",
            manufacturer="cnmaker", features=["cnfeat"],
        ),
        attributes=[
            Attribute(key="colour", value="atcolour", is_variant_axis=True),
            Attribute(key="size", value=4242, is_variant_axis=True),
            Attribute(key="weight", value=42.42),
            Attribute(key="boxed", value=True),
        ],
        taxonomy=Taxonomy(primary_category="txprim", category_paths=["txpath"],
                          position_in_category={"txcat": 3737}),
        prices=[Price(price_group="default", currency="prcurr",
                      list_price=11.11, sale_price=22.22),
                Price(price_group="trade", currency="prcurr2",
                      list_price=33.33)],
        availability=AvailabilityBlock(status=Availability.IN_STOCK,
                                       inventory_total=4444,
                                       inventory_by_location={"avloc": 5555},
                                       lead_time_days=6666),
        eligibility=Eligibility(entitlement_tokens=["eltok"],
                                channel_visibility=["elchan"],
                                state_restrictions=["elstate"],
                                country_of_origin="elcountry"),
        images=[Image(url="imurl", role="hero", variant_axis_value="imaxis",
                      alt_text="imalt")],
        merchandising=Merchandising(badges=["mdbadge"], manual_boost=1.23,
                                    pinned_for_queries=["mdpin"],
                                    buried_for_queries=["mdbury"]),
        signals=Signals(views_30d=7777, purchases_30d=8888, rating_avg=4.51,
                        rating_bayesian=4.42, rating_count=9999),
        relationships=Relationships(parent_id="rlparent", children=["rlchild"],
                                    bundle_components=["rlbundle"],
                                    accessories=["rlacc"],
                                    substitutes=["rlsub"], replaced_by="rlrepl"),
        derived=Derived(text_vector=[0.1] * 384, image_vector=[0.1] * 384,
                        auto_tags=["dvtag"], completeness_score=0.91),
        meta=Meta(content_hash="mtchash", media_hash="mtmhash"),
    )
```

Three deliberate changes beyond uniqueness:

- `role="hero"` is **kept** — `cpd_to_solr_doc` looks for exactly that string when
  building `display_min_s`. A sentinel there would change what the mapper does.
- `locale="en-US"` is **kept** — it must parse as a locale, and it already
  collides with nothing emitted.
- `image_vector` becomes **384** dimensions, not 512. The schema declares
  `knn_384`; a 512-element vector would be rejected by a real index. The
  manifest never indexes the fixture, so this was invisible.

Also update the docstring above it (line 68-69) to:

```python
    """Every optional field set to a value unique across the whole document, so
    anything the mapping drops is dropped on purpose or by mistake -- never
    because the input was empty, and never because some other field happened to
    carry the same value."""
```

- [ ] **Step 4: Make survival name-aware, and extract it for the test to share**

Replace `_survives` (lines 170-176) with:

```python
def _survives(value, emitted_values: set[str], emitted_keys: set[str]) -> bool:
    """Did this value reach the emitted document, as a value OR inside a field
    name?

    Both halves are needed. `availability.status` survives as the VALUE of
    `availability_s`; `attributes[].key` survives as part of the NAME
    `attr_s_colour` and can never appear as a value. An earlier version checked
    names only and reported three surviving fields as dropped; checking values
    only reported two dropped fields as surviving.
    """
    items = (list(value.values()) if isinstance(value, dict)
             else value if isinstance(value, list) else [value])
    for item in items:
        text = str(item)
        if text in emitted_values or any(text in k for k in emitted_keys):
            return True
    # A dict's KEYS can be encoded in field names too: position_in_category
    # becomes pos_i_<category>, and a price group becomes price_grp_f_<group>.
    if isinstance(value, dict):
        return any(str(k) in name for k in value for name in emitted_keys)
    return False
```

Then replace the loop at lines 208-229 with a reusable function. Delete the
inline `emitted_values` / `collect` / `for path in leaf_paths(doc)` block from
`main()` and add this above `main()`:

```python
def dropped_paths(doc: CPD, emitted: dict) -> set[str]:
    """Every model field that does not reach the index, by any route.

    Extracted so `tests/test_capability_manifest.py` asserts on the SAME logic
    the document is generated from. It previously kept its own copy, which is a
    guard that can drift away from the thing it guards.
    """
    values: set[str] = set()

    def collect(v):
        if isinstance(v, dict):
            for x in v.values():
                collect(x)
        elif isinstance(v, list):
            for x in v:
                collect(x)
        else:
            values.add(str(v))

    collect(emitted)
    keys = set(emitted)

    out = set()
    for path in leaf_paths(doc):
        if path.split(".")[-1].replace("[]", "") in ("text_vector", "image_vector"):
            continue  # vectors are checked by key; far too large to scan
        value = value_at(doc, path)
        if value in (None, [], {}, ""):
            continue  # nothing was supplied, so nothing can be said
        if not _survives(value, values, keys):
            out.add(path)
    return out
```

And in `main()`, replace the deleted block with:

```python
    missing = sorted(dropped_paths(doc, emitted))
```

Remove the now-unused `missing = []` initialisation from the `rows, missing = [], []`
line, leaving `rows = []`.

- [ ] **Step 5: Point the test's `_dropped()` at the shared function**

In `tests/test_capability_manifest.py`, replace the whole `_dropped()` function
(lines 56-78) with:

```python
def _dropped() -> set[str]:
    doc = fully_populated_cpd()
    return dropped_paths(doc, cpd_to_solr_doc(doc))
```

- [ ] **Step 6: Update `KNOWN_UNINDEXED`**

Two entries come out — they survive inside a field name:

```python
    # -- an artefact of value-matching: the attribute KEY becomes part of the
    #    field NAME (attr_s_colour), so it can never appear as a value.
    "attributes[].key",
```

Delete that comment and entry, and delete `"prices[].price_group",` from the
"REAL capability gap" group.

Five entries go in. Add this group before the closing brace:

```python
    # -- found 2026-08-15, when the fixture stopped reusing values. Every one
    #    of these was reported as reaching the index because some OTHER field
    #    carried the same value: "US" for country_of_origin (site_id), ["web"]
    #    for channel_visibility (scope.channel), 5 for inventory_by_location
    #    (inventory_total), 10 for rating_count (attr_i_size) and "Red" for the
    #    swatch (attr_s_colour). All five are real gaps.
    "availability.inventory_by_location",
    "eligibility.channel_visibility",
    "eligibility.country_of_origin",
    "signals.rating_count",
    "images[].variant_axis_value",
```

- [ ] **Step 7: Run the tests to verify they pass**

Run: `uv run pytest tests/test_capability_manifest.py -v`

Expected: 5 passed

If `test_the_known_list_does_not_rot` fails, the diff it prints names a path
that is now reaching the index — **investigate which field and why before
editing the list**. A list edited to make a test green is a list that has
stopped protecting anything.

- [ ] **Step 8: Commit**

```bash
git add tools/gen_capability_manifest.py tests/test_capability_manifest.py
git commit -m "fix(tools): five dropped fields were hidden by fixture value collisions

Survival was decided by matching a model field's value against the emitted
document, and the fixture reused values. country_of_origin was 'US' and so was
site_id; rating_count was 10 and so was the size attribute; the image swatch was
'Red' and so was the colour attribute. Each looked indexed. None was.

Two entries come off the list in exchange: attributes[].key and
prices[].price_group survive encoded in a field NAME, which value-matching can
never see.

The test now calls the generator's own dropped_paths() instead of keeping a
second copy of the logic."
```

---

### Task 5: Regenerate the manifest and record the true counts

**Files:**
- Modify: `docs/CAPABILITIES.md`

- [ ] **Step 1: Regenerate**

Run: `uv run python tools/gen_capability_manifest.py`

Expected output:

```
wrote docs/CAPABILITIES.md
  solr fields emitted        : 37
  of which NOT indexed       : 8
  model fields never indexed : 33
  request knobs              : 14
```

**33 is the number this plan is built on.** If it differs, stop and find out
which path moved — do not proceed with a different number, and do not adjust
`KNOWN_UNINDEXED` to match. The five additions and two removals in Task 4 are
each named with the collision that hid them; a different total means one of
those explanations is wrong.

- [ ] **Step 2: Confirm the five newly-visible gaps are in the document**

Run:

```bash
grep -c '^- `' docs/CAPABILITIES.md
grep -E 'inventory_by_location|channel_visibility|country_of_origin|rating_count|variant_axis_value' docs/CAPABILITIES.md
```

Expected: the count is `33`, and all five paths are listed.

- [ ] **Step 3: Run the whole suite**

Run: `uv run pytest 2>&1 | tail -5`

Expected: all pass. The count was 798 before this plan; Tasks 1, 2 and 4 added
8 + 3 + 2, so it is now **811**.

🔴 Then run `./ops/bin/init-db.sh` and `./ops/bin/init-workbench.sh`. The `db`
fixture drops its tables at teardown and pytest-django flushes Wagtail's root
page, so a green suite leaves the dev environment broken. This is not optional.

- [ ] **Step 4: Commit**

```bash
git add docs/CAPABILITIES.md
git commit -m "docs: regenerate capability manifest -- 33 fields never reach the index

Was 30. Five were hidden by fixture value collisions, two were false alarms.
The docValues column is now what Solr reports rather than what the field entry
happened to set."
```

---

# PHASE 1 — Correct every document that repeated the errors

The numbers are now true. These documents are not, and one of them is a brief
that will be sent to a model again.

### Task 6: Correct the attribute schema's I·S·D column

**Files:**
- Modify: `docs/superpowers/specs/2026-08-15-attribute-schema.md`

- [ ] **Step 1: Regenerate the ground truth to work from**

Run:

```bash
uv run python - <<'PY'
import json, sys, urllib.request
sys.path.insert(0, "src"); sys.path.insert(0, "tools")
from gen_capability_manifest import SOLR, resolve, solr_fields, solr_fieldtypes
from csearch.index.schema_flags import resolve_flags
schema, types = solr_fields(), solr_fieldtypes()
for name in sorted(schema):
    f = resolve_flags(schema[name], types)
    isd = f"{'y' if f.indexed else 'n'}·{'y' if f.stored else 'n'}·{'y' if f.doc_values else 'n'}"
    flag = "  <-- IN-PLACE" if f.in_place_updatable else ""
    risk = "  <-- LOST ON ATOMIC UPDATE" if not f.survives_reconstruction else ""
    print(f"{name:28} {isd}{flag}{risk}")
PY
```

Keep this output open; it is the source for the edits below.

- [ ] **Step 2: Fix the two rows the consults were briefed on**

Line 62 currently reads:

```
| tenant_id | 🔴 Isolation boundary | string | `tenant_id` | y·y·n | A | **HARD** |
```

Replace with:

```
| tenant_id | 🔴 Isolation boundary | string | `tenant_id` | y·y·y | A | **HARD** |
```

Line 164 currently reads:

```
| availability_status | **Derived from quantity in Lane A** | string | `availability_s` | **y·y·n** | **A** | fac flt |
```

Replace with:

```
| availability_status | **Derived from quantity in Lane A** | string | `availability_s` | **y·y·y** | **A** | fac flt |
```

Line 173 currently reads:

```
> touching the index. `availability_s` is `y·y·n` so it is filterable, and it is
```

Replace with:

```
> touching the index. `availability_s` is `y·y·y` so it is filterable, and it is
```

- [ ] **Step 3: Sweep the rest of the column against the Step 1 output**

Every row whose Solr field is typed `string`, `pint`, `pfloat`, `plong` or
`pdate` inherits docValues. Correct each `·n` in the third position to `·y`
where the Step 1 output says so. Leave `boolean` and `text_*` rows alone —
those types do not set docValues, and the Step 1 output confirms it.

- [ ] **Step 4: Add the constraint note that was missing**

Immediately after the "The constraint that shapes everything" paragraph near
the top of the file, add:

```markdown
🔴 **A second constraint, and the one that has already cost us.** A field that
is `indexed=true` with neither `stored` nor `docValues` **cannot survive an
atomic update**. Solr rebuilds the document from the index, cannot read that
field back, and drops it — silently. In the deployed schema that is `title_es`,
`brand_text`, `attr_t_*` and `exclude_from_search_b`.

`I·S·D` values in this table are the **effective** flags — the field's own
setting where it has one, otherwise its fieldType's. Reading `/schema/fields`
alone reports `docValues=no` for every string and point field in this schema,
which is where an earlier version of this table got `tenant_id … y·y·n`.
Regenerate with the snippet in
`docs/superpowers/plans/2026-08-15-indexing-truth-and-write-path-safety.md`
rather than editing by hand.
```

- [ ] **Step 5: Commit**

```bash
git add docs/superpowers/specs/2026-08-15-attribute-schema.md
git commit -m "docs(spec): I.S.D column now records effective flags, not field-entry flags

tenant_id and availability_s were recorded y.y.n. Both are y.y.y -- string
fields inherit docValues from their fieldType. The wrong value went into a
consult brief, which returned 'tenant_id docValues=false is a memory bomb' as
its top critical finding against a field that was never broken."
```

---

### Task 7: Correct the synthesis and the consult brief

**Files:**
- Modify: `docs/superpowers/specs/2026-08-15-indexing-steps.md:15-21`, `:108-109`, `:129-137`
- Modify: `tools/consult_indexing.py:51-52`

- [ ] **Step 1: Fix the measured-facts table**

`indexing-steps.md` lines 15-21 currently read:

```markdown
| Measured | |
|---|---|
| Model attributes vs emitted Solr fields | **154 vs 37** |
| Model fields that never reach the index | **30** |
| Emitted fields that cannot be filtered | **8** — including both price groups |
| `availability_s` | `indexed=true stored=true` → **not in-place updatable** |
| Schema has `_root_` / `_nest_path_` | **No** → block-join impossible today |
```

Replace with:

```markdown
| Measured | |
|---|---|
| Canonical model leaf attributes | **72** |
| Emitted Solr fields | **37** |
| Model fields that never reach the index | **33** |
| Emitted fields that cannot be filtered | **8** — including both price groups |
| `availability_s` | `y·y·y`, but `indexed`+`stored` → **not in-place updatable** |
| Fields lost by an atomic update | **4** — `title_es`, `brand_text`, `attr_t_*`, `exclude_from_search_b` |
| Schema has `_root_` / `_nest_path_` | **No** → block-join impossible today |

> **The 154 was wrong.** An earlier version of this table read "Model attributes
> vs emitted Solr fields — 154 vs 37", and that sentence went verbatim into the
> consult brief. 154 is the **catalogue's** count of what a real commerce SKU
> should carry (`2026-08-15-attribute-catalogue.md`), not what our model holds.
> The row contradicted itself: 154 attributes emitting 37 fields would leave
> ~117 unindexed, not 30. Both models answered against that premise.
```

- [ ] **Step 2: Fix the count in the order-of-work section**

Line 119 currently reads:

```
   mapping. This is what lets 154 attributes reach the index instead of 37.
```

Replace with:

```
   mapping. This is what lets the target schema's ~100 fields reach the index
   instead of 37, and closes 33 model fields that are dropped today.
```

- [ ] **Step 3: Remove the unsupported citation and mark dedup unresolved**

Line 109 currently reads:

```
- **Facet recommendation** — statistics (coverage, cardinality, entropy, selectivity), precomputed per category during Lane A so query time pays nothing. Both consults independently said do **not** use ML here.
```

Replace with:

```
- **Facet recommendation** — statistics (coverage, cardinality, entropy, selectivity), precomputed per category during Lane A so query time pays nothing. The reason is in `2026-08-15-attribute-registry-design.md`: there is no click data, so a model would be trained on nothing. *(An earlier version of this line credited the consults. Facet recommendation was not among the twelve questions asked, and the claim is not in any of the four consult files.)*
```

Line 108 currently reads:

```
- **Dedup** — Solr's signature processor, at index time.
```

Replace with:

```
- **Dedup** — 🔴 **UNRESOLVED.** Gemini says do not use `SignatureUpdateProcessorFactory` and dedupe in Postgres; DeepSeek says use it, and flags its own answer `[UNSURE]`. One vote each, with the uncertainty on the pro side. Decide with a measurement, not a preference.
```

- [ ] **Step 4: Add the three open questions that are missing**

At the end of the "Open, and honest" section, add:

```markdown
- 🔴 **Per-tenant collections.** Both consults independently recommended
  collection- or core-per-tenant at 1M SKUs, and it is the only architectural
  recommendation they agreed on that appears nowhere in our design. Their
  objection is not security — it is noisy-neighbour segment merges, a shared
  `filterCache`/`documentCache`, and rebuild isolation. It interacts with
  `tests/api/test_isolation_boundary.py`, which currently proves isolation by
  route rather than by structure.

- 🔴 **The availability split was kept against a false premise.** DeepSeek
  argued for it on the grounds that `inv_total_i` is `I=n` and "cannot be
  filterable". That is wrong — a docValues-only field can be filtered, sorted
  and faceted, and Gemini said so explicitly. The split may still be right, but
  the trade is **staleness versus scan cost**, not capability. Gemini's
  alternative (`fq={!frange l=1}inv_total_i`, zero staleness) needs measuring
  at 1M docs before this is settled. Note its suggested
  `fq=({!frange l=1}inv_total_i OR backorderable_b:true)` will not parse —
  local params bind only at the start of a query string.

- ⚠️ **What NOT to take from the consults.** DeepSeek's three-core topology
  rests on "merge Core B into Core A every 10 minutes". Solr's `MERGEINDEXES`
  is a Lucene `addIndexes`: it appends documents, it does not merge field values
  into a document with the same `uniqueKey`. The blueprint and its hardware plan
  do not stand up. Both models also gave HNSW tuning under Lucene's internal
  names (`M`, `efConstruction`, `efSearch`); Solr's `DenseVectorField` takes
  `hnswMaxConnections` and `hnswBeamWidth`, and our schema already declares
  `vectorDimension` and `similarityFunction` correctly on the fieldType.
```

- [ ] **Step 5: Fix the consult brief so a re-take is not briefed on fiction**

`tools/consult_indexing.py` lines 51-52 currently read:

```python
- The canonical model has ~154 universal attributes; the mapping emits 37 Solr
  fields. 30 model fields never reach the index at all.
```

Replace with:

```python
- The canonical model has 72 leaf attributes; the mapping emits 37 Solr fields.
  33 model attributes never reach the index at all, and 8 of the 37 emitted
  fields are not indexed. A separate attribute catalogue puts a real commerce
  SKU at ~154 universal attributes plus 13-26 per vertical, which is the target
  the registry has to govern -- it is NOT the size of the model today.
```

- [ ] **Step 6: Verify no stale number survives**

Run: `grep -rn "154 vs 37\|154 universal attributes;\|never reach the index | \*\*30\*\*" docs/ tools/`

Expected: no matches.

- [ ] **Step 7: Commit**

```bash
git add docs/superpowers/specs/2026-08-15-indexing-steps.md tools/consult_indexing.py
git commit -m "docs(spec): correct the counts both consults were briefed on

'154 vs 37' labelled the attribute CATALOGUE's target as the model's size. The
row contradicted itself -- 154 emitting 37 would leave ~117 unindexed, not 30 --
and the sentence went verbatim into the brief sent to both models.

Also: removes a citation crediting the consults with a facet-recommendation
verdict they were never asked for, marks the dedup URP unresolved (1-1, with
[UNSURE] on the pro side), and records the three things the consults settled or
got wrong that had no home in the document."
```

---

# PHASE 2 — Make the write path incapable of silent loss

`SolrAdapter.patch()` has zero callers. Lane B will be built on it. The cost of
the guard is hours now and a data-loss incident later.

### Task 8: `patch()` refuses fields that cannot be updated in place

**Files:**
- Modify: `src/csearch/index/solr.py:60-64`
- Test: `tests/index/test_patch_guard.py`

- [ ] **Step 1: Write the failing test**

Create `tests/index/test_patch_guard.py`:

```python
"""An atomic update that is not in-place silently destroys fields.

Solr performs a true in-place update only when every target field is
docValues-only. Given any other field it reconstructs the whole document from
the index -- and a field it cannot read back is dropped, with no error and no
log line.

Four field groups in this schema are exposed: title_es, brand_text, attr_t_*
and exclude_from_search_b are all indexed with neither stored nor docValues.
exclude_from_search_b is the dangerous one: losing it un-hides a product a
merchandiser deliberately excluded.

The schema comment at managed-schema.xml:115 already says "vectors: MUST be
stored, or atomic updates destroy them". The trap was found once, fixed for one
field, and never generalised.
"""

import pytest

from csearch.index.schema_flags import FieldFlags
from csearch.index.solr import NotInPlaceUpdatableError, SolrAdapter

# Mirrors the deployed schema. Kept literal rather than fetched so the test
# states the constraint it is protecting instead of asking the thing it guards.
FLAGS = {
    "inv_total_i": FieldFlags(indexed=False, stored=False, doc_values=True),
    "rating_bayes_f": FieldFlags(indexed=False, stored=False, doc_values=True),
    "views_30d_i": FieldFlags(indexed=False, stored=False, doc_values=True),
    "availability_s": FieldFlags(indexed=True, stored=True, doc_values=True),
    "title_es": FieldFlags(indexed=True, stored=False, doc_values=False),
}


@pytest.fixture
def adapter():
    a = SolrAdapter("http://localhost:8983/solr")
    a._flags = FLAGS  # the guard reads this; no network in a unit test
    return a


def test_a_docvalues_only_field_is_allowed(adapter, monkeypatch):
    sent = {}

    def fake_post(url, json):
        sent["url"], sent["body"] = url, json

        class R:
            def raise_for_status(self):
                return None

        return R()

    monkeypatch.setattr(adapter._client, "post", fake_post)
    adapter.patch("acme!US!SKU1", {"inv_total_i": 7}, "catalog")

    assert sent["body"] == [{"id": "acme!US!SKU1", "inv_total_i": {"set": 7}}]


def test_an_indexed_field_is_refused(adapter):
    """availability_s is indexed and stored. Setting it here would reconstruct
    the document and take title_es, brand_text and exclude_from_search_b with
    it."""
    with pytest.raises(NotInPlaceUpdatableError) as exc:
        adapter.patch("acme!US!SKU1", {"availability_s": "out_of_stock"}, "catalog")
    assert "availability_s" in str(exc.value)


def test_the_error_names_the_fields_that_would_be_destroyed(adapter):
    """A message that says only 'not updatable' sends the reader to the wrong
    problem. The cost of the mistake is the other fields, not this one."""
    with pytest.raises(NotInPlaceUpdatableError) as exc:
        adapter.patch("acme!US!SKU1", {"title_es": "hola"}, "catalog")
    assert "title_es" in str(exc.value)


def test_a_mixed_update_is_refused_whole(adapter):
    """One ineligible field poisons the batch: Solr reconstructs the document
    for the whole update, so the eligible fields do not make it safe."""
    with pytest.raises(NotInPlaceUpdatableError):
        adapter.patch(
            "acme!US!SKU1",
            {"inv_total_i": 7, "availability_s": "out_of_stock"},
            "catalog",
        )


def test_an_unknown_field_is_refused_rather_than_assumed_safe(adapter):
    """Failing open here means a typo'd field name reconstructs the document."""
    with pytest.raises(NotInPlaceUpdatableError):
        adapter.patch("acme!US!SKU1", {"not_a_field": 1}, "catalog")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/index/test_patch_guard.py -v`

Expected: collection error — `ImportError: cannot import name 'NotInPlaceUpdatableError'`

- [ ] **Step 3: Implement the guard**

In `src/csearch/index/solr.py`, add the import near the other `csearch` imports:

```python
from csearch.index.schema_flags import FieldFlags, resolve_flags
```

Add the exception beside the existing adapter errors (next to
`SortRerankConflictError`):

```python
class NotInPlaceUpdatableError(RuntimeError):
    """A fast-lane patch named a field Solr cannot update in place.

    Solr only performs an in-place update when every target field is
    docValues-only. Given anything else it reconstructs the document from the
    index, and any field that is indexed with neither stored nor docValues is
    silently dropped in the process -- here that is title_es, brand_text,
    attr_t_* and exclude_from_search_b.

    Refusing is the only safe answer: the damage lands on fields the caller
    never mentioned, so it cannot be noticed at the call site.
    """
```

Replace `patch()` (lines 60-64) with:

```python
    def patch(self, doc_id: str, fields: dict[str, Any], collection: str) -> None:
        """Fast lane. In-place atomic 'set' on docValues-only fields.

        The docstring used to promise this and enforce nothing. See
        NotInPlaceUpdatableError for what a non-in-place update destroys.
        """
        flags = self._field_flags(collection)
        refused = [
            name for name in fields
            if not flags.get(name, FieldFlags(True, True, False)).in_place_updatable
        ]
        if refused:
            raise NotInPlaceUpdatableError(
                f"cannot patch {sorted(refused)} in place on {collection}: a "
                "field that is indexed, stored, or absent from the schema "
                "forces Solr to reconstruct the whole document, which silently "
                "drops every field it cannot read back (title_es, brand_text, "
                "attr_t_*, exclude_from_search_b). Write these through the "
                "catalogue lane instead."
            )

        atomic = {"id": doc_id, **{k: {"set": v} for k, v in fields.items()}}
        r = self._client.post(f"{self._base}/{collection}/update", json=[atomic])
        r.raise_for_status()

    def _field_flags(self, collection: str) -> dict[str, FieldFlags]:
        """Effective flags for every field, fetched once per adapter.

        Cached because the fast lane is the hot path -- a schema round trip per
        inventory tick would be its own outage. The schema only changes through
        push-solr-config.sh, which is followed by a restart.
        """
        if self._flags is None:
            self._flags = self._fetch_field_flags(collection)
        return self._flags

    def _fetch_field_flags(self, collection: str) -> dict[str, FieldFlags]:
        base = f"{self._base}/{collection}/schema"
        fields = self._client.get(f"{base}/fields?wt=json").json()["fields"]
        types = {
            ft["name"]: ft
            for ft in self._client.get(f"{base}/fieldtypes?wt=json").json()["fieldTypes"]
        }
        return {f["name"]: resolve_flags(f, types) for f in fields}
```

Add to `__init__` (after `self.authenticated = auth is not None`):

```python
        # Filled on the first patch(). None rather than {} so an empty schema
        # cannot be mistaken for a cached one.
        self._flags: dict[str, FieldFlags] | None = None
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `uv run pytest tests/index/test_patch_guard.py -v`

Expected: 5 passed

- [ ] **Step 5: Run the whole suite and lint**

Run: `uv run pytest 2>&1 | tail -3 && uv run ruff check .`

Expected: all pass, `All checks passed!`

Then: `./ops/bin/init-db.sh && ./ops/bin/init-workbench.sh`

- [ ] **Step 6: Commit**

```bash
git add src/csearch/index/solr.py tests/index/test_patch_guard.py
git commit -m "fix(index): patch() refuses fields that cannot be updated in place

The docstring said 'docValues-only fields' and nothing enforced it. Passing an
indexed field makes Solr reconstruct the document from the index, which silently
drops title_es, brand_text, attr_t_* and exclude_from_search_b -- they are
indexed with neither stored nor docValues, so there is nothing to read back.

exclude_from_search_b is the one that matters: losing it un-hides a product a
merchandiser deliberately excluded, with no error anywhere.

Zero callers today. Lane B will be built on this method."
```

---

### Task 9: Let `exclude_from_search_b` survive a reconstruction

The guard stops *our* code. It does not stop a reindex path, a future Lane C
atomic update, or an operator with `curl`. One of the four exposed fields has a
cheap fix and a security-adjacent failure mode.

**Files:**
- Modify: `ops/solr/configsets/catalog/conf/managed-schema.xml:112`

- [ ] **Step 1: Write the failing test**

Add to `tests/index/test_schema_flags_live.py`:

```python
def test_the_merchandiser_hard_filter_survives_an_atomic_update(solr_url):
    """exclude_from_search_b is how a merchandiser takes a product out of
    search. If an atomic update drops it, the product comes BACK, silently.

    BoolField sets no docValues, so this field must set it itself. The three
    other exposed fields are TextFields, which cannot have docValues at all --
    for those the guard in SolrAdapter.patch() is the only protection, and Lane C
    will have to make them stored=true before it can use atomic updates.
    """
    schema, types = solr_fields(), solr_fieldtypes()
    flags = resolve_flags(schema["exclude_from_search_b"], types)
    assert flags.survives_reconstruction, (
        "exclude_from_search_b is indexed with neither stored nor docValues, so "
        "any atomic update on this document silently un-hides the product"
    )
```

Add `resolve_flags` to that file's import from `csearch.index.schema_flags`.

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/index/test_schema_flags_live.py -v -k merchandiser`

Expected: FAIL — `exclude_from_search_b is indexed with neither stored nor docValues`

- [ ] **Step 3: Change the schema**

In `ops/solr/configsets/catalog/conf/managed-schema.xml`, line 112 currently
reads:

```xml
  <field name="exclude_from_search_b" type="boolean" indexed="true"  stored="false" default="false"/>
```

Replace with:

```xml
  <!-- docValues so the field survives a document reconstruction. BoolField sets
       no docValues of its own, so an atomic update on this document used to drop
       the flag and silently un-hide a product a merchandiser had excluded. It
       stays indexed (it is filtered on) and therefore is NOT in-place updatable;
       docValues here buys survival, not speed. -->
  <field name="exclude_from_search_b" type="boolean" indexed="true"  stored="false" docValues="true" default="false"/>
```

- [ ] **Step 4: Push the configset**

Run: `./ops/bin/push-solr-config.sh exclude_from_search_b`

Expected: the script validates the XML, uploads, reloads, and asserts the field
is live. 🔴 Never `zk upconfig` by hand — an invalid configset fails **silently**:
Solr keeps the last good schema and `RELOAD` still answers `"status": 0`.

- [ ] **Step 5: Reindex, because adding docValues to an existing field needs one**

Run: `curl -s -X POST http://localhost:8080/admin/reindex -H "Authorization: Bearer $CSEARCH_ADMIN_KEY" | python3 -m json.tool`

Expected: a blue/green build that verifies before swapping the alias. Documents
written before the change carry no docValues for this field; only a rebuild
fixes that. Postgres is the source of truth, so nothing is lost.

- [ ] **Step 6: Run the test to verify it passes**

Run: `uv run pytest tests/index/test_schema_flags_live.py -v`

Expected: 4 passed

- [ ] **Step 7: Commit**

```bash
git add ops/solr/configsets/catalog/conf/managed-schema.xml tests/index/test_schema_flags_live.py
git commit -m "fix(solr): exclude_from_search_b now survives a document reconstruction

BoolField sets no docValues, so the field was indexed with neither stored nor
docValues -- an atomic update on the document dropped it and un-hid a product a
merchandiser had deliberately excluded, silently.

title_es, brand_text and attr_t_* are TextFields and cannot take docValues. For
those the patch() guard is the only protection, and Lane C must make them
stored=true before it can use atomic updates. Recorded in the field audit."
```

---

# PHASE 3 — The audit everything else is blocked on

### Task 10: The field audit

**Files:**
- Create: `docs/superpowers/specs/2026-08-15-field-audit.md`

- [ ] **Step 1: Generate the starting inventory**

Run:

```bash
uv run python - <<'PY' > /tmp/field_audit.md
import sys
sys.path.insert(0, "src"); sys.path.insert(0, "tools")
from gen_capability_manifest import resolve, solr_fields, solr_fieldtypes, fully_populated_cpd
from csearch.index.mapping import cpd_to_solr_doc
from csearch.index.schema_flags import resolve_flags

schema, types = solr_fields(), solr_fieldtypes()
emitted = cpd_to_solr_doc(fully_populated_cpd())
print("| Solr field | I·S·D | in-place | survives atomic | must support | decision |")
print("|---|---|---|---|---|---|")
for name in sorted(emitted):
    spec = resolve(name, schema)
    if spec is None:
        print(f"| `{name}` | 🔴 NO SCHEMA FIELD | - | - | | |")
        continue
    f = resolve_flags(spec, types)
    isd = f"{'y' if f.indexed else 'n'}·{'y' if f.stored else 'n'}·{'y' if f.doc_values else 'n'}"
    print(f"| `{name}` | {isd} | {'yes' if f.in_place_updatable else 'no'} "
          f"| {'yes' if f.survives_reconstruction else '🔴 NO'} | | |")
PY
```

- [ ] **Step 2: Write the audit document**

Create `docs/superpowers/specs/2026-08-15-field-audit.md` with the generated
table pasted under this header, then fill the last two columns for every row:

```markdown
# Field audit — what each field must support, and what that forces

Lane B is blocked on this document. Nothing in
`2026-08-15-indexing-steps.md` past step 1 can start until every row below
carries a decision.

**How to fill it in.** For each field, answer *what must it support* — searched,
filtered, faceted, sorted, displayed, updated at high frequency — and derive
`I·S·D` from the answer rather than from what is there today.

**The two constraints that decide most rows:**

1. **In-place updatable requires `I=n S=n D=y`.** A field that must be BOTH
   filterable and updated at high frequency has to become two fields — one for
   each job. This is what forces the availability split, and it is the reason
   Lane B cannot start before this audit.

2. **Surviving an atomic update requires `S=y` or `D=y`.** A field that is
   indexed with neither is silently destroyed whenever any non-in-place update
   touches its document. `SolrAdapter.patch()` now refuses to be the cause, but
   the constraint is a property of the schema, not of our client.

**Decide, and record the reason:**

- The **8 emitted fields that are not indexed** — is each one genuinely
  sort/display-only, or is it an accident? `price_grp_f_*` is the interesting
  case: price filtering runs as a docValues scan, not an index lookup.
- The **3 remaining fields exposed to reconstruction** — `title_es`,
  `brand_text`, `attr_t_*`. TextFields cannot take docValues, so the only fix is
  `stored=true`, which costs index size. Lane C needs atomic updates for
  relations, so this must be settled before Lane C, not during it.
- The **33 model fields that never reach the index** — for each, map it or
  record why not. `docs/CAPABILITIES.md` lists them.
- **Which fields split in two**, and what the derived half is called.
```

- [ ] **Step 3: Commit**

```bash
git add docs/superpowers/specs/2026-08-15-field-audit.md
git commit -m "docs(spec): field audit -- the decision Lane B is blocked on

Generated from the live schema rather than authored, so the starting state is
what Solr does rather than what a table remembered."
```

---

### Task 11: Measure what dropping descriptions costs

Search matches on **title and brand only**. `short_desc`, `long_desc`,
`features` and `manufacturer` are all dropped. That is a deliberate choice
(`mapping.py:44` calls them display-only) but it has never been measured, and
the repo's own rule is that a ranking change must move nDCG@10 or it is not
worth making. This is cheap, it needs none of the registry, and the answer may
reorder Phase 4.

**Files:**
- No production change. A throwaway branch and a recorded number.

- [ ] **Step 1: Record the baseline**

Run: `uv run python tools/eval_configs.py 2>&1 | tail -20`

Expected: the known figures — lexical 0.527, vector 0.492, fusion RRF 0.537.
Write them down; the comparison is meaningless without them from the same run.

- [ ] **Step 2: Add a description field to the schema on a scratch branch**

```bash
git checkout -b spike/index-descriptions
```

In `ops/solr/configsets/catalog/conf/managed-schema.xml`, after the `title_es`
field, add:

```xml
  <field name="desc_en" type="text_en" indexed="true" stored="false"/>
```

Then: `./ops/bin/push-solr-config.sh desc_en`

- [ ] **Step 3: Emit it**

In `src/csearch/index/mapping.py`, after the title loop (lines 70-73), add:

```python
    for locale, text in doc.content.long_desc.items():
        suffix = locale.split("-")[0]
        if suffix == "en":
            out["desc_en"] = text
```

- [ ] **Step 4: Reindex and re-measure**

```bash
uv run python tools/load_esci.py
uv run python tools/eval_configs.py 2>&1 | tail -20
```

Expected: a lexical nDCG@10 that differs from 0.527. The ESCI corpus carries
product descriptions, so this is a real test, not a synthetic one.

⚠️ Read the number honestly. Adding a field to `qf` changes IDF across the whole
corpus; a *drop* is a real possible outcome and is itself worth knowing.

- [ ] **Step 5: Record the finding and throw the branch away**

Append to `docs/superpowers/specs/2026-08-15-field-audit.md`:

```markdown
## Measured: what indexing descriptions is worth

*Measured YYYY-MM-DD on 4,998 ESCI products, 5,482 human judgements.*

| config | nDCG@10 |
|---|---|
| lexical, title + brand *(today)* | 0.527 |
| lexical, + `desc_en` | **<record it>** |

<One paragraph: does this reorder Phase 4, or retire the biggest-looking hole in
the coverage table?>
```

```bash
git checkout master
git branch -D spike/index-descriptions
git add docs/superpowers/specs/2026-08-15-field-audit.md
git commit -m "docs(spec): measure what dropping descriptions costs relevance

Search matches title and brand only. The number decides whether the content gap
leads Phase 4 or drops down the list."
```

🔴 The spike branch touched the Solr schema and the index. Restore them:
`git checkout master && ./ops/bin/push-solr-config.sh title_en && uv run python tools/load_esci.py`

---

### Task 12: Pin the two decisions both consults agreed on

Variant-as-document and no nested blocks are the only architectural
recommendations both models made independently, and both said the same thing
about timing: decide before the first customer, because switching later rewrites
the query parser *and* the ingest pipeline. A decision nobody can accidentally
reverse is worth more than a decision recorded in prose.

**Files:**
- Test: `tests/index/test_document_granularity.py`

- [ ] **Step 1: Write the test**

Create `tests/index/test_document_granularity.py`:

```python
"""Variant-as-document, flat. Decided 2026-08-15 on both consults' advice.

Nested documents need `_root_` and `_nest_path_` in the schema and a full
reindex to introduce, so this is a decision that gets more expensive every day
it is deferred. Both models gave the same reason to refuse them: updating one
child re-indexes the entire block, so a 30-variant product costs 31 writes for a
single stock change -- which destroys the only thing Lane B exists to do.

This fails if someone adds the nesting fields, which makes introducing them a
deliberate act with a conversation attached rather than a schema edit.
"""

from pathlib import Path

import pytest

from csearch.index.mapping import cpd_to_solr_doc
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType

SCHEMA = (
    Path(__file__).resolve().parents[2]
    / "ops/solr/configsets/catalog/conf/managed-schema.xml"
)


def variant(variant_id: str, sku: str) -> CPD:
    """The minimum CPD that validates. `catalog_id` and `locale` are required on
    Scope, and `content` is required on CPD -- omitting any of the three raises
    a pydantic ValidationError rather than producing a partial document."""
    return CPD(
        identity=Identity(
            record_type=RecordType.VARIANT, product_id="P1",
            variant_id=variant_id, sku=sku, rollup_key="P1",
        ),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "A title"}),
    )


def test_the_schema_has_no_nested_document_fields():
    xml = SCHEMA.read_text()
    for field in ("_root_", "_nest_path_", "_nest_parent_"):
        assert f'name="{field}"' not in xml, (
            f"{field} introduces nested documents. Both consults advised against "
            "them: an update to one child re-indexes the whole block, so a "
            "30-variant product costs 31 writes per stock change. If this is "
            "being reversed on purpose, delete this test and say why in the "
            "commit -- it also requires a full reindex."
        )


def test_the_document_id_is_per_variant_not_per_product():
    """The identity half of the same decision. If doc_id were the product, two
    variants would collide on the uniqueKey and one would silently overwrite
    the other.

    The id is built from the VARIANT: `acme!US!RED-SM`.
    """
    small = cpd_to_solr_doc(variant("RED-SM", "SKU-RED-SM"))["id"]
    large = cpd_to_solr_doc(variant("RED-LG", "SKU-RED-LG"))["id"]

    assert small != large, (
        "two variants of one product produced the same Solr id, so indexing one "
        "would overwrite the other"
    )


@pytest.mark.parametrize("field", ["product_id", "variant_id", "rollup_key"])
def test_the_fields_that_make_flat_variants_workable_are_emitted(field):
    """Flat variants only work if the group can be reconstructed at query time.
    Losing any of these turns a variant grid into a list of near-duplicates."""
    assert field in cpd_to_solr_doc(variant("P1-RED", "SKU1"))
```

- [ ] **Step 2: Run it**

Run: `uv run pytest tests/index/test_document_granularity.py -v`

Expected: 5 passed. These pin what is already true — the point is that they now
fail if it stops being true.

If `test_the_document_id_is_per_variant_not_per_product` fails, **stop**. It
means two variants share a Solr id, which is silent data loss on every indexing
run, and it is a bigger problem than anything else in this plan.

- [ ] **Step 3: Record the decision**

Append to `docs/superpowers/specs/2026-08-15-indexing-steps.md`, under "Open,
and honest" — and delete the nested-documents bullet that currently sits there,
since it is now decided:

```markdown
- 🟢 **DECIDED 2026-08-15: variant-as-document, flat. No nested blocks.** Both
  consults independently, for the same reason: an update to one child re-indexes
  the entire block, so a 30-variant product costs 31 writes for one stock
  change. Pinned by `tests/index/test_document_granularity.py`. Reversing it
  needs `_root_`/`_nest_path_`, a full reindex, and a rewrite of both the query
  parser and the ingest pipeline — which is why it is decided now rather than
  after the first customer.

  ⚠️ Two fields DeepSeek says flat variants still need, neither of which exists:
  `variant_rank_i` for collapse-sort order, and `parent_rep_score` — the best
  variant's score, used to rank the *group* on a results page. Without the
  second, groups rank by whichever variant happens to sort first. Both belong to
  the field audit.
```

- [ ] **Step 4: Commit**

```bash
git add tests/index/test_document_granularity.py docs/superpowers/specs/2026-08-15-indexing-steps.md
git commit -m "test(index): pin variant-as-document and the absence of nested blocks

The only architectural decision both consults made independently, and the one
they both said to settle before the first customer. Adding _root_/_nest_path_
now fails a test rather than passing a review."
```

---

# Later phases — separate plans

Each needs its own plan; each produces working software on its own. Entry
criteria are what must be true before the plan is written, not before it is
executed.

### Phase 4 — Attribute registry and policy-driven mapping

**Goal:** Replace the hardcoded projection with a tenant-scoped registry in
Postgres, so attribute policy authored by a merchandiser reaches the index.
Takes 37 emitted fields to ~100 and closes most of the 33 dropped ones.

**Entry criteria:** Task 10 complete. Every field carries an I/S/D decision.

**Scope:** the registry table and its Wagtail screen (S9); the statistical facet
recommender with its four explainable terms; making `Attribute.facetable`,
`.searchable` and `.is_variant_axis` actually read — they are declared at
`model/document.py:45-47` and read **nowhere** in `src/`; deleting the hardcoded
default at `model/context.py:48`. Design is in
`2026-08-15-attribute-registry-design.md`.

**Do not start before the audit.** A registry that projects fields with the
wrong I/S/D flags produces ~100 fields with the same defect class the manifest
just exposed in 37.

### Phase 5 — Normalisation and derivation (Lane A steps 6 and 9)

**Goal:** UoM conversion, unit canonicalisation (`16GB` = `16 GB`), colour →
colour_family, size systems; `rollup_key`, `dedup_key`, compliance flags,
completeness score.

**Entry criteria:** Phase 4 registry exists — normalisation rules are registry
data, not code.

**Note:** this closes the `attr_s_color` / `attr_s_colour` mismatch —
`model/context.py:48` defaults to the US spelling while a tenant sending the UK
spelling gets a default facet that matches nothing.

### Phase 6 — Lane B, atomic updates

**Goal:** minutes-to-seconds price and stock updates with no reindex.

**Entry criteria:** Task 10 complete (the audit says which fields are in-place
capable) **and** Task 8 shipped (the guard is what makes the lane safe to build
on). Also needs the availability-split open question resolved — staleness versus
scan cost, measured, not argued.

### Phase 7 — Classification (Lane A step 7)

**Goal:** `product_type` and attribute archetype by zero-shot cosine against
business-type descriptors, using the e5 model already loaded. The first genuine
ML addition.

**Entry criteria:** Phase 4 — classification's output is a registry lookup key,
so it does nothing without a registry.

### Phase 8 — Lane C, relations

**Goal:** bundle availability on the zero boundary; variant group membership.

**Entry criteria:** the three TextFields exposed to reconstruction
(`title_es`, `brand_text`, `attr_t_*`) must be resolved first. Lane C uses
**atomic**, not in-place, updates — it is the one lane that will actually
trigger the reconstruction path.

**Fitment stays parked** (Ajay, 2026-08-15). Nothing above depends on it.

---

## Execution notes

**After every test run**, without exception:

```bash
./ops/bin/init-db.sh
./ops/bin/init-workbench.sh
```

The `db` fixture drops its tables at teardown and pytest-django flushes
Wagtail's `Locale`, root `Page` and default `Site`. A green suite leaves the API
serving HTTP 200 with no `rules` or `synonyms` table, and `/workbench/admin/`
answering HTTP 500 with `NoReverseMatch` — a message that says nothing about its
cause. `migrate` will not fix it; the migrations are applied and only their data
is gone.

**Never edit the Solr configset by hand.** `./ops/bin/push-solr-config.sh <field>`
validates the XML before uploading and asserts the field is live afterwards. An
invalid configset fails silently: Solr keeps the last good schema and `RELOAD`
still answers `"status": 0`. A double hyphen inside an XML comment is enough to
trigger it.

**Never commit until asked.** Each task ends with a commit step; run it only
when the change has been shown and approved.
