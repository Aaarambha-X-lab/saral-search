"""Generate the capability manifest by EXECUTING the code, not by reading it.

    uv run python tools/gen_capability_manifest.py

Why this exists
---------------
Every wrong claim made about this system in the 2026-08-15 review had the same
shape: someone read prose that had drifted from the code and repeated it.

  - "the pipeline has 9 stages"          -- it has 10; `attributes` was missing
                                            from every document
  - "category position sort is missing"  -- it worked; `module="static"` falls
                                            through to the client's own field
  - "cross-lingual does not work"        -- it was our bug, not the model's

And a whole category of defects shares that shape too: a field that is in the
model, is never emitted to Solr, and therefore can never be searched -- while
everything about the code *looks* like the feature exists. `collapse`,
`image_vector`, `is_variant_axis` and `bundle_components` were all found this
way, one at a time, by hand.

So this tool does not parse anything. It builds a CPD with EVERY field
populated, runs the real `cpd_to_solr_doc` over it, and asks the live Solr
schema what it did with the result. What comes out is true by construction.

The companion test `tests/test_capability_manifest.py` fails when a field stops
reaching the index, so the next one is caught by the build rather than by
somebody noticing months later.

And then this tool was wrong, in four ways
-------------------------------------------
Written to stop prose drifting from code, it drifted itself, and every document
downstream repeated it. Recorded here because a tool claiming to be true by
construction has to carry its own history:

  1. **docValues was read from the FIELD entry alone.** Solr inherits field
     properties from the fieldType, and `<fieldType name="string">` sets
     docValues="true" -- so 24 emitted fields reported no. Measured: 25 of 37
     compared fields disagreed with Solr's own Luke handler under the old
     logic, 0 under the new. That column reached the attribute-schema spec and
     then a consult brief, which returned "tenant_id docValues=false is a
     memory bomb" as its top critical finding, against a field that was never
     broken.

  2. **Survival was judged by matching a VALUE, and the fixture reused values.**
     "US" was site_id and country_of_origin; 5 was inventory_total and a
     per-location quantity; 10 was the size attribute and rating_count; "Red"
     was the colour attribute and the image swatch. Five real gaps looked
     indexed.

  3. **A boolean cannot be judged by value at all.** The document emits True
     and False, so EVERY boolean leaf matched one of them -- hiding that
     is_variant_axis, facetable and searchable never reach the index, which is
     the exact gap the attribute registry exists to close.

  4. **An unset leaf is SKIPPED, not reported**, so five fields were never
     measured at all. Two of them, scope.effective_from and effective_to, are
     declared in managed-schema.xml and populated by nothing.

Two entries came OFF the list in exchange: `attributes[].key` and
`prices[].price_group` survive encoded in a field NAME, which value-matching
cannot see. Net: 30 reported, 41 real.

⚠️ The commit that fixed these (4cd22f7) is titled "seven wrong claims" and its
body says "three independent ways" before listing four. Both numbers are wrong;
four is the count, and the discrepancy is left in the history rather than
rewritten, with the correction recorded here.
"""

from __future__ import annotations

import json
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from csearch.api.schemas import SearchRequest  # noqa: E402
from csearch.capability.contract import emitted_field_flags  # noqa: E402,F401
from csearch.capability.reference_document import reference_cpd  # noqa: E402
from csearch.index.mapping import cpd_to_solr_doc  # noqa: E402
from csearch.index.schema_flags import effective  # noqa: E402
from csearch.model.document import (  # noqa: E402
    CPD,
    Attribute,
    AvailabilityBlock,
    Content,
    Derived,
    Eligibility,
    Identity,
    Image,
    Merchandising,
    Meta,
    Price,
    Relationships,
    Scope,
    Signals,
    Taxonomy,
)
from csearch.model.enums import Availability, RecordType  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "CAPABILITIES.md"
SOLR = "http://localhost:8983/solr/catalog_esci_v1"


def fully_populated_cpd() -> CPD:
    """The reference document, now owned by csearch.capability so the manifest
    and the machine-readable contract are generated from the SAME input. Kept as
    a named function here because the tests and this file's own docstring refer
    to it."""
    return reference_cpd()


