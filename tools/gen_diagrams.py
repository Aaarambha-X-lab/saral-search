"""Generate every diagram for the Anvi product document.

    uv run python tools/gen_diagrams.py

All six share one palette and one set of primitives (tools/anvi_draw.py), so a
concept keeps its colour across diagrams and "dashed grey" always means the same
thing.

Numbers in these diagrams are MEASURED, never illustrative. The per-stage
timings come from a real request against the running app; the nDCG figures come
from the evaluation harness over 5,482 human judgements. Where a number does not
exist -- per-configuration latency for lexical-only and vector-only, say -- the
diagram omits it rather than inventing a plausible one.
"""

from __future__ import annotations

from anvi_draw import (
    COPPER,
    COPPER_FILL,
    NAVY,
    NAVY_FILL,
    NAVY_MID,
    NAVY_SOFT,
    RULE,
    SLATE,
    TODO_INK,
    TODO_LINE,
    WHITE,
    Canvas,
)

# ============================================================ 1 · architecture


def architecture() -> str:
    c = Canvas(1560, 726)
    c.rect(14, 14, 1532, 698, fill=WHITE, line=TODO_LINE, r=12, dash=True, sw=1.5)
    c.text(32, 42, "CUSTOMER VPC  /  ON-PREMISES", size=12.5, weight="bold",
           fill=SLATE, spacing=1.2)
    c.note(32, 60, "Anvi runs entirely inside the customer's network. "
                   "No customer data and no telemetry leave this boundary.")

    cols = [
        (40, 186, "SOURCE SYSTEMS", "store", [
            ("ATG / Oracle Commerce",), ("WebSphere / HCL",), ("Shopify · SFCC",),
            ("PIM · ERP · WMS",), ("DAM · CMS",)]),
        (252, 132, "CONNECTORS", "plain", [
            ("adapter contract",), ("~", "ATG"), ("~", "WCS"),
            ("~", "Shopify"), ("~", "SFCC")]),
        (410, 190, "INGESTION", "plain", [
            ("POST /feed/{domain}",), ("monotonic guard",), ("source precedence",),
            ("orphan replay",), ("GET /feed/status",)]),
        (628, 182, "POSTGRES", "store", [
            ("canonical documents",), ("pages · rules · synonyms",),
            ("entitlement tokens",), ("audit_log · append-only",),
            ("query_log · events",)]),
        (838, 152, "ENRICHMENT", "plain", [
            ("e5-small · ONNX",), ("hash-gated",), ("text vectors",),
            ("~", "image vectors")]),
        (1018, 178, "SOLR 10", "store", [
            ("lexical · edismax",), ("dense vector · kNN",), ("facets",),
            ("stemming",), ("blue/green alias",), ("~", "shards · replicas")]),
        (1224, 148, "PIPELINE", "accent", [
            ("10 stages",), ("parse → present",), ("fusion in app",),
            ("rerank opt-in",)]),
        (1400, 132, "SURFACES", "plain", [
            ("Storefront API",), ("workbench · 8",), ("query health",),
            ("~", "recommendations")]),
    ]
    bottoms = {}
    for i, (x, w, title, kind, chips) in enumerate(cols):
        c.text(x + w / 2, 104, title, size=11.5, weight="bold", fill=NAVY,
               anchor="middle", spacing=0.7)
        y = 120
        for chip in chips:
            k = "todo" if chip[0] == "~" else kind
            label = chip[1] if chip[0] == "~" else chip[0]
            y = c.chip(x, y, w, label, kind=k, size=11) + 8
        bottoms[i] = y - 8

    for i in range(len(cols) - 1):
        a = cols[i][0] + cols[i][1]
        c.arrow(a + 5, 220, cols[i + 1][0] - 3, 220, dash=(i == 0),
                color=TODO_LINE if i == 0 else NAVY_MID)

    def cx(i):
        return cols[i][0] + cols[i][1] / 2

    c.curve(cx(3), bottoms[3] + 6, cx(5), bottoms[5] + 6, 400, dash=True,
            label="blue/green reindex — Solr is a disposable projection, rebuilt from "
                  "Postgres and verified before the alias swaps")
    c.curve(cx(3), bottoms[3] + 6, cx(6), bottoms[6] + 6, 470, color=COPPER,
            label="pages, rules and synonyms are read live — a merchandiser's edit "
                  "takes effect on the next search, not the next reindex")

    c.band(40, 528, 1480, 96, "EVERY REQUEST CROSSES THIS LAYER FIRST")
    gov = [
        ("API key → Principal", "no header can change the tenant"),
        ("scopes: search / admin", "admin does not imply search"),
        ("document entitlements", "fq applied during retrieval"),
        ("rate limit per credential", "429 with Retry-After"),
        ("audit, same transaction", "change and record commit together"),
        ("tenant isolation", "tested at route and at store"),
    ]
    gx = 58
    for a, b in gov:
        c.text(gx, 570, a, size=11.5, weight="bold", fill=COPPER)
        c.note(gx, 588, b, fill="#8a6a3a")
        gx += 244
    c.legend(44, 672, [("plain", "shipping"), ("store", "system of record"),
                       ("accent", "the pipeline"), ("todo", "roadmap — not built")])
    return c.save("01-architecture.svg").name


