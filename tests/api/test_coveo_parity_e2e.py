from __future__ import annotations

import pytest

from csearch.model.document import (
    CPD,
    Attribute,
    Content,
    Identity,
    Scope,
    Taxonomy,
)
from csearch.model.enums import RecordType
from csearch.query.ab_router import Experiment, ExperimentRouter, Variant
from csearch.query.art import ARTEngine

pytestmark = pytest.mark.live

COLLECTION = "catalog_test_v1"


def _make_product(
    sku: str,
    title: str,
    brand: str,
    category: str = "Footwear",
    short_desc: str = "",
    long_desc: str = "",
    color: str = "",
    material: str = "",
    size: str = "",
) -> CPD:
    attrs = []
    if color:
        attrs.append(Attribute(key="color", value=color, facetable=True))
    if material:
        attrs.append(Attribute(key="material", value=material, facetable=True))
    if size:
        attrs.append(Attribute(key="size", value=size, facetable=True))

    short_dict = {"en-US": short_desc} if short_desc else {}
    long_dict = {"en-US": long_desc} if long_desc else {}

    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id=sku, sku=sku),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(
            title={"en-US": title},
            brand=brand,
            short_desc=short_dict,
            long_desc=long_dict,
        ),
        taxonomy=Taxonomy(
            primary_category=category,
            category_paths=[f"Store > {category}"],
        ),
        attributes=attrs,
    )


@pytest.fixture()
def coveo_seeded(services):
    adapter = services.adapter
    adapter.delete_by_query(COLLECTION, "*:*")

    docs = [
        # Appliance with rich spec text for Smart Snippet Extractive QA
        _make_product(
            sku="V11-BATT-01",
            title="High Capacity Replacement Battery Pack for V11 Cordless Stick Vacuum",
            brand="PowerPro",
            category="Appliances",
            short_desc="OEM Replacement High-Capacity Lithium-Ion Battery Pack.",
            long_desc=(
                "This replacement battery is engineered to work with Dyson V11 vacuums. "
                "Fully compatible with Dyson V11 Animal, V11 Torque Drive, and V11 Absolute. "
                "Provides up to 60 minutes of uninterrupted fade-free suction."
            ),
            color="Blue",
            material="Lithium",
        ),
        _make_product(
            sku="V11-CLEANER-02",
            title="Cordless Stick Vacuum Cleaner V11 Ultra Power Head",
            brand="Dyson",
            category="Appliances",
            short_desc="Complete cordless stick vacuum with high torque cleaner head.",
            color="Silver",
            material="Aluminum",
        ),
        # Apparel products with varied color/brand facets vs uniform material facet (for DNE)
        _make_product(
            sku="NIKE-RUN-01",
            title="Nike Air Zoom Pegasus Running Shoes",
            brand="Nike",
            category="Footwear",
            short_desc="Responsive cushioning running shoes.",
            color="Black",
            material="Mesh",
            size="10",
        ),
        _make_product(
            sku="NIKE-RUN-02",
            title="Nike React Infinity Run Flyknit Running Shoes",
            brand="Nike",
            category="Footwear",
            short_desc="Designed to reduce injury and keep you running.",
            color="White",
            material="Mesh",
            size="11",
        ),
        _make_product(
            sku="ADIDAS-RUN-01",
            title="Adidas Ultraboost Light Running Shoes",
            brand="Adidas",
            category="Footwear",
            short_desc="Lightest Ultraboost ever made with high energy return.",
            color="Black",
            material="Mesh",
            size="10",
        ),
        _make_product(
            sku="ADIDAS-RUN-02",
            title="Adidas Adizero Boston Marathon Running Shoes",
            brand="Adidas",
            category="Footwear",
            short_desc="Fast-tempo training running shoes for marathon races.",
            color="Blue",
            material="Mesh",
            size="12",
        ),
        _make_product(
            sku="PUMA-RUN-01",
            title="Puma Velocity Nitro 2 Running Shoes",
            brand="Puma",
            category="Footwear",
            short_desc="All-in-one lightweight responsive running shoes.",
            color="Red",
            material="Mesh",
            size="9",
        ),
        # Product for Merchandiser Pin Sovereignty
        _make_product(
            sku="MERCH-SPECIAL-01",
            title="Exclusive Merchandiser Featured Running Sneaker",
            brand="AcmeBrand",
            category="Footwear",
            short_desc="VIP Curated runner sneaker pinned by marketing.",
            color="Gold",
            material="Mesh",
            size="10",
        ),
    ]

    adapter.upsert(docs, COLLECTION)
    adapter.commit(COLLECTION)
    yield
    adapter.delete_by_query(COLLECTION, "*:*")
    adapter.commit(COLLECTION)


