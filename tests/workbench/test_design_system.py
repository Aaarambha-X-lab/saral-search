"""The design system's RULES, as assertions.

No test can tell you a screen looks cheap. But every reason the workbench looked
cheap was a broken RULE, and rules are checkable:

  * a token referenced but never defined renders as nothing, silently
  * a hardcoded hex outside :root is drift, and drift is what made parts of a
    screen disagree with the rest
  * a control with no :focus state is invisible to a keyboard
  * a colour pair below 4.5:1 is unreadable, and NOBODY notices by looking

That last one is not hypothetical. Written first, this file rejected FOUR values
from the design spec that had been asserted as passing: the accent on the page
ground (3.73), white text on the accent button (3.90), the label ink (4.31) and the
disabled ink (2.44). All four were hand-picked and all four were wrong.
"""

import pathlib
import re

import pytest
from tests.evidence import spec_assertion

WORKBENCH = pathlib.Path(__file__).parent.parent.parent / "src" / "csearch" / "workbench"
CSS_SRC = WORKBENCH / "static" / "workbench" / "workbench.css"
CSS_COLLECTED = WORKBENCH / "_static" / "workbench" / "workbench.css"
TEMPLATES = WORKBENCH / "templates" / "workbench"

# The search console is a second UI in a second package, and it is the one an
# actual customer looks at. It is scanned for outbound requests and for the fonts
# it self-hosts; it is NOT scanned for the workbench's token vocabulary, because
# the two files deliberately invert the same palette rather than share a file.
CONSOLE = (
    WORKBENCH.parent / "api" / "static" / "console.html"
)
CONSOLE_FONTS = WORKBENCH.parent / "api" / "static" / "fonts"


# ── contrast ──────────────────────────────────────────────────────────────────


def _luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    channels = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    channels = [
        c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    ]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def tokens() -> dict[str, str]:
    """The `:root` block, parsed. A token added without a value is not a token."""
    text = CSS_SRC.read_text()
    root = re.search(r":root\s*\{(.*?)\}", text, re.S)
    assert root, "workbench.css has no :root block"
    return {
        m.group(1): m.group(2).strip()
        for m in re.finditer(r"--([a-z0-9-]+)\s*:\s*([^;]+);", root.group(1))
    }


# (foreground, background, minimum). 4.5 is AA for body text; 3.0 is AA for
# large text and disabled states; 1.4 is the practical floor for a hairline
# border to be visible at all.
CONTRAST_CONTRACT = [
    ("ink", "paper", 4.5),
    ("ink", "card", 4.5),
    ("ink", "sunk", 4.5),
    ("ink-2", "paper", 4.5),
    ("ink-3", "paper", 4.5),
    ("ink-4", "paper", 3.0),
    ("amber", "paper", 4.5),
    ("amber", "card", 4.5),
    ("amber", "amber-soft", 4.5),
    ("ink", "amber-soft", 4.5),
    ("hit", "paper", 4.5),
    ("warn", "paper", 4.5),
    ("err", "paper", 4.5),
    ("variant", "paper", 4.5),
    ("line-firm", "paper", 1.4),
    ("amber-line", "paper", 1.4),
]


@spec_assertion(
    requirement="D1",
    assertion="every declared token pair meets its WCAG contrast minimum",
)
def test_token_contrast(observations):
    """🔴 The test that caught four wrong values in the spec itself.

    A colour pair below 4.5:1 is unreadable and nobody notices by looking, because
    the person choosing it already knows what it says.
    """
    t = tokens()
    measured, failures = {}, []
    for fg, bg, minimum in CONTRAST_CONTRACT:
        if fg not in t or bg not in t:
            failures.append(f"{fg}/{bg}: token not defined")
            continue
        ratio = contrast(t[fg], t[bg])
        measured[f"{fg}_on_{bg}"] = round(ratio, 2)
        if ratio < minimum:
            failures.append(
                f"--{fg} ({t[fg]}) on --{bg} ({t[bg]}) is {ratio:.2f}, needs {minimum}"
            )
    observations["ratios"] = measured
    assert not failures, "contrast failures:\n  " + "\n  ".join(failures)


@spec_assertion(
    requirement="D1",
    assertion="white text on the accent button is readable",
)
def test_white_on_accent_button():
    """The accent is used as a BUTTON GROUND with white text, which is a different
    pair from the accent as text. Asserting only the first passes while the button
    is unreadable -- which is exactly what the spec originally did."""
    t = tokens()
    ratio = contrast("#ffffff", t["amber"])
    assert ratio >= 4.5, f"white on --amber ({t['amber']}) is {ratio:.2f}, needs 4.5"