# ========================================================= 2 · Endeca mapping


def endeca_map() -> str:
    c = Canvas(1360, 584)
    c.title(40, 46, "What happens to the Endeca configuration you already own",
            "The migration question is not 'is the engine good'. It is 'what happens to "
            "the twelve years of merchandising my team built'.")

    rows = [
        ("Experience Manager", "Page editor + trigger tree",
         "Postgres · workbench", True),
        ("Dimension hierarchies", "Guided navigation, facets", "Solr facet counts", True),
        ("Cartridges", "Widgets in zones", "Registry-validated JSON", True),
        ("Dynamic pages / triggers", "Page triggers",
         "Depth-before-breadth walk", True),
        ("Boost / bury", "Boost rules, multiplicative",
         "edismax boost function", True),
        ("Pinned records", "Pin effect", "Solr QueryElevationComponent", True),
        ("Redirects", "Redirect effect", "Returned before retrieval", True),
        ("Thesaurus", "Synonyms only", "No broader/narrower yet", False),
        ("Record filters", "Filter rules + entitlements",
         "fq at retrieval", True),
        ("MDEX engine", "Solr 10", "Lucene, not in-memory C++", True),
    ]
    x0, y0, h = 40, 120, 40
    w1, w2, w3 = 320, 330, 372
    c.rect(x0, y0 - 34, w1, 28, fill=NAVY_SOFT, line=None, r=4)
    c.rect(x0 + w1 + 12, y0 - 34, w2, 28, fill=COPPER_FILL, line=None, r=4)
    c.rect(x0 + w1 + w2 + 24, y0 - 34, w3, 28, fill=NAVY_SOFT, line=None, r=4)
    c.text(x0 + 12, y0 - 15, "ENDECA CONCEPT", size=11, weight="bold", fill=SLATE, spacing=0.8)
    c.text(x0 + w1 + 24, y0 - 15, "ANVI EQUIVALENT", size=11, weight="bold",
           fill=COPPER, spacing=0.8)
    c.text(x0 + w1 + w2 + 36, y0 - 15, "HOW IT IS ACTUALLY DONE", size=11, weight="bold",
           fill=SLATE, spacing=0.8)

    for i, (a, b, how, ok) in enumerate(rows):
        y = y0 + i * h
        if i % 2 == 0:
            c.rect(x0, y, w1 + w2 + w3 + 24, h - 6, fill="#FBFBFC", line=None, r=3)
        c.text(x0 + 12, y + 24, a, size=12.5, fill=SLATE)
        c.text(x0 + w1 + 24, y + 24, b, size=12.5, weight="bold",
               fill=NAVY if ok else TODO_INK)
        c.text(x0 + w1 + w2 + 36, y + 24, how, size=11.5, fill=TODO_INK)
        c.text(x0 + w1 + 6, y + 24, "→", size=13, fill=COPPER if ok else TODO_LINE)
        if not ok:
            c.text(x0 + w1 + w2 + 16, y + 24, "◦", size=13, fill=TODO_LINE)

    c.note(40, y0 + len(rows) * h + 26,
           "Every row except the thesaurus is shipping. The point of the table is that a "
           "merchandiser moving across recognises the vocabulary — pages, triggers, "
           "cartridges, boosts, pins — rather than being retrained on someone else's model.")
    return c.save("02-endeca-map.svg").name


