from sqlalchemy import Column, DateTime, String, Table, func
from sqlalchemy.dialects.postgresql import JSONB

from csearch.fragments.schema import metadata

# Reusing fragments' MetaData is DELIBERATE and matches rules/schema.py: the
# `db` test fixture calls create_all() on that one object, so a second MetaData
# here would leave this table uncreated and every page test would fail on a
# missing relation.
pages = Table(
    "pages",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("site_id", String, primary_key=True),
    # The trigger key IS the primary key: two pages cannot claim one trigger,
    # so resolution can never be ambiguous.
    Column("trigger_key", String, primary_key=True),
    Column("payload", JSONB, nullable=False),
    Column("status", String, nullable=False, default="draft"),
    Column("start_time", DateTime(timezone=True)),
    Column("end_time", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

__all__ = ["metadata", "pages"]
