"""Build the Anvi product document: landscape, visual-first, one page per spread.

    uv run python tools/gen_diagrams.py     # diagrams first
    uv run python tools/build_pdf.py

The source is split on `%%PAGE class=...` markers and every chunk becomes exactly
one printed page with a fixed height. That constraint is the point: a page that
overflows silently reflows every page after it and breaks the pairing of each
visual with its own prose. Here it is caught -- the builder reports any page whose
content exceeds the box.

Chrome rather than WeasyPrint because the diagrams are SVG and Chrome's SVG
support is what they were drawn against.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs" / "product" / "anvi.md"
OUT = ROOT / "docs" / "product" / "Anvi.pdf"
BUILD = ROOT / "docs" / "product" / ".build.html"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

NAVY, COPPER, SLATE, GREY = "#12294A", "#B5651D", "#4A5568", "#8A94A0"
RULE, SOFT, PAPER = "#D5DCE6", "#F2F5FA", "#F7F5F1"

CSS = f"""
@page {{ size: A4 landscape; margin: 11mm 13mm; }}
@page cover {{ margin: 0; }}

html {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
body {{
  margin: 0; color: {NAVY};
  font: 10pt/1.52 "Charter","Georgia","Iowan Old Style",serif;
}}
h1,h2,h3,.ui,.cap,table,.formula {{ font-family: "Helvetica Neue",Helvetica,Arial,sans-serif; }}

/* Every chunk is exactly one page, with a fixed box. Overflow is a build error,
   not a silent reflow. */
.page {{ height: 186mm; box-sizing: border-box; break-after: page; overflow: hidden;
         position: relative; }}
.page:last-child {{ break-after: auto; }}

h2 {{ font-size: 15.5pt; font-weight: 600; color: {NAVY}; margin: 0 0 3.5mm 0;
      padding-bottom: 2mm; border-bottom: 1.6pt solid {COPPER}; letter-spacing: -0.2pt; }}
h3 {{ font-size: 10.5pt; font-weight: 700; color: {COPPER}; margin: 0 0 2mm 0;
      letter-spacing: 0.3pt; text-transform: uppercase; }}
p {{ margin: 0 0 2.6mm 0; }}
strong {{ color: {NAVY}; font-weight: 700; }}
em {{ color: {SLATE}; }}
code {{ font: 0.88em "SF Mono",Menlo,monospace; background: {SOFT};
        padding: 0.2mm 1mm; border-radius: 0.8mm; color: {NAVY}; }}

/* visuals ---------------------------------------------------------------- */
.v {{ text-align: center; margin: 0 0 4mm 0; }}
.v img {{ width: 100%; height: auto; max-height: 94mm; object-fit: contain; }}
.v.short img {{ max-height: 80mm; }}
.v.big img {{ max-height: 148mm; border: 0.6pt solid {RULE}; border-radius: 1.6mm; }}
.grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 7mm; }}
.grid2 img {{ width: 100%; border: 0.6pt solid {RULE}; border-radius: 1.6mm; }}
.cap {{ font-size: 8.2pt; line-height: 1.42; color: {SLATE}; margin-top: 2.5mm;
        text-align: left; }}
.cap b {{ color: {NAVY}; }}

/* prose columns ---------------------------------------------------------- */
.cols  {{ column-count: 2; column-gap: 9mm; line-height: 1.46; column-rule: 0.5pt solid {RULE}; }}
.cols3 {{ column-count: 3; column-gap: 8mm; column-rule: 0.5pt solid {RULE};
          font-size: 8.6pt; line-height: 1.46; }}
.cols3 ul {{ margin: 0 0 3mm 0; padding-left: 4mm; }}
.cols3 li {{ margin-bottom: 0.9mm; }}
.cols p, .cols3 p {{ break-inside: avoid-column; }}

blockquote {{ margin: 3mm 0; padding: 2.6mm 3.4mm; background: #FBF0E4;
              border-left: 2.6pt solid {COPPER}; color: #5D3A06;
              break-inside: avoid-column; font-size: 0.96em; }}
blockquote h3 {{ color: {COPPER}; margin-bottom: 1.5mm; }}
blockquote p:last-child {{ margin-bottom: 0; }}

.formula {{ background: {SOFT}; border: 0.5pt solid {RULE}; border-radius: 1.4mm;
            padding: 2.4mm 3mm; margin: 0 0 3mm 0; text-align: center;
            font-size: 10pt; color: {NAVY}; break-inside: avoid-column; }}

/* cover ------------------------------------------------------------------ */
.cover {{ page: cover; height: 210mm; box-sizing: border-box; break-after: page;
          padding: 52mm 0 0 34mm; background: {PAPER};
          border-left: 11mm solid {NAVY}; position: relative; }}
.cover .mark {{ font-size: 68pt; font-weight: 700; letter-spacing: -2pt;
                color: {NAVY}; line-height: 1; }}
.cover .deva {{ font-size: 20pt; color: {COPPER}; margin-top: 4mm; letter-spacing: 1.5pt; }}
.cover .rule {{ width: 40mm; height: 3pt; background: {COPPER}; margin: 12mm 0; }}
.cover .sub {{ font-size: 17pt; line-height: 1.4; color: {SLATE}; max-width: 150mm;
               font-weight: 300; }}
