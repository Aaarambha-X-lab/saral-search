import pytest
from sqlalchemy import inspect

pytestmark = pytest.mark.live


def test_fragments_table_has_composite_primary_key(db):
    insp = inspect(db)
    pk = insp.get_pk_constraint("fragments")
    assert pk["constrained_columns"] == [
        "tenant_id", "resolution_key", "source_id", "domain",
    ]


def test_fragments_table_has_expected_columns(db):
    insp = inspect(db)
    cols = {c["name"] for c in insp.get_columns("fragments")}
    assert {
        "tenant_id", "resolution_key", "source_id", "domain",
        "payload", "source_version", "content_hash", "received_at",
    } <= cols