@spec_assertion(
    requirement="D1", assertion="the contrast helper agrees with a known value"
)
def test_the_contrast_maths_is_right():
    """A guard on the guard. If contrast() were wrong every assertion above would be
    meaningless -- and they would all still pass."""
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0, abs=0.01)
    assert contrast("#ffffff", "#ffffff") == pytest.approx(1.0, abs=0.01)


# ── the token system is actually used ─────────────────────────────────────────


@spec_assertion(
    requirement="D2", assertion="every token referenced is defined in :root"
)
def test_no_undefined_tokens(observations):
    """`var(--typo)` renders as NOTHING and reports nothing. A missing token is an
    invisible element, not an error."""
    defined = set(tokens())
    used: dict[str, str] = {}
    # 🔴 TEMPLATES TOO. `var(--miss)` lived on in timeline.html for a whole phase
    # after the token was renamed, rendering the schedule bars with no background,
    # because this scan only read the stylesheet.
    for path in [CSS_SRC, *TEMPLATES.glob("*.html")]:
        for name in re.findall(r"var\(\s*--([a-z0-9-]+)", path.read_text()):
            used.setdefault(name, path.name)
    observations["defined"] = sorted(defined)
    undefined = {n: where for n, where in used.items() if n not in defined}
    assert not undefined, f"referenced but never defined: {undefined}"


@spec_assertion(
    requirement="D2", assertion="no hardcoded colour outside :root"
)
def test_colours_come_from_tokens(observations):
    """Drift is what made parts of a screen disagree with the rest. A hex literal in
    a rule is a colour nobody can change in one place."""
    text = CSS_SRC.read_text()
    body = re.sub(r":root\s*\{.*?\}", "", text, flags=re.S)
    strays = re.findall(r"#[0-9a-fA-F]{3,8}\b", body)
    # A data-URI SVG (the select chevron) legitimately carries a colour.
    strays = [s for s in strays if "svg" not in body[: body.find(s)][-80:].lower()]
    observations["strays"] = strays
    assert not strays, f"hardcoded colours outside :root: {sorted(set(strays))}"


@spec_assertion(
    requirement="D2", assertion="every token defined is actually used"
)
def test_no_dead_tokens(observations):
    """A token nobody references is a decision nobody took."""
    text = CSS_SRC.read_text()
    used = set(re.findall(r"var\(\s*--([a-z0-9-]+)", text))
    dead = sorted(set(tokens()) - used)
    observations["dead"] = dead
    assert not dead, f"declared but never used: {dead}"


# ── keyboard and motion ───────────────────────────────────────────────────────


@spec_assertion(
    requirement="D3", assertion="every interactive control has a visible focus state"
)
def test_focus_states_exist(observations):
    """The string ':focus' appeared ZERO times in the original 138-line file. A
    control with no focus ring is invisible to anyone not using a mouse."""
    text = CSS_SRC.read_text()
    needed = ["input:focus", "select:focus", "textarea:focus"]
    missing = [sel for sel in needed if sel not in text]
    has_button_focus = "button:focus-visible" in text or "button:focus" in text
    if not has_button_focus:
        missing.append("button:focus-visible")
    observations["found"] = [sel for sel in needed if sel in text]
    assert not missing, f"no focus state for: {missing}"


@spec_assertion(
    requirement="D3", assertion="the focus ring uses the accent, not the browser default"
)
def test_focus_ring_is_the_accent():
    text = CSS_SRC.read_text()
    # tokens() keys carry no `--` prefix. Asserting "--focus" here failed against a
    # file that defines it perfectly well -- a test bug, caught by the test failing
    # for a reason that did not match the code.
    assert "focus" in tokens(), "no --focus token"
    assert "box-shadow: var(--focus)" in text or "box-shadow:var(--focus)" in text


@spec_assertion(
    requirement="D3", assertion="motion is disabled under prefers-reduced-motion"
)
def test_reduced_motion_is_honoured():
    """A merchandiser using this screen all day is exactly the person the preference
    exists for."""
    assert "prefers-reduced-motion" in CSS_SRC.read_text()


# ── deployment properties ─────────────────────────────────────────────────────


