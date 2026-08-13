from sqlalchemy import BigInteger, Column, DateTime, Index, String, Table, func
from sqlalchemy.dialects.postgresql import JSONB

from csearch.fragments.schema import metadata

# APPEND-ONLY. Nothing in src/ may UPDATE or DELETE a row here, and
# tests/audit/test_append_only.py scans the source to prove it: a log that can
# be edited by the system that writes it answers nothing an auditor asked.
#
# For a deployment that must resist an attacker with database access, add a
# database-level grant (INSERT and SELECT only for the application role) and a
# revoke of UPDATE/DELETE. That is a customer's hardening step, not something
# the application can enforce about itself -- and the hardening guide says so.
audit_log = Table(
    "audit_log",
    metadata,
    # A surrogate key, so two changes in the same microsecond are still ordered
    # and addressable. Deliberately not (tenant, object, at): an audit row has
    # no natural key, because the same object can change twice identically.
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("tenant_id", String, nullable=False),
    Column("actor_kind", String, nullable=False),
    Column("actor_id", String, nullable=False),
    Column("action", String, nullable=False),
    Column("object_type", String, nullable=False),
    Column("object_id", String, nullable=False),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("before", JSONB),
    Column("after", JSONB),
    Column("note", String, nullable=False, default=""),
)

# The two questions actually asked after an incident: "what happened to THIS
# object?" and "what did THIS actor do?". Indexed because both are asked while
# something is on fire.
Index("ix_audit_object", audit_log.c.tenant_id, audit_log.c.object_type,
      audit_log.c.object_id, audit_log.c.at)
Index("ix_audit_actor", audit_log.c.tenant_id, audit_log.c.actor_id, audit_log.c.at)

__all__ = ["audit_log", "metadata"]