# ======================================================== 3 · pipeline swimlane


def pipeline() -> str:
    c = Canvas(1500, 424)
    c.title(36, 44, "One search request, end to end",
            "Ten stages. The ORDER is the design — each stage may only shape what "
            "follows it. Timings are from a real request measured on this build.")

    stages = [
        ("parse", "0.0", "normalise the query", "—", ""),
        ("synonyms", "1.2", "expand query-side", "Postgres",
         "before rules, so rules\nsee the expanded query"),
        ("page", "0.7", "resolve ONE page", "Postgres",
         "widgets feed the plan\nand the layout"),
        ("rules", "0.6", "boost · bury · pin\nredirect · filter", "Postgres",
         "layered ON TOP of\nthe page's plan"),
        ("retrieve", "9.7", "lexical + vector,\nfused by RRF", "Solr",
         "fusion in the app —\nSolr drops sort on rq"),
        ("rerank", "0.0", "cross-encoder,\nopt-in", "model", "pins are never\nreordered"),
        ("navigate", "0.5", "guided navigation", "—", "computed from\nfacet counts"),
        ("attributes", "0.0", "query terms →\nfacet values", "Solr",
         "before the speller:\n'blackish' is a colour"),
        ("spell", "0.0", "did-you-mean", "—", "only on zero results,\notherwise noise"),
        ("present", "0.2", "layout slots", "—", "fixed zone order"),
    ]
    x0, w, gap = 36, 137, 8
    top = 108
    for i, (name, ms, does, reads, why) in enumerate(stages):
        x = x0 + i * (w + gap)
        kind = "accent" if name in ("retrieve", "rerank") else "plain"
        c.box(x, top, w, 52, name, kind=kind, num=i + 1)
        # what it does
        c.rect(x, top + 60, w, 46, fill=NAVY_SOFT, line=RULE, r=5, sw=1)
        for j, ln in enumerate(does.split("\n")):
            c.text(x + w / 2, top + 78 + j * 14, ln, size=10.5, fill=SLATE, anchor="middle")
        # where it reads from
        rk = {"Postgres": "store", "Solr": "store", "model": "accent"}.get(reads, "quiet")
        c.chip(x, top + 114, w, reads, kind=rk, h=24, size=10.5)
        # measured cost
        c.text(x + w / 2, top + 164, f"{ms} ms", size=13, weight="bold",
               fill=COPPER if float(ms) >= 1 else TODO_INK, anchor="middle")
        for j, ln in enumerate(why.split("\n")):
            if ln:
                c.note(x + w / 2, top + 186 + j * 13, ln, anchor="middle", size=9.8)

    c.line(36, top + 232, 1464, top + 232, color=RULE)
    c.text(36, top + 258, "51 ms", size=17, weight="bold", fill=NAVY)
    c.note(96, top + 258, "total round trip for this request, of which retrieval is 9.7 ms. "
                          "Everything else is bookkeeping.")
    c.note(36, top + 286,
           "Reranking reads 0.0 ms here because it is OPT-IN and this request did not ask "
           "for it. On production hardware it takes the request from 112 ms to 266 ms — "
           "the single largest cost in the pipeline, and the single largest quality gain.")
    return c.save("03-pipeline.svg").name


# ========================================================= 4 · resolution walk


