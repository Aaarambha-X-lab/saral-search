"""The audit log is APPEND-ONLY, and that is checked rather than intended.

A log the writing system can edit answers nothing an auditor asked. Without a
test this is a comment, and the first person who needs to "fix up" a bad entry
will do it with an UPDATE.

⚠️ This is a SOURCE scan, not a database grant. It stops the application from
editing its own trail; it does not stop anyone with database access. A
deployment that must resist that needs INSERT+SELECT-only grants for the
application role, which is a customer hardening step -- docs/SECURITY.md says so.
"""

import ast
import pathlib

import pytest

SRC = pathlib.Path(__file__).parent.parent.parent / "src" / "csearch"


def _mutating_calls_on_audit_log(path: pathlib.Path) -> list[str]:
    """Find `audit_log.update(...)` / `audit_log.delete(...)`.

    Matched on the receiver NAME rather than by type, the same approach as
    tests/test_single_write_path.py: this is a source scan, not a type checker,
    and a rename is meant to trip it.
    """
    tree = ast.parse(path.read_text())
    hits: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute):
            continue
        if func.attr not in ("update", "delete"):
            continue
        receiver = func.value
        name = (
            receiver.id
            if isinstance(receiver, ast.Name)
            else receiver.attr
            if isinstance(receiver, ast.Attribute)
            else ""
        )
        if name == "audit_log":
            hits.append(f"line {node.lineno}: audit_log.{func.attr}(...)")
    return hits


def test_nothing_in_src_updates_or_deletes_an_audit_row():
    offenders: dict[str, list[str]] = {}
    for path in SRC.rglob("*.py"):
        hits = _mutating_calls_on_audit_log(path)
        if hits:
            offenders[str(path.relative_to(SRC))] = hits
    assert not offenders, (
        f"the audit log is append-only, but these mutate it: {offenders}. "
        "A trail the system can edit answers nothing an auditor asked -- if an "
        "entry is wrong, append a correcting entry."
    )


def test_the_scan_can_actually_detect_a_violation(tmp_path):
    """A guard that cannot fail is not a guard.

    tests/test_single_write_path.py needed the same proof: without it, a scan
    that silently matched nothing would pass forever.
    """
    offender = tmp_path / "bad.py"
    offender.write_text("def fix():\n    conn.execute(audit_log.update().values(x=1))\n")
    assert _mutating_calls_on_audit_log(offender)

    fine = tmp_path / "good.py"
    fine.write_text("def ok():\n    conn.execute(audit_log.insert().values(x=1))\n")
    assert not _mutating_calls_on_audit_log(fine)


@pytest.mark.live
def test_the_production_wiring_uses_a_REAL_audit_log_not_the_null_one(db):
    """NullAuditLog exists for tests that are not about auditing. If the
    composition root ever hands it to a store, every change would be silently
    unrecorded -- and every test above would still pass, because they build
    their own store."""
    from csearch.api.config import Settings
    from csearch.api.deps import Services
    from csearch.audit.log import NullAuditLog, PostgresAuditLog

    services = Services(Settings(dsn=str(db.url), semantic=False))
    assert isinstance(services.audit, PostgresAuditLog)
    assert not isinstance(services.audit, NullAuditLog)
    # And the page store received it, rather than defaulting.
    assert services.pages._audit is services.audit