@spec_assertion(
    requirement="D4", assertion="no stylesheet or template fetches from another origin"
)
def test_no_outbound_requests(observations):
    """🔴 Anvi runs INSIDE the customer's infrastructure and its positioning is that
    no data leaves. A font CDN is an outbound request on every page load and a finding
    in any security review.

    🔴 This test used to scan the workbench ONLY, and said so in its own docstring:
    "the console currently @imports from fonts.googleapis.com; the workbench must
    not." So the rule was enforced on the ADMIN screen and waived on the
    CUSTOMER-FACING one -- the wrong way round, if either. Measured on VPS3
    2026-08-18: the console made three requests to fonts.gstatic.com and all three
    FAILED, so it had been rendering in fallback faces with nothing reporting it.
    An exemption a test carries in its own docstring is not a known issue; it is a
    hole with a comment next to it. CONSOLE is now in the scan.
    """
    offenders = []
    for path in [CSS_SRC, CONSOLE, *TEMPLATES.glob("*.html")]:
        text = path.read_text()
        # A data-URI is inlined, so nothing in it is fetched -- and an SVG inside
        # one legitimately carries xmlns='http://www.w3.org/2000/svg', which is an
        # XML NAMESPACE IDENTIFIER, not an address. Strip data-URIs before scanning
        # rather than exempting the namespace by name: the rule is "no request
        # leaves the origin", and a data-URI makes no request at all.
        scannable = re.sub(r"url\(\s*[\"']?data:[^)]*\)", "", text)
        for match in re.findall(r"https?://[^\s\"')]+", scannable):
            offenders.append(f"{path.name}: {match}")
    observations["scanned"] = len(list(TEMPLATES.glob("*.html"))) + 1
    assert not offenders, "outbound requests:\n  " + "\n  ".join(offenders)


@spec_assertion(
    requirement="D5", assertion="the two stylesheet copies do not drift"
)
def test_static_and_collected_css_agree():
    """There are TWO copies: static/ is the source, _static/ is the collectstatic
    output. Editing the collected one works until the next collectstatic silently
    reverts it."""
    assert CSS_COLLECTED.exists(), "collected stylesheet missing; run collectstatic"
    assert CSS_SRC.read_text() == CSS_COLLECTED.read_text(), (
        "static/ and _static/ have drifted. Edit static/, then run collectstatic -- "
        "never the reverse."
    )


# ── templates ─────────────────────────────────────────────────────────────────


@spec_assertion(
    requirement="D6", assertion="templates carry no inline style attributes"
)
def test_no_inline_styles(observations):
    """74 inline style attributes across 8 templates bypassed the token system, and
    that is why parts of a screen drifted from the rest. A class named for its
    MEANING is reviewable; a style attribute is not."""
    offenders = {}
    passthrough = {}
    for path in sorted(TEMPLATES.glob("*.html")):
        for attr in re.findall(r'style="([^"]*)"', path.read_text()):
            # A style attribute carrying ONLY custom properties is passing DATA --
            # a tree row's depth, a timeline bar's start -- and the RULE that uses
            # it still lives in the stylesheet. That is the one shape allowed,
            # because a per-row value cannot be a static class.
            if all(d.strip().startswith("--") for d in attr.split(";") if d.strip()):
                passthrough.setdefault(path.name, []).append(attr)
            else:
                offenders.setdefault(path.name, []).append(attr)
    observations["data_passthrough"] = passthrough
    observations["offenders"] = offenders
    assert not offenders, (
        "inline STYLING remains (custom properties are fine, these are not):\n  "
        + "\n  ".join(f"{k}: {v}" for k, v in offenders.items())
    )


@spec_assertion(
    requirement="D6", assertion="the inline-style scan can actually see the templates"
)
def test_the_template_scan_is_not_vacuous():
    """If TEMPLATES pointed at nothing, the test above would pass over an empty
    glob -- trap #9."""
    found = list(TEMPLATES.glob("*.html"))
    assert len(found) >= 9, f"only {len(found)} templates found at {TEMPLATES}"


@spec_assertion(
    requirement="D7",
    assertion="font families are declared ONCE as tokens, never repeated in rules",
)
def test_fonts_come_from_tokens(observations):
    """A family name repeated in a rule is the same drift a hardcoded hex is.

    Before this test, 'DM Mono' appeared in eight separate rules and
    'Instrument Serif' in three -- so changing the mono face meant eight edits and
    any one of them could be missed. @font-face legitimately names the family
    (that IS the declaration) and is exempt; everything else must use
    var(--font-sans|serif|mono).
    """
    text = CSS_SRC.read_text()
    body = re.sub(r"@font-face\s*\{.*?\}", "", text, flags=re.S)
    body = re.sub(r":root\s*\{.*?\}", "", body, flags=re.S)
    quoted = re.findall(r"font(?:-family)?\s*:[^;]*'([^']+)'", body)
    observations["strays"] = quoted
    assert not quoted, (
        f"font families named outside :root: {sorted(set(quoted))}. "
        "Use var(--font-sans), var(--font-serif) or var(--font-mono)."
    )