def test_e2e_dne_adaptive_facet_ordering(client, coveo_seeded):
    """Dynamic Navigation Experience (DNE) E2E Test:
    Informative high-entropy dimensions (color, brand) are ranked ahead
    of uninformative single-value low-entropy dimensions (material),
    and material is flagged as implicitly selected.
    """
    resp = client.post(
        "/search",
        json={
            "q": "running shoes",
            "facet_fields": ["attr_s_material", "attr_s_color", "brand_exact"],
        },
    )
    assert resp.status_code == 200
    body = resp.json()

    refinements = body["refinements"]
    assert len(refinements) == 3
    dim_order = [r["dimension"] for r in refinements]

    # attr_s_color has 5 distinct values (Black, White, Blue, Red, Gold) -> high entropy
    # brand_exact has 4 distinct values (Nike, Adidas, Puma, AcmeBrand) -> high entropy
    # attr_s_material has only 1 distinct value (Mesh) across all 6 shoes -> entropy = 0.0
    assert dim_order[-1] == "attr_s_material", f"Material must rank last, got: {dim_order}"
    assert dim_order[0] in ("attr_s_color", "brand_exact")
    assert dim_order[1] in ("attr_s_color", "brand_exact")

    material_ref = next(r for r in refinements if r["dimension"] == "attr_s_material")
    assert material_ref["implicitly_selected"] is True, "Single-value facet must be marked implicit"


def test_e2e_experiment_ab_router_deterministic_traffic(client, services, coveo_seeded):
    """A/B Testing Experiment Router E2E Test:
    Deterministic traffic splitting assigns users consistently to variants and
    records variant attribution in diag notes.
    """
    from csearch.capability.resolve import PipelineKey

    key = PipelineKey("acme")
    base_pipeline = services.pipeline(key)

    experiment = Experiment(
        experiment_id="exp_relevance_v2",
        variants=[
            Variant(name="control_A", pipeline=base_pipeline, traffic_pct=50),
            Variant(name="treatment_B", pipeline=base_pipeline, traffic_pct=50),
        ],
        salt="test_salt_123",
    )
    services.experiments = ExperimentRouter(experiment=experiment, default_pipeline=base_pipeline)

    try:
        # User 1 routing
        r1 = client.post(
            "/search", json={"q": "running", "context": {"session_id": "sess_user_alpha"}}
        )
        assert r1.status_code == 200
        variant_1 = r1.json()["diag"]["notes"]["experiment_variant"]
        assert variant_1 in ("control_A", "treatment_B")
        assert r1.json()["diag"]["notes"]["experiment_id"] == "exp_relevance_v2"

        # Same session MUST deterministically get the same variant
        r1_repeat = client.post(
            "/search", json={"q": "running", "context": {"session_id": "sess_user_alpha"}}
        )
        assert r1_repeat.json()["diag"]["notes"]["experiment_variant"] == variant_1

        # User 2 routing
        r2 = client.post(
            "/search", json={"q": "running", "context": {"session_id": "sess_user_beta"}}
        )
        assert r2.status_code == 200
        assert r2.json()["diag"]["notes"]["experiment_variant"] in ("control_A", "treatment_B")
    finally:
        services.experiments = None


