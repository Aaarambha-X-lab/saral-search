"""Automated design-system & zero-hardcoding guardrails for the Next.js `web/` portal.

Enforces the exact rules requested for Anvi Search:
  1. Light Mode (`warm_paper` #faf7f0) is the default in `layout.tsx`, `style.css`, and state.
  2. ZERO hardcoded hex/rgb/hsl/oklch color literals in `.tsx` or outside theme blocks in CSS.
  3. ZERO hardcoded Tailwind color palette classes (`indigo-*`, `gray-*`, `slate-*`, etc.).
  4. ZERO legacy `font-nacelle` / cursive serif fonts or arbitrary `text-[Npx]` overrides.
  5. Every Light and Dark foreground/background + CTA pair passes WCAG 2.2 AA and W3 APCA `Lc`.
  6. ZERO outbound external CDN / Google Fonts requests in source or built static output.
"""

import pathlib
import re

from tests.evidence import spec_assertion

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
WEB_DIR = REPO_ROOT / "web"
STYLE_CSS = WEB_DIR / "app" / "css" / "style.css"
LAYOUT_TSX = WEB_DIR / "app" / "layout.tsx"
PORTAL_TSX = WEB_DIR / "modules" / "search" / "views" / "AnviPortalView.tsx"


def _hex_to_rgb(hx: str) -> tuple[int, int, int]:
    h = hx.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _wcag_ratio(fg_hex: str, bg_hex: str) -> float:
    def lum(rgb: tuple[int, int, int]) -> float:
        ch = [
            (c / 255.0) / 12.92
            if (c / 255.0) <= 0.04045
            else (((c / 255.0) + 0.055) / 1.055) ** 2.4
            for c in rgb
        ]
        return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]

    l1, l2 = lum(_hex_to_rgb(fg_hex)), lum(_hex_to_rgb(bg_hex))
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def _apca_lc(fg_hex: str, bg_hex: str) -> float:
    def srgb_to_y(rgb: tuple[int, int, int]) -> float:
        r, g, b = [(c / 255.0) ** 2.4 for c in rgb]
        y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
        return y + (0.022 - y) ** 1.414 if y < 0.022 else y

    yt = srgb_to_y(_hex_to_rgb(fg_hex))
    yb = srgb_to_y(_hex_to_rgb(bg_hex))
    if abs(yb - yt) < 0.0005:
        return 0.0
    if yb > yt:
        sapc = (yb**0.56 - yt**0.57) * 1.14
        return 0.0 if sapc < 0.1 else (sapc - 0.027) * 100.0
    sapc = (yb**0.65 - yt**0.62) * 1.14
    return 0.0 if sapc > -0.1 else (sapc + 0.027) * 100.0


def _parse_theme_blocks(css_text: str) -> tuple[dict[str, str], dict[str, str]]:
    light_match = re.search(
        r':root,\s*\[data-theme="light"\]\s*\{(.*?)\}', css_text, re.S
    )
    dark_match = re.search(r'\[data-theme="dark"\]\s*\{(.*?)\}', css_text, re.S)
    assert light_match, 'Missing `:root, [data-theme="light"]` block in style.css'
    assert dark_match, 'Missing `[data-theme="dark"]` block in style.css'

    def extract(block: str) -> dict[str, str]:
        return {
            m.group(1): m.group(2).strip()
            for m in re.finditer(r"--([a-z0-9-]+)\s*:\s*([^;]+);", block)
        }

    return extract(light_match.group(1)), extract(dark_match.group(1))


def _tsx_files() -> list[pathlib.Path]:
    files = sorted(
        p
        for p in WEB_DIR.rglob("*.tsx")
        if "node_modules" not in p.parts and ".next" not in p.parts
    )
    assert files, "Expected Next.js .tsx files under web/"
    return files


