"""Does the lexical fallback drown the vector branch on a cross-lingual query?

    uv run python tools/xling_probe.py

CLAUDE.md calls cross-lingual semantic retrieval "the differentiator", and it
does not work: `ventilador de techo` returns air vents rather than ceiling fans.
Two causes were proposed and never separated:

  (a) the corpus may contain no Spanish-language fan products at all, so the
      test is unfair; or
  (b) when the strict lexical pass finds nothing the pipeline loosens to
      match_mode=any, and those weak matches drown the vector branch in the
      fusion.

This measures both, through the REAL running API rather than an injected fake.

The isolation trick needs no code change. In RetrieveStage the fallback fires
only when the REQUESTED mode is `all_partial`:

    if requested == "all_partial" and results.total == 0:
        plan = plan.model_copy(update={"match_mode": "any"})

So asking for `all` on a query with no strict lexical match gives a lexical
branch of zero documents and NO fallback -- and the fusion then contains the
vector branch alone. Comparing `all` against `all_partial` isolates exactly the
contribution of the fallback.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

API = "http://localhost:8099"
KEY = Path("/tmp/anvi.key").read_text().strip()
SOLR = "http://localhost:8983/solr/catalog_esci_v1/select"

# A hit counts as relevant if its title says it is the kind of thing the Spanish
# query asked for. Deliberately generous: the question is whether ANYTHING
# relevant surfaces, not how well it is ordered.
RELEVANT = re.compile(r"ceiling fan|exhaust fan|ventilation fan|bathroom fan", re.I)


def search(**kw) -> dict:
    body = {"site_id": "US", "rows": 20, **kw}
    req = urllib.request.Request(
        f"{API}/search", data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def titles(resp: dict) -> list[str]:
    """Pull result titles out of the layout, whatever zone they landed in."""
    out: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            if "title" in node and isinstance(node["title"], str) and "doc_id" in node:
                out.append(node["title"])
            elif node.get("type") in ("product", "hit") and "title" in node:
                out.append(node["title"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(resp.get("layout", []))
    return out


def first_relevant(ts: list[str]) -> str:
    for i, t in enumerate(ts, 1):
        if RELEVANT.search(t):
            return f"rank {i}"
    return "NONE in top 20"


def solr_count(q: str, field: str = "title_en") -> int:
    url = f"{SOLR}?q={urllib.parse.quote(f'{field}:{q}')}&rows=0&wt=json"
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)["response"]["numFound"]


def row(label: str, resp: dict) -> None:
    ts = titles(resp)
    fell = resp.get("diag", {}).get("notes", {}).get("match_fallback")
    print(f"  {label:<34} total={resp['total']:<6} fallback={str(bool(fell)):<5} "
          f"first relevant: {first_relevant(ts)}")
    for t in ts[:3]:
        mark = "✓" if RELEVANT.search(t) else " "
        print(f"      {mark} {t[:82]}")


if __name__ == "__main__":

    ES = "ventilador de techo"
    EN = "ceiling fan"

    print("\n=== (a) does the corpus contain any Spanish at all? ===")
    for term in ("ventilador", "techo", "ventilation", "ceiling"):
        print(f"  title_en:{term:<12} {solr_count(term):>6} docs")

    print(f"\n=== control: the SAME question in English -- '{EN}' ===")
    row("english, semantic", search(q=EN, semantic=True))

    print(f"\n=== (b) the Spanish query, four ways -- '{ES}' ===")
    row("all         · lexical only", search(q=ES, semantic=False, match_mode="all"))
    row("all         · + vector", search(q=ES, semantic=True, match_mode="all"))
    row("all_partial · lexical only", search(q=ES, semantic=False, match_mode="all_partial"))
    row("all_partial · + vector  (DEFAULT)", search(q=ES, semantic=True, match_mode="all_partial"))

    print("\n  Read it like this: if 'all · + vector' surfaces a relevant fan and")
    print("  'all_partial · + vector' does not, the FALLBACK is what buries it —")
    print("  cause (b). If neither does, the corpus cannot answer — cause (a).\n")
