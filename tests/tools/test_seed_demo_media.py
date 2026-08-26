"""The demo price and tile generators.

Pure functions, so they are cheap to pin -- and worth pinning because the whole
point of them is that a demo does not look like test data. A $900 pocket
notebook makes every other number on the screen suspect.

🔴 Everything they produce is INVENTED. The ESCI parquet carries no price and no
image column -- verified against its schema. These exist so a demo can show a
grid; they must never be mistaken for measured data, which is why the fragments
they feed are tagged `source_id=demo-media`.
"""

import base64
import importlib.util
import pathlib

SPEC = importlib.util.spec_from_file_location(
    "seed_demo_media",
    pathlib.Path(__file__).parent.parent.parent / "ops" / "bin" / "seed-demo-media.py",
)
seed = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(seed)


# ── prices ────────────────────────────────────────────────────────────────────


def test_a_price_is_STABLE_for_the_same_product():
    """A rerun must not reprice the catalogue. Otherwise a screenshot taken last
    week disagrees with the demo being given today, and the first question is
    'why did the price change'."""
    assert seed.price_for("B01", "Celestial Journal") == seed.price_for(
        "B01", "Celestial Journal"
    )


def test_different_products_get_different_prices():
    a = seed.price_for("B01", "Celestial Journal")
    b = seed.price_for("B02", "Celestial Journal")
    assert a != b


def test_a_price_is_PLAUSIBLE_for_what_the_thing_is():
    """The property that matters. A random number in a plausible-looking field
    is worse than an empty field: it discredits the screen."""
    journal, _ = seed.price_for("X1", "Celestial Journal (Diary, Notebook)")
    fan, _ = seed.price_for("X2", "Honeywell Ceiling Fan 52 inch Bronze")

    assert 6 <= journal <= 29, f"a notebook priced {journal}"
    assert 79 <= fan <= 421, f"a ceiling fan priced {fan}"
    assert fan > journal


def test_an_unrecognised_product_still_gets_a_sane_price():
    listed, _ = seed.price_for("X3", "Zorblax Quantum Widget")
    assert 11 <= listed <= 200


def test_prices_end_in_99_because_round_numbers_look_like_test_data():
    for pid in ("A", "B", "C", "D", "E"):
        listed, _ = seed.price_for(pid, "Ceiling Fan")
        assert f"{listed:.2f}".endswith(".99"), listed


def test_SOME_products_are_on_sale_and_the_sale_is_lower():
    """A was/now treatment needs something to render, but a catalogue where
    everything is discounted reads as a clearance sale rather than a shop."""
    results = [seed.price_for(f"P{i}", "Ceiling Fan") for i in range(60)]
    on_sale = [(listed, sale) for listed, sale in results if sale is not None]

    assert 5 <= len(on_sale) <= 30, f"{len(on_sale)} of 60 on sale"
    for listed, sale in on_sale:
        assert sale < listed


# ── tiles ─────────────────────────────────────────────────────────────────────


def _svg(uri: str) -> str:
    assert uri.startswith("data:image/svg+xml;base64,")
    return base64.b64decode(uri.split(",", 1)[1]).decode()


def test_a_tile_is_a_self_contained_data_uri():
    """🔴 NOT a URL. Anvi's positioning is that no data leaves the customer's
    infrastructure, and a demo whose images are fetched from somewhere would be
    an outbound request on every page -- the exact finding the console's Google
    Fonts link already cost us once."""
    uri = seed.tile_svg("Celestial Journal", "Peter Pauper Press")
    assert uri.startswith("data:image/svg+xml;base64,")

    # ⚠️ Strip the xmlns first. `xmlns="http://www.w3.org/2000/svg"` is an XML
    # NAMESPACE IDENTIFIER, not an address -- nothing fetches it. The
    # design-system test makes the same distinction for the same reason, and a
    # naive `"http" not in svg` fails on every valid SVG ever written.
    body = _svg(uri).replace('xmlns="http://www.w3.org/2000/svg"', "")
    assert "http" not in body
    assert "url(" not in body


def test_a_tile_says_PLACEHOLDER_on_it():
    """A demo that implies we have product photography we do not have is a
    promise somebody else has to keep."""
    assert "PLACEHOLDER" in _svg(seed.tile_svg("Anything", "Any Brand"))


def test_the_same_brand_always_gets_the_same_colour():
    """A grid where one brand is three different colours looks broken rather
    than varied."""
    a = seed.tile_svg("Fan A", "Honeywell")
    b = seed.tile_svg("Fan B", "Honeywell")
    assert _svg(a).split('fill="')[1][:7] == _svg(b).split('fill="')[1][:7]


def test_different_brands_get_different_colours():
    seen = {
        _svg(seed.tile_svg("x", brand)).split('fill="')[1][:7]
        for brand in ("Honeywell", "Panasonic", "MINKA-AIRE", "Casa Vieja", "Roblox")
    }
    assert len(seen) > 1, "every brand rendered the same colour"


def test_a_title_with_XML_METACHARACTERS_does_not_break_the_svg():
    """The title goes straight into markup. `Fan <52"> & More` would produce a
    document no browser renders, and the tile would silently be a blank box."""
    svg = _svg(seed.tile_svg('Fan <52"> & More', "Acme"))
    import xml.etree.ElementTree as ET

    ET.fromstring(svg)  # raises if the escaping is wrong


def test_a_product_with_no_brand_and_no_title_still_renders():
    svg = _svg(seed.tile_svg("", ""))
    import xml.etree.ElementTree as ET

    ET.fromstring(svg)
