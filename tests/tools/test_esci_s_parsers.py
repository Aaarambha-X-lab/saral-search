"""Parsing esci-s display strings into numbers.

esci-s carries `"3.7 out of 5 stars"`, `"1,234 ratings"` and `"$12.34"` -- it is
scraped display text, not typed data, across US, Spanish and Japanese stores in
one file.

These parsers run over 400,000 products, so a silent misparse is not one wrong
row: `"1,234"` read as `1.234` prices a product at a thousandth of its value,
and every price filter, price sort and displayed price is then wrong in a way
nothing downstream can detect. Hence exact assertions on the shapes the real
file actually contains.
"""

import pytest
from tools.load_esci import parse_price, parse_rating_count, parse_stars

# ---------- stars ----------

@pytest.mark.parametrize("text,expected", [
    ("3.7 out of 5 stars", 3.7),
    ("5.0 out of 5 stars", 5.0),
    ("4 out of 5 stars", 4.0),
    ("", None),
])
def test_stars_are_read_from_the_display_string(text, expected):
    assert parse_stars(text) == expected


def test_a_star_rating_outside_0_to_5_is_REFUSED():
    """The failure mode that matters. A parse yielding 37.0 does not raise --
    it sorts that product above every real product, permanently."""
    assert parse_stars("37 out of 5 stars") is None
    assert parse_stars("-2 out of 5 stars") is None


def test_unparseable_stars_are_None_not_zero():
    """Zero is a rating. None is 'we do not know', and the two must not be
    confused: 0.0 would bury the product, and it was never rated badly."""
    assert parse_stars("no rating") is None


# ---------- rating counts ----------

@pytest.mark.parametrize("text,expected", [
    ("220 ratings", 220),
    ("1,234 ratings", 1234),
    ("1 rating", 1),
    ("", 0),
])
def test_rating_counts_survive_thousands_separators(text, expected):
    assert parse_rating_count(text) == expected


# ---------- prices ----------

@pytest.mark.parametrize("text,locale,value,ccy", [
    ("$12.34", "us", 12.34, "USD"),
    ("$1,234.56", "us", 1234.56, "USD"),      # US thousands separator
    ("12,34 €", "es", 12.34, "EUR"),          # Spanish decimal comma
    ("1.234,56 €", "es", 1234.56, "EUR"),     # Spanish thousands AND decimal
    ("￥1,200", "jp", 1200.0, "JPY"),
])
def test_prices_parse_across_the_three_locales_in_the_file(text, locale, value, ccy):
    got = parse_price(text, locale)
    assert got is not None, f"{text!r} did not parse"
    assert got[0] == pytest.approx(value)
    assert got[1] == ccy


def test_a_thousands_separator_is_not_read_as_a_DECIMAL_point():
    """🔴 The expensive one. `1,234` read as `1.234` prices a $1,234 product at
    $1.23 -- it lands in every cheap price band, sorts first on price ascending,
    and renders as a bargain. Nothing downstream can tell it is wrong."""
    assert parse_price("$1,234", "us")[0] == 1234.0


def test_currency_falls_back_to_the_STORE_when_the_symbol_is_missing():
    """A number with no currency is not a price -- the same lesson index/mapping
    paid for. The store locale is the best remaining evidence."""
    assert parse_price("1200", "jp") == (1200.0, "JPY")
    assert parse_price("12.34", "es") == (12.34, "EUR")


@pytest.mark.parametrize("text", ["", "   ", "N/A", "$0", "-5"])
def test_a_missing_or_nonsense_price_is_None_not_zero(text):
    """27% of esci-s rows carry a price. The other 73% must arrive as ABSENT,
    not as 0.00 -- a free product outranks everything in a price sort and looks
    like a catalogue error to whoever sees it."""
    assert parse_price(text, "us") is None