@spec_assertion(
    requirement="D7", assertion="the three type tokens exist and are used"
)
def test_type_tokens_exist(observations):
    t = tokens()
    text = CSS_SRC.read_text()
    missing = [n for n in ("font-sans", "font-serif", "font-mono") if n not in t]
    assert not missing, f"type tokens missing: {missing}"
    unused = [n for n in ("font-sans", "font-serif", "font-mono")
              if f"var(--{n})" not in text]
    observations["declared"] = {n: t[n] for n in t if n.startswith("font-")}
    assert not unused, f"type tokens declared but never used: {unused}"


@spec_assertion(
    requirement="D8",
    assertion="a colour inside a data-URI equals a declared token value",
)
def test_data_uri_colours_match_a_token(observations):
    """A data-URI SVG cannot use var(), so the select chevron's colour must be
    written literally. Exempting it would leave a free-floating hex nobody can
    change in one place, so instead it is asserted EQUAL to a token: change the
    token and this fails until the URI follows.
    """
    text = CSS_SRC.read_text()
    values = {v.lower() for v in tokens().values()}
    # %23 is '#' url-encoded, which is how a hex reaches a data-URI.
    found = [f"#{m}" for m in re.findall(r"%23([0-9a-fA-F]{6})", text)]
    observations["data_uri_colours"] = found
    strays = [c for c in found if c.lower() not in values]
    assert not strays, (
        f"data-URI colours matching no token: {strays}. "
        f"Declared token values: {sorted(values)}"
    )


@spec_assertion(
    requirement="D8", assertion="the select renders our chevron, not the OS arrow"
)
def test_select_is_restyled():
    text = CSS_SRC.read_text()
    assert "appearance: none" in text, "select still uses the OS arrow"
    assert "background-image" in text, "no chevron supplied to replace it"


@spec_assertion(
    requirement="D8", assertion="date inputs use the mono face for their digits"
)
def test_date_inputs_use_mono():
    """⚠️ The `mm/dd/yyyy` placeholder itself is drawn by the OS and CANNOT be
    restyled or replaced in CSS. Monospaced digits and a toned-down picker icon are
    the whole available fix; anything further needs a JS date component."""
    text = CSS_SRC.read_text()
    assert 'input[type="date"]' in text
    assert "calendar-picker-indicator" in text


@spec_assertion(
    requirement="D5",
    assertion="every font the console names is actually on disk and served",
)
def test_console_selfhosted_fonts_resolve(observations):
    """A missing webfont does not raise -- the browser falls back and the page
    still looks plausible to whoever chose the font. That is precisely how the
    fonts.gstatic.com requests went unnoticed on VPS3: they 404'd for months and
    the console kept rendering.

    So assert the two halves that must agree: every url() in an @font-face
    points at a file that exists, and the file is a real woff2 rather than an
    HTML error page saved with the right extension.
    """
    text = CONSOLE.read_text()
    refs = re.findall(r'url\("(/static/fonts/[^"]+)"\)', text)
    assert refs, "console declares no self-hosted fonts"

    missing, not_woff2 = [], []
    for ref in refs:
        path = CONSOLE_FONTS / pathlib.Path(ref).name
        if not path.exists():
            missing.append(ref)
            continue
        # woff2 files begin with the signature 'wOF2'. A saved error page does not.
        if path.read_bytes()[:4] != b"wOF2":
            not_woff2.append(ref)

    observations["declared"] = len(refs)
    observations["families"] = sorted(set(re.findall(r'font-family:"([^"]+)"', text)))
    assert not missing, f"console names fonts that are not on disk: {missing}"
    assert not not_woff2, f"not valid woff2: {not_woff2}"


@spec_assertion(
    requirement="D5", assertion="the console names no font family outside @font-face"
)
def test_console_font_families_come_from_font_face():
    """Same rule as the workbench: a repeated family name is the same drift as a
    repeated hex. @font-face is the one place a literal family may be written.

    The console is a single self-contained file with no :root font tokens, so the
    check here is weaker than the workbench's by necessity -- it asserts that every
    family named anywhere is one the file also @font-face's, i.e. nothing is being
    requested that is not self-hosted.
    """
    text = CONSOLE.read_text()
    declared = set(
        re.findall(r'@font-face\{font-family:"([^"]+)"', text.replace("\n", ""))
    )
    used = set(re.findall(r'font-family:\s*"([^"]+)"', text)) | set(
        re.findall(r'font:\s*\d+\s+[\d.]+px(?:/[\d.]+)?\s+"([^"]+)"', text)
    )
    assert used <= declared, (
        f"console uses families it does not self-host: {sorted(used - declared)}"
    )
