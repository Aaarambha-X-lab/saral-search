"""Prefix terms from the index itself.

Not a separate suggestion dictionary: a suggester with its own vocabulary
suggests words the catalogue no longer contains, which is exactly the failure
the speller's docstring already warns about ("a speller suggesting terms that no
longer exist is worse than no speller").
"""

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType
from csearch.model.plan import LexicalStrategy, RetrievalPlan

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


def product(sku: str, title: str) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="sugterm", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": title}, brand="Acme"),
    )


@pytest.fixture
def adapter(solr_url):
    a = SolrAdapter(solr_url)
    try:
        a.build_projection(COLLECTION, "catalog")
    except Exception:
        pass
    a.upsert([product("SG1", "Bathroom Ceiling Fan"),
              product("SG2", "Bathroom Cabinet"),
              product("SG3", "Garden Hose")], COLLECTION)
    a.commit(COLLECTION)
    yield a
    a.delete_by_query(COLLECTION, "tenant_id:sugterm")


def test_a_prefix_returns_terms_that_start_with_it(adapter):
    terms = adapter.suggest_terms("title_en", "bath", COLLECTION, limit=10)
    assert terms, "no terms returned for a prefix that is in the index"
    assert all(t.startswith("bath") for t in terms), (
        f"terms not matching the prefix came back: {terms}"
    )


def test_every_suggested_term_actually_exists_in_the_index(adapter):
    """The discriminator. A suggester that invents plausible words is worse than
    none: the shopper clicks a suggestion and gets zero results."""
    for term in adapter.suggest_terms("title_en", "bath", COLLECTION, limit=10):
        hits = adapter.query(RetrievalPlan(
            strategies=[LexicalStrategy(fields={"title_en": 1.0}, query=term)],
            match_mode="any", rows=1), COLLECTION).total
        assert hits > 0, f"suggested {term!r}, which matches nothing"


def test_a_prefix_with_no_match_returns_empty_not_noise(adapter):
    assert adapter.suggest_terms("title_en", "zzqx", COLLECTION, limit=10) == []


def test_the_limit_is_respected(adapter):
    assert len(adapter.suggest_terms("title_en", "b", COLLECTION, limit=2)) <= 2


def test_terms_come_back_most_frequent_first(adapter):
    """Frequency, not alphabetical. 'bathroom' appears in two products and
    'cabinet' in one; a shopper typing 'b' wants the common word first."""
    terms = adapter.suggest_terms("title_en", "", COLLECTION, limit=50)
    assert terms, "no terms at all"
    assert terms.index("bathroom") < terms.index("cabinet")