.cover .meta {{ position: absolute; bottom: 26mm; font-size: 9.5pt; color: {GREY}; }}
.cover .flag {{ position: absolute; right: 30mm; top: 52mm; width: 76mm;
                font-size: 8.6pt; line-height: 1.5; color: {SLATE};
                border-left: 2.4pt solid {COPPER}; padding-left: 5mm; }}

/* running foot ----------------------------------------------------------- */
.foot {{ position: absolute; bottom: 0; left: 0; right: 0; font-size: 7.4pt;
         color: {GREY}; font-family: "Helvetica Neue",Helvetica,Arial,sans-serif;
         border-top: 0.5pt solid {RULE}; padding-top: 1.6mm;
         display: flex; justify-content: space-between; }}
"""

COVER = """<section class="cover">
  <div class="mark">Anvi</div>
  <div class="deva">&#2309;&#2344;&#2381;&#2357;&#2375;&#2359;&#2339;</div>
  <div class="rule"></div>
  <div class="sub">Commerce search for teams migrating off Endeca,
     ATG and WebSphere Commerce.</div>
  <div class="flag"><b>Every capability in this document is marked shipping or
     roadmap, and every number was measured rather than estimated.</b><br><br>
     Where something does not work, it says so and says why. In a search
     migration the expensive failure is not a missing feature &mdash; it is a
     feature that appeared to work in a demonstration and did not survive the
     customer&rsquo;s own data.</div>
  <div class="meta">Product overview &middot; Version 2.0 &middot; August 2026</div>
</section>"""


def build_html(text: str) -> tuple[str, int]:
    md = MarkdownIt("commonmark").enable(["table", "strikethrough"])
    chunks = [c for c in re.split(r"^%%PAGE\s*", text, flags=re.M) if c.strip()]
    pages = []
    for chunk in chunks:
        m = re.match(r"class=(\S+)\s*\n", chunk)
        cls = m.group(1) if m else "split"
        body = chunk[m.end():] if m else chunk
        title = (re.search(r"^##\s+(.+)$", body, flags=re.M) or [None, ""])[1]
        foot = (f'<div class="foot"><span>Anvi &mdash; commerce search</span>'
                f'<span>{title}</span></div>')
        pages.append(f'<section class="page {cls}">{md.render(body)}{foot}</section>')
    # A page whose content exceeds the fixed box does NOT produce an extra
    # printed page -- overflow:hidden simply cuts the tail off, mid-sentence,
    # and the PDF still has the expected page count. So measure it in the
    # browser and report it through the title, which --dump-dom gives us.
    probe = """<script>window.addEventListener('load',function(){
      var bad=[];document.querySelectorAll('.page').forEach(function(p,i){
        if(p.scrollHeight>p.clientHeight+2)
          bad.push((i+1)+' ("'+(p.querySelector('h2')||{textContent:'?'}).textContent
                   +'") overflows by '+(p.scrollHeight-p.clientHeight)+'px');});
      document.title=bad.length?'OVERFLOW|'+bad.join('|'):'FITS';});</script>"""
    html = (f"<!doctype html><html><head><meta charset='utf-8'>"
            f"<title>Anvi</title><style>{CSS}</style>{probe}</head>"
            f"<body>{COVER}{''.join(pages)}</body></html>")
    return html, len(pages)


def check_overflow() -> list[str]:
    """Ask a real browser whether any page's content was cut off."""
    dom = subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--virtual-time-budget=4000",
         "--dump-dom", BUILD.as_uri()],
        capture_output=True, text=True, check=False,
    ).stdout
    m = re.search(r"<title>(.*?)</title>", dom, flags=re.S)
    if not m:
        return ["could not read the probe result"]
    return [] if m.group(1).strip() == "FITS" else m.group(1).split("|")[1:]


def main() -> int:
    html, n = build_html(SRC.read_text())
    BUILD.write_text(html)
    clipped = check_overflow()
    subprocess.run(
        [CHROME, "--headless", "--disable-gpu", "--no-pdf-header-footer",
         f"--print-to-pdf={OUT}", BUILD.as_uri()],
        check=True, capture_output=True,
    )
    if not OUT.exists():
        sys.exit("Chrome reported success but wrote no PDF")

    raw = OUT.read_bytes()
    boxes = {(round(float(a)), round(float(b)))
             for a, b in re.findall(rb"MediaBox\s*\[\s*0\s+0\s+([\d.]+)\s+([\d.]+)", raw)}
    got = len(re.findall(rb"/Type\s*/Page[^s]", raw))
    print(f"wrote {OUT.relative_to(ROOT)}  ({len(raw):,} bytes)")
    print(f"  content pages authored : {n}  (+1 cover = {n + 1} expected)")
    print(f"  pages in the PDF       : {got}")
    print(f"  page sizes (pt)        : {sorted(boxes)}")
    # A page that overflows its fixed box does not error -- it produces an EXTRA
    # printed page, and the visual/prose pairing silently comes apart.
    ok = True
    if got != n + 1:
        print(f"  🔴 {got - (n + 1)} page(s) more than authored")
        ok = False
    if clipped:
        print(f"  🔴 CONTENT CLIPPED on {len(clipped)} page(s):")
        for c in clipped:
            print(f"       page {c}")
        ok = False
    if ok:
        print("  ✅ every authored page fits, and nothing is clipped")
        BUILD.unlink()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
