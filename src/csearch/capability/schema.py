"""Capability enablement, per tenant and per pipeline.

Reusing fragments' MetaData is DELIBERATE, as rules/schema.py and
registry/schema.py both do: the `db` fixture and ops/bin/init-db.sh call
create_all() on that one object, and a second MetaData leaves these tables
uncreated with no error until the first query (trap #12).

⚠️ Both `ops/bin/init-db.sh` and the `db` fixture in tests/conftest.py name every
schema module EXPLICITLY. This module is listed in both. Adding a schema module
without adding it to both leaves the table missing on a dev box and order-dependent
in the suite.
"""

from sqlalchemy import Boolean, Column, DateTime, String, Table, func

from csearch.fragments.schema import metadata

# 🔴 `pipeline`, NOT `profile`. QueryInput.profile already exists (model/context.py)
# and means a shopper segment RECEIVED from the commerce platform -- client-supplied
# data. A pipeline selector is an ENTITLEMENT. Giving one name two opposite trust
# properties is how a filter becomes a privilege escalation.
tenant_capability = Table(
    "tenant_capability",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("pipeline", String, primary_key=True, default="default"),
    Column("name", String, primary_key=True),
    # Absent row means OFF, and so does enabled=false. Defaulting to true would
    # switch the optional tier on for every existing tenant the moment this ships.
    Column("enabled", Boolean, nullable=False, default=False),
    Column("updated_at", DateTime(timezone=True), server_default=func.now()),
    # No default: "we could not determine who" must never look like a real actor.
    Column("updated_by", String, nullable=False),
)

# Separate from tenant_capability because acknowledging a DPIA is not the same act
# as toggling a feature, and must not be reachable by the same code path.
tenant_privacy_ack = Table(
    "tenant_privacy_ack",
    metadata,
    Column("tenant_id", String, primary_key=True),
    Column("capability", String, primary_key=True),
    Column("acknowledged_at", DateTime(timezone=True), server_default=func.now()),
    Column("acknowledged_by", String, nullable=False),
)

__all__ = ["metadata", "tenant_capability", "tenant_privacy_ack"]
