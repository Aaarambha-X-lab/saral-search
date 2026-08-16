"""Shared drawing primitives for the Anvi product-document diagrams.

Fourteen diagrams drawn by fourteen independent scripts drift: the same concept
picks up a different colour, a roadmap item stops being dashed, box heights stop
matching. So the palette and the primitives live HERE and every diagram composes
them.

Palette: navy + copper on warm paper. Navy carries structure, copper carries
emphasis and nothing else, dashed grey always means "not built".

Coordinates are plain SVG user units. Each diagram picks a viewBox; the PDF
scales it to the page, so what matters is the ASPECT RATIO, not the absolute
numbers.
"""

from __future__ import annotations

import html
from pathlib import Path

DIAGRAMS = Path(__file__).resolve().parents[1] / "docs" / "product" / "diagrams"

# ---------------------------------------------------------------- palette
NAVY = "#12294A"
NAVY_MID = "#2A4A7A"
NAVY_FILL = "#E8EDF5"
NAVY_SOFT = "#F2F5FA"
COPPER = "#B5651D"
COPPER_FILL = "#FBF0E4"
PAPER = "#F7F5F1"
SLATE = "#4A5568"
GREY = "#8A94A0"
RULE = "#C9D2DE"
WHITE = "#FFFFFF"

# "Not built" is one visual idea, used identically everywhere.
TODO_LINE = "#B3BCC8"
TODO_FILL = "#F4F5F7"
TODO_INK = "#939DA9"

SANS = "Helvetica Neue,Helvetica,Arial,sans-serif"
MONO = "SF Mono,Menlo,Consolas,monospace"


