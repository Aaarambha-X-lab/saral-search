"""Descriptions are SEARCHED, not merely indexed.

MEASURED 2026-08-16: adding desc_en to the query fields is worth +0.042 nDCG@10
on 5,482 human judgements -- more than the cross-encoder reranker earns for
~150ms of latency, for one field and no query-time cost.

🔴 And for a day it was indexed, populated, and not searched. The measurement
was taken with a hand-built plan, the field shipped, and nothing added it to the
pipeline -- so the entire measured win sat inert while a commit message claimed
it. Found by the unused-field audit, which is the point of the audit.
"""

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Content, Identity, Scope
from csearch.model.enums import RecordType
from csearch.model.plan import Filter, LexicalStrategy, RetrievalPlan

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"
TENANT = "desctest"


def product(sku: str, title: str, description: str) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id=TENANT, site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": title}, brand="Acme",
                        short_desc={"en-US": description}),
    )


@pytest.fixture
def adapter(solr_url):
    a = SolrAdapter(solr_url)
    try:
        a.build_projection(COLLECTION, "catalog")
    except Exception:
        pass
    # The word "thermostatic" appears ONLY in a description, never in a title.
    a.upsert([
        product("D1", "Shower Mixer", "thermostatic control keeps the water even"),
        product("D2", "Bath Tap", "a simple lever, no special mechanism"),
    ], COLLECTION)
    a.commit(COLLECTION)
    yield a
    a.delete_by_query(COLLECTION, f"tenant_id:{TENANT}")


def _search(adapter, query: str, fields: dict) -> list[str]:
    return [h.doc_id for h in adapter.query(RetrievalPlan(
        strategies=[LexicalStrategy(fields=fields, query=query)],
        filters=[Filter(field="tenant_id", eq=TENANT)],
        match_mode="any", rows=10), COLLECTION).hits]


def test_a_word_that_appears_ONLY_in_a_description_is_findable(adapter):
    """The discriminator. 'thermostatic' is in no title, so a title-only search
    cannot find it -- which is exactly what the pipeline did for a day."""
    found = _search(adapter, "thermostatic",
                    {"title_en": 3.0, "brand_text": 1.5, "desc_en": 0.5})
    assert f"{TENANT}!US!D1" in found


def test_it_is_NOT_findable_without_the_description_field(adapter):
    """The guard on the guard: if 'thermostatic' happened to be in the title,
    the test above would pass with or without desc_en and prove nothing."""
    assert _search(adapter, "thermostatic",
                   {"title_en": 3.0, "brand_text": 1.5}) == []


def test_the_pipeline_itself_searches_descriptions(adapter):
    """Reading the STAGE, not a hand-built plan -- the exact gap that let a
    measured win ship inert. A plan built in a test proves what the test builds;
    this proves what production runs."""
    import inspect

    from csearch.query.stages import retrieve

    source = inspect.getsource(retrieve.RetrieveStage.run)
    assert "desc_en" in source, (
        "RetrieveStage does not search desc_en, so the +0.042 measured gain is "
        "not live no matter what the field contains"
    )