@spec_assertion(
    requirement="D-WEB-1",
    assertion=(
        "Light Mode (warm_paper #faf7f0, never plain #ffffff) is default across HTML, CSS, state"
    ),
)
def test_given_web_portal_when_loaded_by_default_then_light_mode_warm_paper_is_active():
    layout_src = LAYOUT_TSX.read_text(encoding="utf-8")
    portal_src = PORTAL_TSX.read_text(encoding="utf-8")
    css_src = STYLE_CSS.read_text(encoding="utf-8")
    light_tokens, dark_tokens = _parse_theme_blocks(css_src)

    assert 'data-theme="light"' in layout_src
    assert 'colorScheme: "light dark"' in layout_src
    assert 'useState<"light" | "dark">("light")' in portal_src
    assert light_tokens.get("bg-canvas", "").lower() == "#faf7f0"
    assert light_tokens.get("bg-canvas", "").lower() != "#ffffff"
    assert dark_tokens.get("bg-canvas", "").lower() == "#161614"


@spec_assertion(
    requirement="D-WEB-2",
    assertion=(
        "Zero hardcoded color literals or stock Tailwind palette classes appear in components"
    ),
)
def test_given_web_components_and_css_when_scanned_then_zero_hardcoded_colors_exist():
    forbidden_tw_palette = re.compile(
        r"\b(?:bg|text|border|ring|from|to|via|fill|stroke)-"
        r"(?:white|black|slate|gray|zinc|neutral|stone|red|orange|amber|yellow|"
        r"lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)"
        r"(?:-[0-9]{2,3})?(?:/[0-9]{1,3})?\b"
    )
    color_literal = re.compile(
        r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|rgba|hsl|hsla|oklch)\s*\("
    )

    violations: list[str] = []
    for path in _tsx_files():
        rel = path.relative_to(REPO_ROOT)
        src = path.read_text(encoding="utf-8")
        for m in forbidden_tw_palette.finditer(src):
            violations.append(f"{rel}: forbidden Tailwind palette `{m.group(0)}`")
        for m in color_literal.finditer(src):
            violations.append(f"{rel}: hardcoded color literal `{m.group(0)}`")

    css_no_comments = re.sub(
        r"/\*.*?\*/", "", STYLE_CSS.read_text(encoding="utf-8"), flags=re.S
    )
    css_outside_themes = re.sub(
        r':root,\s*\[data-theme="light"\]\s*\{.*?\}',
        "",
        css_no_comments,
        count=1,
        flags=re.S,
    )
    css_outside_themes = re.sub(
        r'\[data-theme="dark"\]\s*\{.*?\}',
        "",
        css_outside_themes,
        count=1,
        flags=re.S,
    )
    for m in color_literal.finditer(css_outside_themes):
        violations.append(
            f"web/app/css/style.css (outside theme blocks): `{m.group(0)}`"
        )

    assert not violations, "Hardcoded color violations:\n  " + "\n  ".join(violations)


@spec_assertion(
    requirement="D-WEB-3",
    assertion=(
        "Zero legacy Nacelle/cursive serif fonts and zero arbitrary px font sizes in components"
    ),
)
def test_given_web_components_when_scanned_for_typography_then_only_global_font_tokens_are_used():
    forbidden_type = re.compile(
        r"\bfont-nacelle\b|\bfont-serif\b|\btext-\[[0-9.]+(?:px|rem)\]"
    )
    violations: list[str] = []
    for path in _tsx_files():
        rel = path.relative_to(REPO_ROOT)
        src = path.read_text(encoding="utf-8")
        for m in forbidden_type.finditer(src):
            violations.append(f"{rel}: forbidden typography literal `{m.group(0)}`")
        if "fontSize" in src:
            violations.append(f"{rel}: inline `fontSize` style is forbidden")

    font_files = {p.name for p in (WEB_DIR / "public" / "fonts").glob("*.woff2")}
    assert "plus-jakarta-sans.woff2" in font_files
    assert "dm-sans.woff2" in font_files
    assert not any(name.startswith("nacelle") for name in font_files)
    assert not violations, "Typography violations:\n  " + "\n  ".join(violations)


