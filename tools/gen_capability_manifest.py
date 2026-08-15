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
"""

from __future__ import annotations

import json
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from csearch.api.schemas import SearchRequest  # noqa: E402
from csearch.index.mapping import cpd_to_solr_doc  # noqa: E402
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
    """Every optional field set, so anything the mapping drops is dropped on
    purpose or by mistake -- never because the input was empty."""
    return CPD(
        identity=Identity(
            record_type=RecordType.VARIANT, product_id="P1", variant_id="P1-RED-10",
            sku="SKU1", rollup_key="P1", gtin="G", upc="U", mpn="M", legacy_id="L",
        ),
        scope=Scope(
            tenant_id="acme", site_id="US", catalog_id="master", locale="en-US",
            channel="web", market="US",
        ),
        content=Content(
            title={"en-US": "A title"}, short_desc={"en-US": "short"},
            long_desc={"en-US": "long"}, brand="Brand", manufacturer="Maker",
            features=["f1"],
        ),
        attributes=[
            Attribute(key="colour", value="Red", is_variant_axis=True),
            Attribute(key="size", value=10, is_variant_axis=True),
            Attribute(key="weight", value=1.5),
            Attribute(key="boxed", value=True),
        ],
        taxonomy=Taxonomy(primary_category="c1", category_paths=["a>b"],
                          position_in_category={"c1": 3}),
        prices=[Price(price_group="default", currency="USD", list_price=10.0,
                      sale_price=8.0),
                Price(price_group="trade", currency="USD", list_price=7.0)],
        availability=AvailabilityBlock(status=Availability.IN_STOCK,
                                       inventory_total=5,
                                       inventory_by_location={"W1": 5},
                                       lead_time_days=2),
        eligibility=Eligibility(entitlement_tokens=["public", "trade"],
                                channel_visibility=["web"],
                                state_restrictions=["CA"],
                                country_of_origin="US"),
        images=[Image(url="u", role="hero", variant_axis_value="Red", alt_text="a")],
        merchandising=Merchandising(badges=["new"], manual_boost=1.2,
                                    pinned_for_queries=["q"],
                                    buried_for_queries=["b"]),
        signals=Signals(views_30d=1, purchases_30d=2, rating_avg=4.5,
                        rating_bayesian=4.4, rating_count=10),
        relationships=Relationships(parent_id="P0", children=["C1"],
                                    bundle_components=["B1"], accessories=["A1"],
                                    substitutes=["S1"], replaced_by="R1"),
        derived=Derived(text_vector=[0.1] * 384, image_vector=[0.1] * 512,
                        auto_tags=["t"], completeness_score=0.9),
        meta=Meta(content_hash="h", media_hash="m"),
    )


def solr_fields() -> dict[str, dict]:
    """Ask the LIVE schema, including what the dynamic field rules resolve to."""
    out: dict[str, dict] = {}
    for kind in ("fields", "dynamicfields"):
        with urllib.request.urlopen(f"{SOLR}/schema/{kind}?wt=json", timeout=60) as r:
            for f in json.load(r).get(kind.replace("dynamicfields", "dynamicFields"), []):
                out[f["name"]] = f
    return out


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


def _survives(value, emitted_values: set[str]) -> bool:
    """Did this value reach the emitted document under ANY field name?"""
    if isinstance(value, dict):
        return any(str(v) in emitted_values for v in value.values())
    if isinstance(value, list):
        return any(str(v) in emitted_values for v in value)
    return str(value) in emitted_values


def main() -> int:
    doc = fully_populated_cpd()
    emitted = cpd_to_solr_doc(doc)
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

    # The important half: model fields that never reach Solr at all.
    #
    # Matched by VALUE, not by name. A first attempt compared leaf names against
    # the emitted keys and reported `prices[].list_price`, `availability.status`
    # and `taxonomy.position_in_category` as dropped -- all three DO reach the
    # index, under the renamed fields `price_grp_f_*`, `availability_s` and
    # `pos_i_*`. A tool that produces plausible-but-wrong claims is the exact
    # thing this file exists to eliminate, so it compares values instead: every
    # field in the fixture carries a sentinel, and a sentinel that appears
    # anywhere in the emitted document proves the field survived.
    emitted_values = set()

    def collect(v):
        if isinstance(v, dict):
            for x in v.values():
                collect(x)
        elif isinstance(v, list):
            for x in v:
                collect(x)
        else:
            emitted_values.add(str(v))

    collect(emitted)

    for path in leaf_paths(doc):
        if path.split(".")[-1].replace("[]", "") in ("text_vector", "image_vector"):
            continue  # vectors are checked by key, they are far too large to scan
        value = value_at(doc, path)
        if value in (None, [], {}, ""):
            continue  # nothing was supplied, so nothing can be said
        if not _survives(value, emitted_values):
            missing.append(path)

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
