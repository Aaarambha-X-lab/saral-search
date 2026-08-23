"""Did adding identifier fields change RANKING for ordinary queries?

    uv run python tools/eval_identifier_fields.py

Written to check the FIRST attempt at identifier search -- four extra
entries in edismax `qf` -- and it is what caught that attempt being wrong:
nDCG@10 fell 0.1421 -> 0.1386 over 400 judged queries, and every regression
was a query containing numbers, because `mm` is computed across the dismax
clauses and the field COUNT changed it.

Kept because the shipped design (a separate branch, only on zero-result
queries) must keep scoring IDENTICALLY. Set AFTER to a different qf to
re-run the original comparison.
"""
import json
import pathlib
import sys

import httpx

sys.path.insert(0, str(pathlib.Path("src").resolve()))
sys.path.insert(0, str(pathlib.Path(".").resolve()))
from tools.eval_ndcg import ndcg_at_k  # noqa: E402

SOLR = "http://localhost:8983/solr/catalog_esci_v1/select"
BEFORE = "title_en^3 brand_text^1.5 desc_en^0.5"
AFTER = BEFORE  # branch design: qf is UNCHANGED
K = 10

judged = json.loads(pathlib.Path("tools/judged_set_esci.json").read_text())

# 🔴 Only queries whose judged documents are ACTUALLY IN this 4,998-product
# corpus. The judged set covers 26,416 queries against the full ESCI catalogue;
# scoring a query whose relevant documents were never indexed measures the
# corpus, not the ranking. A first pass without this filter reported nDCG@10 of
# 0.0062 for both arms -- a metric that cannot tell two systems apart is not a
# measurement (repo trap 9).
indexed = set()
with httpx.Client(timeout=60.0) as c:
    start = 0
    while True:
        r = c.get(SOLR, params={"q": "*:*", "fl": "id", "rows": 1000,
                                "start": start, "wt": "json", "sort": "id asc"})
        page = r.json()["response"]["docs"]
        if not page:
            break
        indexed.update(d["id"] for d in page)
        start += len(page)

usable = sorted(
    q for q, rel in judged.items()
    if any(g >= 2 and d in indexed for d, g in rel.items())
)
sample = usable[:: max(1, len(usable) // 400)][:400]
print(f"  corpus: {len(indexed)} indexed documents")
print(f"  {len(usable)} judged queries land in it; scoring {len(sample)}\n")

with httpx.Client(timeout=30.0) as c:
    for label, qf in (("before", BEFORE), ("after ", AFTER)):
        total, scored = 0.0, 0
        for q in sample:
            r = c.get(SOLR, params={
                "q": q, "defType": "edismax", "qf": qf, "mm": "2<-1 5<80%",
                "rows": K, "fl": "id", "wt": "json",
            })
            docs = r.json()["response"]["docs"]
            rel = judged[q]
            total += ndcg_at_k(rel, [d["id"] for d in docs], K)
            scored += 1
        print(f"  {label}  nDCG@10 = {total/scored:.4f}")