class Canvas:
    """Accumulates SVG fragments, then writes the file."""

    def __init__(self, w: int, h: int, *, bg: str = WHITE):
        self.w, self.h = w, h
        self.parts: list[str] = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
            f'width="{w}" height="{h}">',
            '<defs>'
            f'<marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
            f'markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{NAVY_MID}"/></marker>'
            f'<marker id="arc" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
            f'markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{COPPER}"/></marker>'
            f'<marker id="art" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
            f'markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M 0 0 L 10 5 L 0 10 z" fill="{TODO_LINE}"/></marker>'
            '</defs>',
            f'<rect width="{w}" height="{h}" fill="{bg}"/>',
        ]

    # -------------------------------------------------------- primitives
    def raw(self, s: str) -> None:
        self.parts.append(s)

    def rect(self, x, y, w, h, *, fill=WHITE, line=NAVY, r=6, dash=False, sw=1.4):
        d = ' stroke-dasharray="6 4"' if dash else ""
        st = f' stroke="{line}" stroke-width="{sw}"' if line else ""
        self.raw(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"{st}{d}/>')

    def text(self, x, y, s, *, size=13, fill=NAVY, weight="normal", anchor="start",
             font=SANS, spacing=0, italic=False):
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        it = ' font-style="italic"' if italic else ""
        self.raw(
            f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{ls}{it}>'
            f"{html.escape(s, quote=False)}</text>"
        )

    def line(self, x1, y1, x2, y2, *, color=RULE, sw=1.2, dash=False):
        d = ' stroke-dasharray="5 4"' if dash else ""
        self.raw(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" '
                 f'stroke-width="{sw}"{d}/>')

    def arrow(self, x1, y1, x2, y2, *, color=NAVY_MID, dash=False, sw=1.6, label=None,
              label_side="above"):
        m = {NAVY_MID: "ar", COPPER: "arc", TODO_LINE: "art"}.get(color, "ar")
        d = ' stroke-dasharray="5 4"' if dash else ""
        self.raw(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" '
                 f'stroke-width="{sw}"{d} marker-end="url(#{m})"/>')
        if label:
            dy = -7 if label_side == "above" else 15
            self.text((x1 + x2) / 2, (y1 + y2) / 2 + dy, label, size=10.5,
                      fill=TODO_INK, anchor="middle")

    def curve(self, x1, y1, x2, y2, dip, *, color=NAVY_MID, dash=False, label=None):
        m = {NAVY_MID: "ar", COPPER: "arc", TODO_LINE: "art"}.get(color, "ar")
        d = ' stroke-dasharray="5 4"' if dash else ""
        self.raw(f'<path d="M {x1} {y1} C {x1} {dip}, {x2} {dip}, {x2} {y2}" fill="none" '
                 f'stroke="{color}" stroke-width="1.6"{d} marker-end="url(#{m})"/>')
        if label:
            self.text((x1 + x2) / 2, dip + 17, label, size=10.5, fill=TODO_INK, anchor="middle")

    # -------------------------------------------------------- composites
    def title(self, x, y, main, sub=None):
        self.text(x, y, main, size=15, weight="bold", fill=NAVY, spacing=0.4)
        if sub:
            self.text(x, y + 19, sub, size=11.5, fill=SLATE)

    def box(self, x, y, w, h, title, lines=(), *, kind="plain", num=None):
        """kind: plain | store | accent | todo"""
        fill, line, ink = WHITE, NAVY, NAVY
        dash = False
        if kind == "store":
            fill, line = NAVY_FILL, NAVY
        elif kind == "accent":
            fill, line, ink = COPPER_FILL, COPPER, COPPER
        elif kind == "todo":
            fill, line, ink, dash = TODO_FILL, TODO_LINE, TODO_INK, True
        self.rect(x, y, w, h, fill=fill, line=line, dash=dash)
        ty = y + (20 if lines else h / 2 + 4.5)
        if num is not None:
            self.rect(x + 9, y + 9, 19, 19, fill=ink, line=None, r=9.5)
            self.text(x + 18.5, y + 22.5, str(num), size=11.5, weight="bold",
                      fill=WHITE, anchor="middle")
            self.text(x + 36, ty, title, size=12.5, weight="bold", fill=ink)
        else:
            self.text(x + w / 2, ty, title, size=12.5, weight="bold", fill=ink,
                      anchor="middle")
        for i, ln in enumerate(lines):
            self.text(x + w / 2, y + 38 + i * 15, ln, size=11, fill=SLATE, anchor="middle")

    def chip(self, x, y, w, s, *, h=27, kind="plain", size=11.5):
        fill, line, ink = WHITE, NAVY_MID, NAVY
        dash = False
        if kind == "store":
            fill, line = NAVY_FILL, NAVY_MID
        elif kind == "accent":
            fill, line, ink = COPPER_FILL, COPPER, COPPER
        elif kind == "todo":
            fill, line, ink, dash = TODO_FILL, TODO_LINE, TODO_INK, True
        elif kind == "quiet":
            fill, line, ink = NAVY_SOFT, RULE, SLATE
        self.rect(x, y, w, h, fill=fill, line=line, dash=dash, r=5, sw=1.2)
        self.text(x + w / 2, y + h / 2 + 4, s, size=size, fill=ink, anchor="middle")
        return y + h

    def band(self, x, y, w, h, label, *, kind="accent"):
        fill, line, ink = (COPPER_FILL, COPPER, COPPER) if kind == "accent" \
            else (NAVY_SOFT, RULE, SLATE)
        self.rect(x, y, w, h, fill=fill, line=line, r=8)
        self.text(x + 16, y + 20, label, size=11.5, weight="bold", fill=ink, spacing=0.8)

    def note(self, x, y, s, *, anchor="start", size=10.5, fill=TODO_INK, italic=False):
        self.text(x, y, s, size=size, fill=fill, anchor=anchor, italic=italic)

    def legend(self, x, y, items):
        """items: list of (kind, label)."""
        for kind, label in items:
            fill, line, dash = WHITE, NAVY, False
            if kind == "store":
                fill = NAVY_FILL
            elif kind == "accent":
                fill, line = COPPER_FILL, COPPER
            elif kind == "todo":
                fill, line, dash = TODO_FILL, TODO_LINE, True
            self.rect(x, y - 10, 15, 11, fill=fill, line=line, dash=dash, r=2.5, sw=1.1)
            self.text(x + 22, y, label, size=10.5, fill=TODO_INK)
            x += 26 + len(label) * 5.6

    def save(self, name: str) -> Path:
        self.raw("</svg>")
        DIAGRAMS.mkdir(parents=True, exist_ok=True)
        p = DIAGRAMS / name
        p.write_text("\n".join(self.parts))
        return p