def _superseded_fully_populated_cpd() -> CPD:
    """Every optional field set to a value unique across the whole document, so
    anything the mapping drops is dropped on purpose or by mistake -- never
    because the input was empty, and never because some other field happened to
    carry the same value.

    Uniqueness is load-bearing. Survival is decided by matching values, and the
    earlier fixture reused them: "US" was both site_id and country_of_origin,
    5 was both inventory_total and a per-location quantity, 10 was both the size
    attribute and rating_count, "Red" was both the colour attribute and the
    image swatch. Five real gaps were invisible for that reason alone.

    🔴 EVERY leaf must carry a value. dropped_paths() skips anything unset --
    "nothing was supplied, so nothing can be said" -- so an unset field is not
    reported as dropped, it is not reported at all. Five were unset until
    2026-08-15, and two of them (scope.effective_from / effective_to) are
    DECLARED IN THE SOLR SCHEMA and populated by nothing: product-level
    scheduling looks supported at every layer and does nothing.

    Three values are deliberately NOT sentinels:
      role="hero"    -- cpd_to_solr_doc looks for exactly that string
      locale="en-US" -- must parse as a locale, and collides with nothing
      the attribute keys -- they become the field NAMES (attr_s_colour)
    """
    return CPD(
        identity=Identity(
            record_type=RecordType.VARIANT, product_id="idprod",
            variant_id="idvar", sku="idsku", rollup_key="idroll",
            gtin="idgtin", upc="idupc", mpn="idmpn", legacy_id="idlegacy",
        ),
        scope=Scope(
            tenant_id="scptenant", site_id="scpsite", catalog_id="scpcat",
            locale="en-US", channel="scpchan", market="scpmkt",
            effective_from=datetime(2001, 1, 1, tzinfo=UTC),
            effective_to=datetime(2002, 2, 2, tzinfo=UTC),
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
                                embargo_until=datetime(2003, 3, 3, tzinfo=UTC),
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
        meta=Meta(content_hash="mtchash", media_hash="mtmhash",
                  enrichment={"mtenrichk": "mtenrichv"},
                  provenance={"mtprovk": "mtprovv"}),
    )


def solr_fields() -> dict[str, dict]:
    """Ask the LIVE schema, including what the dynamic field rules resolve to."""
    out: dict[str, dict] = {}
    for kind in ("fields", "dynamicfields"):
        with urllib.request.urlopen(f"{SOLR}/schema/{kind}?wt=json", timeout=60) as r:
            for f in json.load(r).get(kind.replace("dynamicfields", "dynamicFields"), []):
                out[f["name"]] = f
    return out


def solr_fieldtypes() -> dict[str, dict]:
    """The other half of the schema. Field flags are inherited from the
    fieldType, and `/schema/fields` does not tell you so."""
    with urllib.request.urlopen(f"{SOLR}/schema/fieldtypes?wt=json", timeout=60) as r:
        return {ft["name"]: ft for ft in json.load(r)["fieldTypes"]}


def resolve(name: str, schema: dict[str, dict]) -> dict | None:
    if name in schema:
        return schema[name]
    for pattern, spec in schema.items():
        if pattern.startswith("*") and name.endswith(pattern[1:]):
            return spec
        if pattern.endswith("*") and name.startswith(pattern[:-1]):
            return spec
    return None


def leaf_paths(model, prefix="") -> list[str]:
    """Every scalar path in the CPD, so nothing can be silently unaccounted for."""
    paths = []
    for name in type(model).model_fields:
        value = getattr(model, name)
        path = f"{prefix}{name}"
        if hasattr(type(value), "model_fields"):
            paths.extend(leaf_paths(value, f"{path}."))
        elif isinstance(value, list) and value and hasattr(type(value[0]), "model_fields"):
            paths.extend(leaf_paths(value[0], f"{path}[]."))
        else:
            paths.append(path)
    return paths


def value_at(model, path: str):
    """Follow a dotted leaf path, taking the first element of any list."""
    cur = model
    for part in path.split("."):
        if part.endswith("[]"):
            cur = getattr(cur, part[:-2])
            if not cur:
                return None
            cur = cur[0]
        else:
            cur = getattr(cur, part, None)
        if cur is None:
            return None
    return cur


def _is_boolean(value) -> bool:
    """A list of bools counts too: the leaf carries no more information than
    one bool does."""
    if isinstance(value, list):
        return bool(value) and all(isinstance(v, bool) for v in value)
    return isinstance(value, bool)


def _survives(value, emitted_values: set[str], emitted_keys: set[str],
              leaf_name: str = "") -> bool:
    """Did this value reach the emitted document, as a value OR inside a field
    name?

    Both halves are needed. `availability.status` survives as the VALUE of
    `availability_s`; `attributes[].key` survives as part of the NAME
    `attr_s_colour` and can never appear as a value. An earlier version checked
    names only and reported three surviving fields as dropped; checking values
    only reported two dropped fields as surviving.

    🔴 BOOLEANS ARE DECIDED BY NAME, NEVER BY VALUE. A bool carries no
    identifying information -- there are two of them and this document emits
    both (`attr_b_boxed` is True, `exclude_from_search_b` is False), so EVERY
    boolean leaf matched something and was reported as reaching the index.
    Three did not: `attributes[].is_variant_axis`, `.facetable` and
    `.searchable` are authored by a merchandiser and thrown away by the mapper,
    which is exactly the defect class this file exists to catch. It had been
    hiding them since the day it was written.
    """
    if _is_boolean(value):
        return any(leaf_name and leaf_name in key for key in emitted_keys)

    items = (list(value.values()) if isinstance(value, dict)
             else value if isinstance(value, list) else [value])
    for item in items:
        # A value can be TRANSFORMED on the way out. Dates are serialised to
        # Solr's literal (UTC, seconds, a bare Z), so `str(datetime)` gives
        # "2001-01-01 00:00:00+00:00" and the index holds
        # "2001-01-01T00:00:00Z" -- the field reaches Solr and the comparison
        # says it did not. That is the third way this check has been wrong, after
        # value collisions and booleans.
        if isinstance(item, datetime):
            from csearch.index.mapping import _solr_date

            if _solr_date(item) in emitted_values:
                return True
        text = str(item)
        if text in emitted_values or any(text in k for k in emitted_keys):
            return True
    # A dict's KEYS can be encoded in field names too: position_in_category
    # becomes pos_i_<category>, and a price group becomes price_grp_f_<group>.
    if isinstance(value, dict):
        return any(str(k) in name for k in value for name in emitted_keys)
    return False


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
        leaf_name = path.split(".")[-1].replace("[]", "")
        if not _survives(value, values, keys, leaf_name):
            out.add(path)
    return out


def main() -> int:
    doc = fully_populated_cpd()
    emitted = cpd_to_solr_doc(doc)
    schema = solr_fields()
    types = solr_fieldtypes()

    rows = []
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

    # The important half: model fields that never reach Solr at all. See
    # dropped_paths() for why survival is judged by value AND by field name.
    missing = sorted(dropped_paths(doc, emitted))

    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    lines = [
        "# Capability manifest",
        "",
        f"**Generated {stamp} by `tools/gen_capability_manifest.py`. Do not edit.**",
        "",
        "Produced by building a canonical product document with every field",
        "populated, running the real `cpd_to_solr_doc` over it, and asking the live",
        "Solr schema what happened. Nothing here is parsed or asserted by hand.",
        "",
        "`indexed=no` means the field **cannot be filtered or searched on** — it can",
        "still be sorted and faceted if it has docValues.",
        "",
        "## What reaches the index",
        "",
        "| Solr field | type | indexed | stored | docValues |",
        "|---|---|---|---|---|",
    ]
    lines += [f"| `{n}` | {t} | {i} | {s} | {d} |" for n, t, i, s, d in rows]

    lines += [
        "",
        "## Model fields that never reach the index",
        "",
        "Each of these is in the canonical document and is dropped on the way to",
        "Solr. That is not automatically a bug — plenty of them are display-only —",
        "but every one is a feature that **cannot be searched, filtered or faceted**,",
        "and the code gives no sign of it.",
        "",
    ]
    lines += [f"- `{m}`" for m in sorted(missing)] or ["- (none)"]

    knobs = sorted(SearchRequest.model_fields)
    lines += [
        "",
        "## What a request can actually ask for",
        "",
        "Anything not in this list cannot be reached by a caller, however well",
        "supported it is underneath.",
        "",
        "| knob | default |",
        "|---|---|",
    ]
    for k in knobs:
        f = SearchRequest.model_fields[k]
        default = f.default if f.default is not None else "—"
        if repr(default).startswith("PydanticUndefined"):
            default = "*required*"
        lines.append(f"| `{k}` | `{default}` |")

    OUT.write_text("\n".join(lines) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}")
    print(f"  solr fields emitted        : {len(rows)}")
    print(f"  of which NOT indexed       : {sum(1 for r in rows if r[2] == '**no**')}")
    print(f"  model fields never indexed : {len(missing)}")
    print(f"  request knobs              : {len(knobs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
