"""tenant_capability makes "tenant" a first-class ROW for the first time. Until now
tenant identity existed only as a column on api_keys."""

from sqlalchemy import insert, select
from tests.evidence import spec_assertion

from csearch.capability.schema import tenant_capability, tenant_privacy_ack


@spec_assertion(
    requirement="R10",
    assertion="tenant_capability is keyed by (tenant_id, pipeline, name)",
)
def test_primary_key_includes_pipeline(observations):
    pk = [c.name for c in tenant_capability.primary_key.columns]
    assert pk == ["tenant_id", "pipeline", "name"]
    observations["primary_key"] = pk


@spec_assertion(
    requirement="R15",
    assertion="enabling a capability for one pipeline leaves another untouched",
)
def test_pipeline_is_part_of_the_key(db, engine, observations):
    """The field is `pipeline`, NOT `profile`. QueryInput.profile already exists and
    means a shopper segment received from the commerce platform -- client-supplied
    data. A pipeline selector is an entitlement. Conflating them would give one name
    two opposite trust properties."""
    with engine.begin() as conn:
        for pipe in ("default", "b2b"):
            conn.execute(
                insert(tenant_capability).values(
                    tenant_id="acme",
                    pipeline=pipe,
                    name="rerank",
                    enabled=(pipe == "b2b"),
                    updated_by="test",
                )
            )
    with engine.connect() as conn:
        rows = dict(
            conn.execute(
                select(
                    tenant_capability.c.pipeline, tenant_capability.c.enabled
                ).where(tenant_capability.c.tenant_id == "acme")
            ).all()
        )
    observations["rows"] = rows
    assert rows == {"default": False, "b2b": True}


@spec_assertion(
    requirement="R10", assertion="capability tables reuse the fragments metadata"
)
def test_tables_are_on_the_shared_metadata():
    """A second MetaData leaves the table uncreated by the db fixture with no error
    until the first query -- trap #12, already paid for once."""
    from csearch.fragments.schema import metadata

    assert tenant_capability.metadata is metadata
    assert tenant_privacy_ack.metadata is metadata


@spec_assertion(
    requirement="R10",
    assertion="both schema-bootstrap paths import this module explicitly",
)
def test_both_bootstrap_paths_register_this_module():
    """ops/bin/init-db.sh and the db fixture each name every schema module by hand.
    A module missing from either is trap #12: the table is absent on a dev box, or
    the suite becomes order-dependent. This asserts the registration rather than
    trusting that someone remembered."""
    import pathlib

    for path in ("ops/bin/init-db.sh", "tests/conftest.py"):
        text = pathlib.Path(path).read_text()
        assert "csearch.capability.schema" in text, f"{path} does not import it"


@spec_assertion(
    requirement="R7", assertion="a privacy acknowledgement records WHO and WHEN"
)
def test_privacy_ack_records_actor_and_time():
    cols = {c.name for c in tenant_privacy_ack.columns}
    assert {
        "tenant_id",
        "capability",
        "acknowledged_at",
        "acknowledged_by",
    } <= cols


@spec_assertion(
    requirement="R28", assertion="updated_by is NOT NULL, so a write names an actor"
)
def test_updated_by_is_not_nullable():
    assert tenant_capability.c.updated_by.nullable is False
    assert tenant_privacy_ack.c.acknowledged_by.nullable is False