def resolution() -> str:
    c = Canvas(1380, 478)
    c.title(36, 44, "Why is THIS page showing?",
            "The walk goes up from the most specific navigation state. Each candidate "
            "gets a verdict, because each verdict implies a different fix.")

    walk = [
        ("category:home>bath>ventilation@", 3, "absent",
         "no page here", "create one", TODO_INK, "·"),
        ("category:home>bath@", 2, "draft",
         "a page exists but was never published", "publish it", COPPER, "·"),
        ("category:home@", 1, "RENDERS",
         "first live page in the walk", "—", NAVY, "✓"),
        ("category:@", 0, "never-reached",
         "the walk stopped above this", "nothing to fix here", TODO_LINE, ""),
    ]
    y = 108
    for path, depth, verdict, why, fix, ink, glyph in walk:
        won = verdict == "RENDERS"
        c.rect(36, y, 1308, 54, fill=NAVY_FILL if won else WHITE,
               line=NAVY if won else RULE, r=6, sw=1.6 if won else 1)
        c.text(52, y + 33, glyph, size=15, weight="bold", fill=ink)
        c.text(76, y + 33, path, size=13.5, weight="bold" if won else "normal",
               fill=NAVY if won else TODO_INK, font="SF Mono,Menlo,monospace")
        c.text(700, y + 33, f"depth {depth}", size=11.5, fill=TODO_INK)
        c.text(790, y + 33, verdict, size=11.5, weight="bold", fill=ink, spacing=0.6)
        c.text(940, y + 33, why, size=11.5, fill=SLATE)
        if fix != "—":
            c.text(1330, y + 33, fix, size=11.5, weight="bold",
                   fill=COPPER if verdict != "never-reached" else TODO_LINE, anchor="end")
        y += 64

    c.band(36, y + 12, 1308, 74, "WHY THIS MATTERS", kind="quiet")
    c.text(52, y + 58,
           "\"Not configured\" and \"configured but unpublished\" are OPPOSITE problems. "
           "One is fixed by creating a page, the other by publishing the one that exists.",
           size=12.5, fill=SLATE)
    c.note(52, y + 78, "Collapsing them into a single \"no page found\" message is the "
                       "confusion this screen exists to remove — and is what every other "
                       "system we looked at does.", size=11)
    return c.save("04-resolution.svg").name


# ======================================================== 5 · ingestion


def ingestion() -> str:
    c = Canvas(1460, 532)
    c.title(36, 44, "Several systems each know part of the truth",
            "No source writes a whole product. Each submits CLAIMS, and precedence "
            "decides who wins a conflict.")

    srcs = [("PIM", "title, copy,\nattributes"), ("ERP", "price, cost,\ntax class"),
            ("WMS", "stock by\nlocation"), ("DAM", "images,\nmedia")]
    for i, (name, what) in enumerate(srcs):
        y = 106 + i * 78
        c.box(36, y, 130, 62, name, what.split("\n"), kind="store")
        c.arrow(172, y + 31, 232, y + 31)

    c.box(238, 106, 190, 296, "", kind="plain")
    c.text(333, 132, "INGESTION", size=12, weight="bold", fill=NAVY, anchor="middle",
           spacing=0.8)
    for j, s in enumerate(["one domain per request", "monotonic guard",
                           "source precedence", "orphan replay"]):
        c.chip(252, 150 + j * 40, 162, s, kind="quiet", h=30, size=10.8)
    c.note(333, 384, "stale replays are dropped,", anchor="middle")
    c.note(333, 396, "and the response says so", anchor="middle")

    c.arrow(434, 254, 494, 254)
    c.box(500, 176, 176, 156, "POSTGRES", ["source of truth", "canonical", "documents"],
          kind="store")
    c.note(588, 350, "everything can be", anchor="middle")
    c.note(588, 362, "rebuilt from here", anchor="middle")

    c.arrow(682, 254, 742, 254, label="hash-gated")
    c.box(748, 200, 150, 108, "ENRICH", ["e5-small ONNX", "384 dimensions"])
    c.note(823, 326, "only text that CHANGED", anchor="middle")
    c.note(823, 338, "is re-embedded", anchor="middle")

    # blue/green
    c.arrow(904, 254, 964, 254)
    c.text(1090, 132, "BLUE / GREEN REINDEX", size=12, weight="bold", fill=COPPER,
           anchor="middle", spacing=0.8)
    steps = [("build", "a NEW collection,\nnot the live one"),
             ("verify", "doc count and\nspot checks"),
             ("swap", "the alias moves,\natomically")]
    for i, (name, what) in enumerate(steps):
        x = 970 + i * 168
        c.box(x, 176, 148, 60, name, kind="accent", num=i + 1)
        for j, ln in enumerate(what.split("\n")):
            c.note(x + 74, 254 + j * 14, ln, anchor="middle")
        if i < 2:
            c.arrow(x + 152, 206, x + 164, 206, color=COPPER)

    c.band(36, 432, 1388, 78, "THE PROPERTY THIS BUYS")
    c.text(56, 476, "A bad build never serves traffic, because the alias only moves after "
                    "verification passes.", size=12.5, fill=SLATE)
    c.note(56, 496, "And because Postgres is the source of truth, a corrupted or lost Solr "
                    "index is a rebuild, not a data-loss incident.", size=11)
    return c.save("05-ingestion.svg").name


