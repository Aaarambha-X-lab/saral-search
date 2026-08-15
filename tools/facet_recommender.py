"""Score which attributes deserve to be facets, and explain every verdict.

    uv run python tools/facet_recommender.py            # whole catalogue
    uv run python tools/facet_recommender.py "fan"      # within a result set

Today the "standard navigation set" is a hardcoded list of three
(`model/context.py:48`): brand, category, colour. Every tenant, every category,
every product type. This is the first step towards replacing it with a
recommendation the merchandiser can see the reasoning for and override.

There is deliberately no machine learning here. The fifth and best signal --
whether shoppers actually use a facet -- needs behavioural events, which are off
by default and blocked on a DPIA. A model trained on synthetic refinements would
be a model of nothing, the same reason learning-to-rank is deferred. So: four
statistical terms, each explainable in one sentence, and a fifth added later
when the data is real.

Field discovery uses Solr's Luke handler, which reports the fields ACTUALLY
present in the index and how many documents carry each -- so coverage is
measured, not estimated.
"""

from __future__ import annotations

import json
import math
import sys
import urllib.parse
import urllib.request

SOLR = "http://localhost:8983/solr/catalog_esci_v1"

# Below this, a facet applies to too little of the set to be worth a slot.
MIN_COVERAGE = 0.10
# One value is no choice at all; hundreds is an unusable panel.
MIN_VALUES, MAX_VALUES = 2, 40


def get(path: str, **params) -> dict:
    qs = urllib.parse.urlencode({"wt": "json", **params})
    with urllib.request.urlopen(f"{SOLR}/{path}?{qs}", timeout=120) as r:
        return json.load(r)


def candidate_fields() -> dict[str, int]:
    """Every attribute-ish field really in the index, with its document count."""
    info = get("admin/luke", numTerms=0)
    out = {}
    for name, spec in info.get("fields", {}).items():
        if name.startswith(("attr_s_", "attr_i_", "attr_f_", "attr_b_")) or name in (
            "brand_exact", "primary_category", "availability_s", "record_type",
        ):
            out[name] = spec.get("docs", 0)
    return out


def score(field: str, counts: list[tuple[str, int]], total: int) -> dict:
    """Four terms, each of which can be said out loud."""
    covered = sum(c for _, c in counts)
    coverage = covered / total if total else 0.0
    n = len(counts)

    # Normalised entropy: 1.0 = perfectly even split, 0.0 = everything in one
    # bucket. A facet where 95% of products share a value separates nothing.
    balance = 0.0
    if covered and n > 1:
        h = -sum((c / covered) * math.log(c / covered) for _, c in counts if c)
        balance = h / math.log(n)

    # Clicking the median value should meaningfully reduce the set.
    median = sorted(c for _, c in counts)[n // 2] if n else 0
    selectivity = 1 - (median / covered) if covered else 0.0

    # Too few values is no choice; too many is an unusable panel.
    if n < MIN_VALUES:
        size_fit = 0.0
    elif n <= MAX_VALUES:
        size_fit = 1.0
    else:
        # Gentle, because a searchable facet handles high cardinality fine.
        size_fit = max(0.25, 1 - (n - MAX_VALUES) / 400)

    return {
        "field": field, "coverage": coverage, "values": n, "balance": balance,
        "selectivity": selectivity, "size_fit": size_fit,
        "score": coverage * balance * size_fit * (0.5 + 0.5 * selectivity),
        "top": counts[:3],
    }


def reason(s: dict, total: int) -> str:
    """The sentence a merchandiser reads instead of a black box."""
    if s["coverage"] < MIN_COVERAGE:
        return (f"only {s['coverage']:.0%} of products carry it — too few for a "
                f"panel slot")
    if s["values"] < MIN_VALUES:
        return "every product shares one value, so it separates nothing"
    if s["values"] > MAX_VALUES:
        # NOT a rejection. A brand facet with 105 values is normal in commerce --
        # you show the top ten and a search box. High cardinality picks the facet
        # TYPE; it does not disqualify the attribute. The first version of this
        # function said "unusable" while the score still recommended the field,
        # so the number and the sentence disagreed -- the exact black-box
        # failure this whole design exists to prevent.
        return (f"{s['values']} values, present on {s['coverage']:.0%} — too many "
                f"for a plain list: recommend a SEARCHABLE facet (top 10 + search)")
    if s["balance"] < 0.35:
        top, n = s["top"][0]
        return (f"lopsided: '{top}' holds {n}/{total} on its own, so refining "
                f"barely narrows anything")
    return (f"present on {s['coverage']:.0%}, {s['values']} values, splits evenly "
            f"(balance {s['balance']:.2f}), median refinement removes "
            f"{s['selectivity']:.0%}")


def main() -> int:
    q = sys.argv[1] if len(sys.argv) > 1 else "*:*"
    base = get("select", q=q, rows=0, defType="edismax" if q != "*:*" else "lucene",
               **({"qf": "title_en brand_exact"} if q != "*:*" else {}))
    total = base["response"]["numFound"]
    print(f'\nresult set: q={q!r} -> {total:,} documents\n')
    if not total:
        return 1

    scored = []
    for field, _docs in sorted(candidate_fields().items()):
        params = {"q": q, "rows": 0, "facet": "true", "facet.field": field,
                  "facet.limit": -1, "facet.mincount": 1}
        if q != "*:*":
            params |= {"defType": "edismax", "qf": "title_en brand_exact"}
        raw = get("select", **params)["facet_counts"]["facet_fields"][field]
        counts = [(raw[i], raw[i + 1]) for i in range(0, len(raw), 2)]
        if counts:
            scored.append(score(field, counts, total))

    scored.sort(key=lambda s: -s["score"])
    hard_coded = {"brand_exact", "primary_category", "attr_s_color"}

    print("  RECOMMENDED")
    shown = 0
    for s in scored:
        if s["score"] <= 0 or shown >= 8:
            break
        mark = " (already in the hardcoded set)" if s["field"] in hard_coded else ""
        kind = "searchable" if s["values"] > MAX_VALUES else "list"
        print(f"    {s['score']:.3f}  {s['field']}  [{kind}]{mark}")
        print(f"           {reason(s, total)}")
        shown += 1

    print("\n  NOT RECOMMENDED, and why")
    for s in [x for x in scored if x["score"] <= 0][:5]:
        print(f"    {s['field']}")
        print(f"           {reason(s, total)}")

    missed = hard_coded - {s["field"] for s in scored[:shown] if s["score"] > 0}
    if missed:
        print(f"\n  🔴 hardcoded today but NOT recommended here: {sorted(missed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
