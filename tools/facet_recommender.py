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
import pathlib
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from csearch.registry.recommend import (  # noqa: E402
    candidate_fields as _eligible,
)
from csearch.registry.recommend import (  # noqa: E402
    explain,
    recommend_facets,
)

SOLR = "http://localhost:8983/solr/catalog_esci_v1"

# MIN_COVERAGE, MIN_VALUES and MAX_VALUES come from csearch.registry.recommend:
# a second copy here would let the CLI and the workbench disagree about what
# they recommend, which is the one thing this feature cannot afford.


def get(path: str, **params) -> dict:
    qs = urllib.parse.urlencode({"wt": "json", **params})
    with urllib.request.urlopen(f"{SOLR}/{path}?{qs}", timeout=120) as r:
        return json.load(r)


def candidate_fields() -> dict[str, int]:
    """Every attribute-ish field really in the index, with its document count.

    Luke, because `attr_s_material` is an instance of a dynamic pattern and the
    schema only knows the pattern. Which of those names are ELIGIBLE is the
    shared rule -- this list used to be duplicated here and in the workbench,
    and the two had already drifted over `record_type`.
    """
    info = get("admin/luke", numTerms=0)
    fields = info.get("fields", {})
    return {name: fields[name].get("docs", 0) for name in _eligible(list(fields))}


def main() -> int:
    q = sys.argv[1] if len(sys.argv) > 1 else "*:*"
    base = get("select", q=q, rows=0, defType="edismax" if q != "*:*" else "lucene",
               **({"qf": "title_en brand_exact"} if q != "*:*" else {}))
    total = base["response"]["numFound"]
    print(f'\nresult set: q={q!r} -> {total:,} documents\n')
    if not total:
        return 1

    docs = candidate_fields()
    counts_by_field = {}
    for field, _docs in sorted(docs.items()):
        params = {"q": q, "rows": 0, "facet": "true", "facet.field": field,
                  "facet.limit": -1, "facet.mincount": 1}
        if q != "*:*":
            params |= {"defType": "edismax", "qf": "title_en brand_exact"}
        raw = get("select", **params)["facet_counts"]["facet_fields"][field]
        counts = {raw[i]: raw[i + 1] for i in range(0, len(raw), 2)}
        if counts:
            counts_by_field[field] = counts

    # The shared entry point, so the CLI and the workbench cannot disagree about
    # redundancy any more than they disagree about coverage. Doc counts come
    # from Luke: summing facet counts truncates at facet.limit and understated
    # brand_exact as 25% of a catalogue it is on 96% of.
    scored = recommend_facets(counts_by_field, total, docs)
    hard_coded = {"brand_exact", "primary_category", "attr_s_color"}

    print("  RECOMMENDED")
    shown = 0
    for s in scored:
        if s.score <= 0 or shown >= 8:
            break
        mark = " (already in the hardcoded set)" if s.field in hard_coded else ""
        kind = s.facet_kind
        print(f"    {s.score:.3f}  {s.field}  [{kind}]{mark}")
        print(f"           {explain(s, total)}")
        shown += 1

    print("\n  NOT RECOMMENDED, and why")
    for s in [x for x in scored if x.score <= 0][:5]:
        print(f"    {s.field}")
        print(f"           {explain(s, total)}")

    missed = hard_coded - {s.field for s in scored[:shown] if s.score > 0}
    if missed:
        print(f"\n  🔴 hardcoded today but NOT recommended here: {sorted(missed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