# ========================================================= 6 · measured results


def measured() -> str:
    c = Canvas(1400, 588)
    c.title(36, 44, "Measured, not asserted",
            "nDCG@10 over 4,998 real products and 5,482 HUMAN relevance judgements "
            "(Amazon ESCI). Higher is better.")

    bars = [
        ("vector only", 0.492, False,
         "loses to lexical — the opposite of what we\nfirst reported, and we retracted it"),
        ("lexical only", 0.527, False, "the honest baseline"),
        ("fusion · RRF", 0.537, False, "wins because the two branches fail\non DIFFERENT queries"),
        ("fusion + cross-encoder rerank", 0.569, True, "3x the gain fusion earned"),
    ]
    lo, hi = 0.45, 0.60
    x0, w, top, bh, gap = 300, 700, 116, 46, 26
    for i, (name, v, best, note) in enumerate(bars):
        y = top + i * (bh + gap)
        frac = (v - lo) / (hi - lo)
        c.text(x0 - 16, y + 30, name, size=12.5, anchor="end",
               weight="bold" if best else "normal", fill=NAVY if best else SLATE)
        c.rect(x0, y, w, bh, fill=NAVY_SOFT, line=None, r=4)
        c.rect(x0, y, max(w * frac, 4), bh, fill=COPPER if best else NAVY_MID,
               line=None, r=4)
        c.text(x0 + max(w * frac, 4) + 12, y + 30, f"{v:.3f}", size=14,
               weight="bold", fill=COPPER if best else NAVY)
        c.note(x0 + w + 96, y + 20, note.split("\n")[0], size=10.5)
        if "\n" in note:
            c.note(x0 + w + 96, y + 34, note.split("\n")[1], size=10.5)

    axis_y = top + len(bars) * (bh + gap) + 4
    c.line(x0, axis_y, x0 + w, axis_y, color=RULE)
    for t in (0.45, 0.50, 0.55, 0.60):
        px = x0 + w * (t - lo) / (hi - lo)
        c.line(px, axis_y, px, axis_y + 5, color=RULE)
        c.note(px, axis_y + 19, f"{t:.2f}", anchor="middle")

    c.band(36, 452, 1328, 118, "WHAT THIS COSTS, AND WHAT IT DOES NOT PROVE")
    c.text(56, 494, "Reranking takes a request from 112 ms to 266 ms on production hardware "
                    "(4 CPU cores, no GPU). That is why it is opt-in per request.",
           size=12.5, fill=SLATE)
    c.note(56, 516, "Per-configuration latency for lexical-only and vector-only was never "
                    "measured, so this chart deliberately shows quality only — a "
                    "latency axis here would be two real points and two invented ones.",
           size=11)
    c.note(56, 536, "The corpus IS the judged set (4,998 products, 4,998 judged documents), "
                    "so production recall will be lower. These figures rank configurations "
                    "against each other; they are not a production recall claim.", size=11)
    return c.save("06-measured.svg").name


if __name__ == "__main__":
    for fn in (architecture, endeca_map, pipeline, resolution, ingestion, measured):
        print(f"  wrote {fn()}")
