"""Step 11 has to REACH Solr. cpd_to_solr_doc has accepted a policy since it was
written; nothing ever passed one, so the registry governed nothing in practice.
"""

import pytest

from csearch.index.solr import SolrAdapter
from csearch.model.document import CPD, Attribute, Content, Identity, Scope
from csearch.model.enums import RecordType
from csearch.registry.model import AttributeDef, AttributePolicy


def product(sku: str) -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=f"P-{sku}",
                          sku=sku),
        scope=Scope(tenant_id="upsertpol", site_id="US", catalog_id="master",
                    locale="en-US"),
        content=Content(title={"en-US": "A Title"}),
        attributes=[Attribute(key="colour", value="red"),
                    Attribute(key="ungoverned", value="x")],
    )


@pytest.fixture
def adapter():
    return SolrAdapter("http://localhost:8983/solr")


def _sent(adapter, monkeypatch):
    captured = {}

    def fake_post(url, json):
        captured["body"] = json

        class R:
            def raise_for_status(self):
                return None

        return R()

    monkeypatch.setattr(adapter._client, "post", fake_post)
    return captured


def test_without_a_policy_every_attribute_is_projected(adapter, monkeypatch):
    captured = _sent(adapter, monkeypatch)
    adapter.upsert([product("U1")], "catalog")
    doc = captured["body"][0]
    assert doc["attr_s_colour"] == "red"
    assert doc["attr_s_ungoverned"] == "x"
    assert doc["attributes_projected_by"] == "value_type"


def test_a_policy_is_applied_per_document(adapter, monkeypatch):
    captured = _sent(adapter, monkeypatch)
    doc = product("U2")
    policy = AttributePolicy(definitions={
        "colour": AttributeDef(tenant_id="upsertpol", key="colour")})
    adapter.upsert([doc], "catalog", policies={doc.doc_id: policy})
    sent = captured["body"][0]
    assert sent["attr_s_colour"] == "red"
    assert "attr_s_ungoverned" not in sent
    assert sent["attributes_projected_by"] == "registry"


def test_a_document_with_no_entry_in_the_map_uses_the_fallback_path(
        adapter, monkeypatch):
    """A partial policy map must not silently empty the documents it omits."""
    captured = _sent(adapter, monkeypatch)
    governed, ungoverned = product("U3"), product("U4")
    policy = AttributePolicy(definitions={
        "colour": AttributeDef(tenant_id="upsertpol", key="colour")})
    adapter.upsert([governed, ungoverned], "catalog",
                   policies={governed.doc_id: policy})
    by_id = {d["id"]: d for d in captured["body"]}
    assert by_id[governed.doc_id]["attributes_projected_by"] == "registry"
    assert by_id[ungoverned.doc_id]["attributes_projected_by"] == "value_type"