def test_e2e_art_closed_loop_ltr_with_pin_sovereignty(client, services, coveo_seeded):
    """Automatic Relevance Tuning (ART) & Merchant Pin Sovereignty E2E Test:
    A merchandiser-pinned product MUST remain strictly at Rank #1, while ART
    boosts high-engagement products among organic/non-pinned results.
    """
    pinned_doc_id = "acme!US!MERCH-SPECIAL-01"
    art_boosted_doc_id = "acme!US!NIKE-RUN-02"

    # 1. Merchandiser pins MERCH-SPECIAL-01 for query 'running'
    pin_resp = client.put(
        "/rules/e2e-pin-featured",
        json={
            "conditions": [{"kind": "query_is", "value": "running"}],
            "effects": [{"kind": "pin", "doc_ids": [pinned_doc_id]}],
        },
    )
    assert pin_resp.status_code in (200, 201, 204)

    # 2. Configure ART engine with historical engagement signals for 'running'
    # Boosting NIKE-RUN-02 with multiplicative factor 2.8
    services.art = ARTEngine(
        rules={
            "running": [(art_boosted_doc_id, 2.8)],
        }
    )

    try:
        search_resp = client.post("/search", json={"q": "running"})
        assert search_resp.status_code == 200
        body = search_resp.json()

        results = body["layout"][0]["results"]
        assert len(results) >= 3

        # PIN SOVEREIGNTY: Rank #1 must strictly be the merchandiser's pinned product
        first_doc = results[0]["doc_id"]
        assert first_doc == pinned_doc_id, f"Pin Sovereignty violated! Rank 1 was: {first_doc}"

        # ART ELEVATION: The ART-boosted document must appear immediately below pinned items
        # and above other unboosted running shoes (like NIKE-RUN-01 and ADIDAS-RUN-01)
        second_doc = results[1]["doc_id"]
        assert second_doc == art_boosted_doc_id, f"ART boost failed! Rank 2 was: {second_doc}"

        # Verify ART telemetry in diag notes
        assert "art_applied" in body["diag"]["notes"]
        assert art_boosted_doc_id in body["diag"]["notes"]["art_applied"]
    finally:
        services.art = ARTEngine()
        client.delete("/rules/e2e-pin-featured")


def test_e2e_in_journey_session_personalization(client, coveo_seeded):
    """In-Journey Session Personalization E2E Test:
    Client sends dynamic session context (recent_brands) which applies
    Solr bq boosts, prioritizing the user's affinity brand without
    polluting global index state.
    """
    # 1. Search with Adidas session affinity
    resp_adidas = client.post(
        "/search",
        json={
            "q": "running shoes",
            "context": {"recent_brands": ["Adidas"]},
        },
    )
    assert resp_adidas.status_code == 200
    body_adidas = resp_adidas.json()
    assert body_adidas["diag"]["notes"].get("personalized") is True
    top_adidas_doc = body_adidas["layout"][0]["results"][0]["doc_id"]
    assert "ADIDAS" in top_adidas_doc, f"Expected Adidas product at rank 1, got {top_adidas_doc}"

    # 2. Search with Nike session affinity
    resp_nike = client.post(
        "/search",
        json={
            "q": "running shoes",
            "context": {"recent_brands": ["Nike"]},
        },
    )
    assert resp_nike.status_code == 200
    body_nike = resp_nike.json()
    assert body_nike["diag"]["notes"].get("personalized") is True
    top_nike_doc = body_nike["layout"][0]["results"][0]["doc_id"]
    assert "NIKE" in top_nike_doc, f"Expected Nike product at rank 1, got {top_nike_doc}"


def test_e2e_grounded_smart_snippet_qa_zero_hallucination(client, coveo_seeded):
    """Smart Snippets Extractive QA E2E Test:
    Natural language question triggers 0% hallucination extractive answer
    directly from catalog specification copy into the top layout slot.
    Non-question queries do not trigger the QA snippet.
    """
    # Natural language question
    q_question = "does this battery work with v11 vacuum?"
    resp = client.post("/search", json={"q": q_question})
    assert resp.status_code == 200
    body = resp.json()

    layout = body["layout"]
    assert len(layout) >= 2
    top_slot = layout[0]

    assert top_slot["slot"] == "top"
    assert top_slot["type"] == "smart_snippet"
    snippet = top_slot["snippet"]
    assert snippet["source_doc_id"] == "acme!US!V11-BATT-01"
    assert snippet["confidence"] > 0.0

    # 0% HALLUCINATION GUARANTEE: The extracted answer MUST be a verbatim substring
    # of the product's actual catalog copy stored in Solr/Postgres.
    expected_full_text = (
        "This replacement battery is engineered to work with Dyson V11 vacuums. "
        "Fully compatible with Dyson V11 Animal, V11 Torque Drive, and V11 Absolute. "
        "Provides up to 60 minutes of uninterrupted fade-free suction."
    )
    extracted_text = snippet["answer"]
    assert extracted_text in expected_full_text, (
        f"Hallucination detected! Extracted text '{extracted_text}' not in source catalog copy."
    )

    # Standard keyword query must NOT return smart_snippet
    q_keyword = "replacement vacuum battery"
    resp_keyword = client.post("/search", json={"q": q_keyword})
    assert resp_keyword.status_code == 200
    layout_keyword = resp_keyword.json()["layout"]
    assert all(slot["type"] != "smart_snippet" for slot in layout_keyword)
