"""Reads an Endeca configuration and reports what it could and could NOT map.

🔴 The coverage REPORT is the product, not the importer. A migration tool that
silently drops 30% of a customer's configuration is worse than no tool: the gap
is discovered in production by a merchandiser who trusted it.

The product document names this as the wedge -- "years of merchandising
configuration would have to be rebuilt in a new vendor's model, and the
merchandisers who own that configuration correctly see it as risk with no upside
for them. Migrations die in that room."

⚠️ The fixtures below are modelled on Endeca's DOCUMENTED configuration format,
not on a real customer export. The mapping rules are what is being tested; the
dialect will need checking against a real export before anyone relies on the
coverage percentage.
"""

import pytest

from csearch.migrate.endeca import EndecaImporter
from csearch.registry.model import FacetKind

DIMENSIONS = """<?xml version="1.0" encoding="UTF-8"?>
<DIMENSIONS>
  <DIMENSION NAME="Colour" ID="10">
    <DIMENSION_NODE>
      <DIMENSION_VALUE NAME="Navy" ID="101"/>
      <DIMENSION_VALUE NAME="Charcoal" ID="102"/>
      <DIMENSION_VALUE NAME="Bone" ID="103"/>
    </DIMENSION_NODE>
  </DIMENSION>
  <DIMENSION NAME="Price Band" ID="20" TYPE="range">
    <DIMENSION_NODE>
      <DIMENSION_VALUE NAME="Under 50" ID="201"/>
      <DIMENSION_VALUE NAME="50 to 100" ID="202"/>
    </DIMENSION_NODE>
  </DIMENSION>
</DIMENSIONS>
"""

THESAURUS = """<?xml version="1.0" encoding="UTF-8"?>
<THESAURUS>
  <THESAURUS_ENTRY TYPE="equivalent">
    <THESAURUS_FORM>trainers</THESAURUS_FORM>
    <THESAURUS_FORM>sneakers</THESAURUS_FORM>
  </THESAURUS_ENTRY>
  <THESAURUS_ENTRY TYPE="oneway">
    <THESAURUS_FORM_FROM>footwear</THESAURUS_FORM_FROM>
    <THESAURUS_FORM_TO>shoes</THESAURUS_FORM_TO>
  </THESAURUS_ENTRY>
  <THESAURUS_ENTRY TYPE="broader">
    <THESAURUS_FORM_FROM>brogues</THESAURUS_FORM_FROM>
    <THESAURUS_FORM_TO>footwear</THESAURUS_FORM_TO>
  </THESAURUS_ENTRY>
</THESAURUS>
"""


@pytest.fixture
def importer():
    return EndecaImporter(tenant_id="acme")


@pytest.fixture
def report(importer):
    return importer.load(dimensions=DIMENSIONS, thesaurus=THESAURUS)


# ---------- dimensions become attribute definitions ----------

def test_a_dimension_becomes_an_attribute_definition(report):
    colour = next(a for a in report.attributes if a.key == "colour")
    assert colour.tenant_id == "acme"
    assert colour.facetable is True


def test_the_dimension_NAME_is_normalised_into_a_key(report):
    """`Colour` and `Price Band` are display names. The registry key has to be a
    field-safe slug, and normalise_key is the same function ingestion uses -- so
    an imported dimension and a fed attribute land on the same key rather than
    two that look identical in the workbench."""
    assert {a.key for a in report.attributes} == {"colour", "price_band"}


def test_a_range_dimension_becomes_a_RANGE_facet(report):
    """Endeca typed it as a range. Importing it as a terms facet would show
    "Under 50" and "50 to 100" as unrelated strings that cannot be combined."""
    band = next(a for a in report.attributes if a.key == "price_band")
    assert band.facet_kind is FacetKind.RANGE


def test_an_ordinary_dimension_becomes_a_TERMS_facet(report):
    colour = next(a for a in report.attributes if a.key == "colour")
    assert colour.facet_kind is FacetKind.TERMS


def test_the_dimension_VALUE_ORDER_is_preserved(report):
    """Manual facet ordering is merchandising work somebody did by hand. Losing
    it silently is losing exactly the thing the customer was afraid of losing."""
    colour = next(a for a in report.attributes if a.key == "colour")
    assert report.value_order[colour.key] == ["Navy", "Charcoal", "Bone"]


def test_the_facet_limit_covers_every_value_the_dimension_had(report):
    """A dimension with 3 values imported at the default limit of 10 is fine; one
    with 40 is silently truncated to 10 and the merchandiser sees a shorter facet
    than they had in Endeca."""
    colour = next(a for a in report.attributes if a.key == "colour")
    assert colour.facet_limit >= 3


# ---------- thesaurus becomes synonyms, where it can ----------

def test_an_equivalent_thesaurus_entry_becomes_a_synonym_set(report):
    equivalent = [s for s in report.synonyms if set(s.terms) == {"trainers", "sneakers"}]
    assert equivalent, [s.terms for s in report.synonyms]


def test_a_ONEWAY_entry_becomes_a_one_way_expansion(report):
    """Endeca's one-way form maps onto SynonymSet's `source` + expansion, where
    the SOURCE finds the terms and none of them finds the source back."""
    oneway = next(s for s in report.synonyms if s.expansion == "one_way")
    assert oneway.source == "footwear"
    assert oneway.terms == ["shoes"]


def test_a_BROADER_relation_is_reported_as_UNMAPPABLE(report):
    """🔴 We have synonyms only -- equivalent sets and one-way expansion. The
    product document already admits a thesaurus is roadmap, not shipping. The
    importer must SAY so per entry rather than importing something adjacent and
    letting a merchandiser discover the difference in production."""
    assert any(u.kind == "thesaurus_broader" for u in report.unmapped)


def test_a_broader_relation_is_NOT_silently_imported_as_a_synonym(report):
    """The discriminator. Importing 'brogues -> footwear' as a one-way synonym
    would make every search for brogues also return wellingtons."""
    assert not any("brogues" in s.terms or s.source == "brogues"
                   for s in report.synonyms)


# ---------- the coverage report is the deliverable ----------

def test_every_unmapped_item_carries_a_REASON(report):
    assert report.unmapped
    assert all(u.reason for u in report.unmapped)


def test_every_unmapped_item_names_the_SOURCE_it_came_from(report):
    """A percentage a merchandiser cannot trace back to a line in their own
    configuration is a percentage they will not trust."""
    assert all(u.source for u in report.unmapped)


def test_the_coverage_percentage_is_COMPUTED_not_asserted(report):
    total = report.mapped_count + len(report.unmapped)
    assert report.coverage == pytest.approx(report.mapped_count / total)


def test_coverage_is_below_one_because_something_did_not_map(report):
    """The guard on the guard. A report that always says 100% is a report that
    is not looking."""
    assert 0.0 < report.coverage < 1.0


def test_an_empty_configuration_reports_zero_coverage_not_a_crash(importer):
    empty = importer.load(dimensions="<DIMENSIONS/>", thesaurus="<THESAURUS/>")
    assert empty.coverage == 0.0
    assert empty.attributes == []


def test_malformed_xml_is_refused_with_the_file_named(importer):
    """A migration that half-imports is worse than one that refuses: the
    merchandiser cannot tell which half."""
    with pytest.raises(ValueError, match="dimensions"):
        importer.load(dimensions="<DIMENSIONS><broken>", thesaurus=THESAURUS)
