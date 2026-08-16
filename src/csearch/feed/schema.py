from sqlalchemy import BigInteger, Column, DateTime, String, Table, func

from csearch.fragments.schema import metadata

# Reusing fragments' MetaData is DELIBERATE, as rules/schema.py and
# registry/schema.py both do: the `db` fixture calls create_all on that one
# object, and a second MetaData leaves this table uncreated with no error until
# the first query.
fast_lane_watermarks = Table(
    "fast_lane_watermarks",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("doc_id", String, primary_key=True),
    Column("source_version", BigInteger, nullable=False),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
)

bundle_dependencies = Table(
    "bundle_dependencies",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("component_id", String, primary_key=True),
    Column("bundle_id", String, primary_key=True),
)

__all__ = ["bundle_dependencies", "fast_lane_watermarks", "metadata"]
