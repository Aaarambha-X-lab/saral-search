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

    services = Services(
        Settings(dsn=db.url.render_as_string(hide_password=False), semantic=False)
    )
    assert isinstance(services.audit, PostgresAuditLog)
    assert not isinstance(services.audit, NullAuditLog)
    # And the page store received it, rather than defaulting.
    assert services.pages._audit is services.audit


def test_every_tenant_scoped_WRITE_accepts_an_actor():
    """The pattern, not the instance.

    Pages were audited first, and rules, synonyms and api keys were forgotten
    until someone noticed. This scan fails when a NEW store grows a `put` that
    cannot record who called it -- so the next writable object cannot be missed
    the way these three were.

    A half-complete audit trail is more dangerous than none: an auditor reading
    it will reasonably assume the objects it does not mention were never changed.
    """
    import inspect

    from csearch.auth.store import PostgresApiKeyStore
    from csearch.experience.store import PostgresPageStore
    from csearch.rules.store import RuleStore, SynonymStore

    stores = [PostgresPageStore, RuleStore, SynonymStore, PostgresApiKeyStore]
    missing = []
    for store in stores:
        for name, method in inspect.getmembers(store, inspect.isfunction):
            if name not in ("put", "delete"):
                continue
            if "actor" not in inspect.signature(method).parameters:
                missing.append(f"{store.__name__}.{name}")

    assert not missing, (
        f"these writes cannot record who made them: {missing}. Add an `actor` "
        "parameter and call audit.record_change inside the store's transaction."
    )


def test_every_audited_store_writes_INSIDE_its_transaction():
    """`record_change(self._audit, conn, ...)` -- the `conn` is the store's own.

    A store that called `self._audit.record(self._engine.connect(), ...)` would
    pass every behavioural test while leaving audit rows behind after a
    rollback. Checked by source scan because the failure is invisible at runtime
    until the day something crashes mid-write.
    """
    offenders = []
    for name in ("experience/store.py", "rules/store.py", "auth/store.py"):
        text = (SRC / name).read_text()
        if "record_change" not in text and "_audit.record" not in text:
            continue
        # The sink must never be handed a fresh connection.
        opens_own = (
            "_audit.record(self._engine" in text
            or "record_change(self._audit, self._engine" in text
        )
        if opens_own:
            offenders.append(name)
    assert not offenders, (
        f"{offenders} open their own connection for the audit write, so the row "
        "would survive a rollback of the change it describes"
    )