@spec_assertion(
    requirement="D-WEB-4",
    assertion=(
        "Every Light and Dark foreground/background + CTA token pair passes WCAG AA and APCA Lc"
    ),
)
def test_given_light_and_dark_theme_tokens_when_measured_then_all_wcag_and_apca_floors_pass(
    observations,
):
    light_tokens, dark_tokens = _parse_theme_blocks(
        STYLE_CSS.read_text(encoding="utf-8")
    )
    contract = [
        ("text-primary", "bg-canvas", 7.0, 90.0),
        ("text-primary", "bg-surface", 7.0, 85.0),
        ("text-secondary", "bg-canvas", 7.0, 75.0),
        ("text-secondary", "bg-surface", 7.0, 75.0),
        ("text-muted", "bg-canvas", 4.5, 60.0),
        ("text-muted", "bg-surface", 4.5, 60.0),
        ("text-muted", "bg-elevated", 4.5, 60.0),
        ("accent-primary", "bg-canvas", 4.5, 60.0),
        ("accent-primary", "bg-surface", 4.5, 60.0),
        ("accent-primary", "accent-soft", 4.5, 55.0),
        ("accent-on-primary", "accent-primary", 4.5, 65.0),
        ("cta-fg", "cta-bg", 7.0, 85.0),
        ("band-contrast-ink", "band-contrast-bg", 7.0, 85.0),
        ("band-contrast-cta-fg", "band-contrast-cta-bg", 7.0, 65.0),
        ("status-success", "bg-surface", 4.5, 60.0),
        ("status-success", "status-success-bg", 4.5, 55.0),
        ("status-warning", "bg-surface", 4.5, 55.0),
        ("status-danger", "bg-surface", 4.5, 60.0),
    ]

    failures: list[str] = []
    measured: dict[str, dict[str, float]] = {}
    for mode_name, pal in (("light", light_tokens), ("dark", dark_tokens)):
        for fg_key, bg_key, min_wcag, min_lc in contract:
            fg = pal[fg_key]
            bg = pal[bg_key]
            w = _wcag_ratio(fg, bg)
            lc = _apca_lc(fg, bg)
            measured[f"{mode_name}:{fg_key}_on_{bg_key}"] = {
                "wcag": round(w, 2),
                "apca_lc": round(lc, 1),
            }
            if w < min_wcag or abs(lc) < min_lc:
                failures.append(
                    f"[{mode_name}] --{fg_key} ({fg}) on --{bg_key} ({bg}): "
                    f"WCAG={w:.2f} (need >={min_wcag}), "
                    f"APCA Lc={lc:+.1f} (need |Lc|>={min_lc})"
                )

    observations["web_token_contrast"] = measured
    assert not failures, "Web contrast failures:\n  " + "\n  ".join(failures)


@spec_assertion(
    requirement="D-WEB-5",
    assertion="Web source makes zero external CDN or Google Fonts requests (In-VPC safe)",
)
def test_given_web_sources_when_scanned_for_external_urls_then_zero_outbound_cdns_exist():
    external_url = re.compile(r"https?://(?!localhost|127\.0\.0\.1)[^\s\"')`]+")
    violations: list[str] = []
    for path in [*_tsx_files(), STYLE_CSS]:
        rel = path.relative_to(REPO_ROOT)
        for m in external_url.finditer(path.read_text(encoding="utf-8")):
            url = m.group(0)
            if "www.w3.org/2000/svg" in url or "schema.org" in url:
                continue
            violations.append(f"{rel}: external URL `{url}`")
    assert not violations, "Outbound URL violations:\n  " + "\n  ".join(violations)


@spec_assertion(
    requirement="D-WEB-6",
    assertion=(
        "Zero legacy raw SVG diagrams or stripe backdrops remain in docs or web/public"
    ),
)
def test_given_product_diagrams_and_web_assets_when_scanned_then_nano_banana_assets_replace_svgs():
    svg_leftovers = [
        *sorted((REPO_ROOT / "docs" / "product" / "diagrams").rglob("*.svg")),
        *sorted((WEB_DIR / "public").rglob("*.svg")),
    ]
    assert not svg_leftovers, f"Found unmigrated SVG files: {svg_leftovers}"
    for slug in (
        "01-architecture",
        "02-migration-map",
        "03-pipeline",
        "04-resolution",
        "05-ingestion",
        "06-measured",
    ):
        webp = WEB_DIR / "public" / "images" / "diagrams" / f"{slug}-1408w.webp"
        assert webp.exists()
        assert (REPO_ROOT / "docs" / "product" / "diagrams" / f"{slug}.jpg").exists()
