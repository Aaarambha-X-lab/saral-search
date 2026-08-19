"""GET /schema/discovered — the schema the pushed data implies."""

from tests.evidence import spec_assertion

from csearch.index.mapping import TypeConflict
from csearch.registry.type_store import AttributeTypeLedger


@spec_assertion(
    requirement="R34",
    assertion="the report names each attribute, its resolved Solr field and type",
)
def test_report_lists_resolved_attributes(client, services, db, observations):
    AttributeTypeLedger(services.engine).record(
        "acme", {"size": "attr_i_", "colour": "attr_s_"}, []
    )
    body = client.get("/schema/discovered").json()
    by_name = {a["attribute"]: a for a in body["attributes"]}
    observations["attributes"] = sorted(by_name)
    assert by_name["size"]["solr_field"] == "attr_i_size"
    assert by_name["size"]["type"] == "i"
    assert by_name["colour"]["solr_field"] == "attr_s_colour"
    assert body["conflict_count"] == 0


@spec_assertion(
    requirement="R34",
    assertion="a conflict is REPORTED, with what was kept and what was seen",
)
def test_conflicts_are_surfaced(client, services, db, observations):
    """🔴 This is the half that matters. Without it the split is invisible: the
    facet shows half the catalogue and nothing errors."""
    ledger = AttributeTypeLedger(services.engine)
    ledger.record("acme", {"size": "attr_i_"}, [])
    ledger.record(
        "acme", {"size": "attr_i_"},
        [TypeConflict(key="size", kept="attr_i_", saw="attr_s_")],
    )
    body = client.get("/schema/discovered").json()
    observations["conflicts"] = body["conflicts"]
    assert body["conflict_count"] == 1
    c = body["conflicts"][0]
    assert c["attribute"] == "size"
    assert c["conflict"]["kept"] == "attr_i_"
    assert c["conflict"]["saw"] == "attr_s_"
    assert c["conflict"]["occurrences"] == 1


@spec_assertion(
    requirement="R33",
    assertion="the FIRST-SEEN type is never overwritten by a later push",
)
def test_first_seen_survives_a_second_record(services, db, observations):
    """Two concurrent workers must not each decide the type -- the catalogue would
    split anyway. The insert is ON CONFLICT DO NOTHING for exactly this."""
    ledger = AttributeTypeLedger(services.engine)
    ledger.record("acme", {"size": "attr_i_"}, [])
    ledger.record("acme", {"size": "attr_s_"}, [])
    known = ledger.known("acme")
    observations["known"] = known
    assert known == {"size": "attr_i_"}


@spec_assertion(
    requirement="R34",
    assertion="the report states what it CANNOT see",
)
def test_the_report_states_its_scope(client, db):
    """Attributes resolved through the attribute registry carry a stable
    solr_field by construction and never reach the ledger. A report that did not
    say so would read as "no conflicts anywhere"."""
    body = client.get("/schema/discovered").json()
    assert "registry" in body["scope"]


@spec_assertion(
    requirement="R34", assertion="/schema/discovered is admin-only"
)
def test_search_scope_cannot_read_it(search_only_client):
    """A tenant's attribute vocabulary is commercially sensitive on its own."""
    assert search_only_client.get("/schema/discovered").status_code == 403
