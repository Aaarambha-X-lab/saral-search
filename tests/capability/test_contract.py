"""A machine-readable statement of what this deployment can do.

Nobody else has one that is true by construction. Every vendor's API
documentation is authored by hand and drifts; this is produced by executing the
mapper and asking the live schema what happened -- which is why an agent can
compose a correct query from it on the first attempt.
"""

import pytest

from csearch.capability.contract import build_contract, emitted_field_flags
from csearch.index.solr import SolrAdapter
from csearch.model.plan import Filter, RetrievalPlan

pytestmark = pytest.mark.live

COLLECTION = "catalog_esci_v1"


@pytest.fixture
def live(solr_url):
    return SolrAdapter(solr_url)


@pytest.fixture
def parts(live):
    return live._field_flags(COLLECTION)


@pytest.fixture
def contract(parts):
    return build_contract(*parts)


def test_the_contract_lists_only_fields_that_exist(contract, parts):
    """An agent that filters on a field we advertise and do not have gets a 400
    and stops trying."""
    concrete, dynamic, _ = parts
    for name in contract.all_fields:
        known = name in concrete or any(
            name.startswith(p[:-1]) for p in dynamic if p.endswith("*"))
        assert known, f"the contract advertises {name!r}, absent from the schema"


# A value of each shape that Solr will parse. The contract exists so an agent
# can pick the right one; this test uses it exactly as an agent would.
SAMPLE = {
    "string": "anything", "text": "anything", "boolean": "true",
    "integer": "7", "number": "7.5", "date": "2020-01-01T00:00:00Z",
}


def test_a_field_the_contract_calls_FILTERABLE_can_actually_be_filtered(
        contract, live):
    """🔴 The discriminator, and why this is not a documentation task. Every
    advertised field is exercised against real Solr, using the value shape the
    contract declares for it."""
    for name in contract.filterable:
        shape = contract.value_shapes[name]
        live.query(RetrievalPlan(
            filters=[Filter(field=name, eq=SAMPLE[shape])], rows=0), COLLECTION)


def test_the_contract_declares_a_value_shape_for_every_filterable_field(contract):
    """Without it the contract is not sufficient to compose a query: an agent
    filtering a numeric field with a string gets a 400. The first version of
    THIS test made exactly that mistake."""
    assert set(contract.value_shapes) == set(contract.filterable)
    assert set(contract.value_shapes.values()) <= set(SAMPLE)


def test_a_numeric_field_is_declared_numeric_not_string(contract):
    assert contract.value_shapes["rating_bayes_f"] == "number"
    assert contract.value_shapes["effective_from"] == "date"


def test_a_VECTOR_field_is_never_advertised_as_filterable(contract):
    """knn fields are indexed and answer similarity, not term matching.
    Advertising them would send an agent to a guaranteed 400."""
    assert "text_vector" not in contract.filterable
    assert "image_vector" not in contract.filterable


def test_the_contract_does_NOT_advertise_a_docValues_only_field_as_filterable(
        contract):
    """price_grp_f_* is docValues-only. It is real and useful and it is NOT an
    index lookup -- Solr answers by scanning every value. Advertising it would
    send an agent down a linear scan on every query."""
    assert not any(n.startswith("price_grp_f_") for n in contract.filterable)
    assert any(n.startswith("price_grp_f_") for n in contract.sortable), (
        "it should still be advertised as sortable, or the contract is hiding a "
        "capability rather than classifying it"
    )


def test_the_contract_and_the_manifest_come_from_ONE_builder(parts):
    """If this fails, someone has written a second description of the system."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    from gen_capability_manifest import emitted_field_flags as tool_flags

    assert emitted_field_flags(*parts) == tool_flags(*parts)


def test_the_contract_names_query_capabilities_not_just_fields(contract):
    """An agent needs to know it can ask for semantic search and reranking, not
    only which fields exist."""
    assert "semantic" in contract.query_modes
    assert "rerank" in contract.query_modes
    assert "all_partial" in contract.match_modes


def test_the_contract_states_what_is_NOT_supported(contract):
    """🔴 The most useful half. An agent that knows a capability is missing asks
    somewhere else; one that discovers it by 404 has already wasted the shopper's
    turn.

    ⚠️ This assertion used to read `"recommendations" in contract.unsupported`, and
    its docstring said "there is no recommendations endpoint". That was FALSE:
    GET /recommend/{doc_id} exists and is served. What is actually missing is the
    BEHAVIOURAL half, so the entry is named for what it is. Corrected 2026-08-18
    after the app's own route table contradicted the contract.
    """
    assert "behavioural_recommendations" in contract.unsupported
    assert "recommendations" not in contract.unsupported, (
        "the bare name claims the endpoint does not exist, and it does"
    )
    assert all(reason for reason in contract.unsupported.values())


def test_every_unsupported_entry_gives_a_REASON_not_just_a_name(contract):
    for name, reason in contract.unsupported.items():
        assert len(reason) > 20, f"{name} has no useful explanation"


def test_the_facet_list_comes_from_the_registry_when_there_is_one(parts):
    """Facets are the one tenant-specific part, because a merchandiser decides
    them. A contract built without the registry advertises what the SCHEMA can
    facet, which is a different claim."""
    tenant_facets = ["attr_s_material", "brand_exact"]
    contract = build_contract(*parts, facet_fields=tenant_facets)
    assert contract.facetable == sorted(tenant_facets)


def test_the_contract_is_not_empty(contract):
    """A guard on the guard: every assertion above passes vacuously on an empty
    contract."""
    assert len(contract.filterable) >= 10
    assert len(contract.retrievable) >= 10
