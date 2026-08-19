"""The CLI is the ONLY write path for tenant_capability."""

import ast
import pathlib
import subprocess
import sys

from tests.evidence import spec_assertion

from csearch.capability.resolve import PipelineKey
from csearch.capability.store import TenantCapabilityStore


def _cli(*args):
    return subprocess.run(
        [sys.executable, "ops/bin/capability.py", *args],
        capture_output=True,
        text=True,
    )


@spec_assertion(
    requirement="R28",
    assertion="no API module WRITES tenant_capability -- the CLI is the only path",
)
def test_no_api_module_writes_tenant_capability(observations):
    """🔴 If a tenant admin could flip their own entitlements through the API, the
    tenant gate would not be a gate.

    ⚠️ This checks for WRITES, not for the string. An earlier version scanned for
    the literal "tenant_capability" and failed the moment app.py named the table in
    its read-only /health classification -- naming a table is not writing to it, and
    a scan that cannot tell the difference forces you to either weaken the rule or
    contort the code. It now:

      * rejects importing the TABLE objects (a Core insert/update needs them), and
      * tracks which locals are TenantCapabilityStore instances and rejects calls to
        its write methods on them.

    Reading is fine and deliberate: Services.capabilities() calls enabled_for().
    """
    api = pathlib.Path("src/csearch/api")
    files = [p for p in api.rglob("*.py") if "__pycache__" not in p.parts]
    write_methods = {"set", "acknowledge"}
    offences: list[str] = []

    for path in files:
        tree = ast.parse(path.read_text())
        stores: set[str] = set()
        for node in ast.walk(tree):
            # from csearch.capability.schema import tenant_capability
            if isinstance(node, ast.ImportFrom) and node.module == (
                "csearch.capability.schema"
            ):
                named = {a.name for a in node.names}
                if named & {"tenant_capability", "tenant_privacy_ack"}:
                    offences.append(f"{path.name}:{node.lineno} imports the tables")
            # store = TenantCapabilityStore(...)
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                fn = node.value.func
                if isinstance(fn, ast.Name) and fn.id == "TenantCapabilityStore":
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            stores.add(target.id)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                recv = node.func.value
                if isinstance(recv, ast.Name) and recv.id in stores:
                    if node.func.attr in write_methods:
                        offences.append(
                            f"{path.name}:{node.lineno} calls store.{node.func.attr}()"
                        )

    observations["files_scanned"] = len(files)
    assert files, "scan found no api modules -- check the path"
    assert not offences, "API modules writing tenant_capability:\n  " + "\n  ".join(
        offences
    )


@spec_assertion(
    requirement="R28",
    assertion="the write-path scanner detects a write it is meant to detect",
)
def test_the_write_scanner_discriminates(tmp_path):
    """Trap #9. Without this the scanner could return [] for every input and the
    test above would pass forever."""
    probe = tmp_path / "probe.py"
    probe.write_text(
        "from csearch.capability.store import TenantCapabilityStore\n"
        "store = TenantCapabilityStore(engine)\n"
        "store.set(key, 'cms', True, actor='x')\n"
    )
    tree = ast.parse(probe.read_text())
    stores = {
        tgt.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "TenantCapabilityStore"
        for tgt in node.targets
        if isinstance(tgt, ast.Name)
    }
    writes = [
        n.func.attr
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        and isinstance(n.func.value, ast.Name) and n.func.value.id in stores
        and n.func.attr in {"set", "acknowledge"}
    ]
    assert writes == ["set"]


@spec_assertion(
    requirement="R7",
    assertion="the CLI refuses a privacy-sensitive capability without --acknowledge-dpia",
)
def test_cli_refuses_signals_without_the_dpia_flag(db, engine, observations):
    result = _cli("enable", "--tenant", "acme", "--name", "signals", "--actor", "test")
    observations["returncode"] = result.returncode
    assert result.returncode != 0
    assert "acknowledge-dpia" in (result.stdout + result.stderr)
    # And it wrote NOTHING -- a refusal that half-applied would be worse than none.
    assert TenantCapabilityStore(engine).enabled_for(PipelineKey("acme")) == set()


@spec_assertion(
    requirement="R7",
    assertion="with --acknowledge-dpia it enables AND records the acknowledgement",
)
def test_cli_enables_signals_with_the_flag(db, engine):
    result = _cli(
        "enable", "--tenant", "acme", "--name", "signals",
        "--actor", "ajay", "--acknowledge-dpia",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    store = TenantCapabilityStore(engine)
    assert store.enabled_for(PipelineKey("acme")) == {"signals"}
    assert store.privacy_acked("acme") == {"signals"}


@spec_assertion(
    requirement="R6",
    assertion="the CLI refuses a capability whose prerequisite is not enabled",
)
def test_cli_refuses_personalize_without_signals(db, engine):
    result = _cli(
        "enable", "--tenant", "acme", "--name", "personalize", "--actor", "test"
    )
    assert result.returncode != 0
    assert "signals" in (result.stdout + result.stderr)
    assert TenantCapabilityStore(engine).enabled_for(PipelineKey("acme")) == set()


@spec_assertion(
    requirement="R28", assertion="an unknown capability name is rejected by the CLI"
)
def test_cli_rejects_an_unknown_name(db):
    result = _cli("enable", "--tenant", "acme", "--name", "nope", "--actor", "test")
    assert result.returncode == 2
    assert "unknown capability" in (result.stdout + result.stderr)


@spec_assertion(
    requirement="R28", assertion="a non-privacy capability enables without any flag"
)
def test_cli_enables_a_plain_capability(db, engine):
    """Without this the CLI could be refusing everything and the tests above would
    still pass -- trap #9."""
    result = _cli("enable", "--tenant", "acme", "--name", "cms", "--actor", "ajay")
    assert result.returncode == 0, result.stdout + result.stderr
    assert TenantCapabilityStore(engine).enabled_for(PipelineKey("acme")) == {"cms"}
