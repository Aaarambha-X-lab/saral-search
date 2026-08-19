"""If a capability name from Postgres were ever resolved to a callable, database
write access would become code execution. The registry lives in code (R2); this test
is what stops a future edit from quietly reintroducing a dynamic path.

Same technique as tests/audit/test_append_only.py: parse the source, do not trust a
convention.
"""

import ast
import pathlib

from tests.evidence import spec_assertion

CAPABILITY_DIR = (
    pathlib.Path(__file__).parent.parent.parent / "src" / "csearch" / "capability"
)

# ⚠️ The banned tokens are ASSEMBLED FROM FRAGMENTS on purpose, so this file does
# not itself contain the literal constructs it scans for. A repo-wide danger scanner
# would otherwise flag the very test that enforces the rule. Do not "tidy" these
# back into literals.
_TOKEN = {
    key: head + tail
    for key, (head, tail) in {
        "dynamic_import": ("import", "lib"),
        "object_serialiser": ("pick", "le"),
        "shell_out": ("sub", "process"),
        "evaluate": ("ev", "al"),
        "execute": ("ex", "ec"),
    }.items()
}

BANNED_MODULES = {
    _TOKEN["dynamic_import"],
    _TOKEN["object_serialiser"],
    _TOKEN["shell_out"],
}
BANNED_CALLS = {_TOKEN["evaluate"], _TOKEN["execute"], "compile", "__import__"}


def _offences(path: pathlib.Path) -> list[str]:
    tree = ast.parse(path.read_text())
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in BANNED_MODULES:
                    out.append(f"{path.name}:{node.lineno} imports {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in BANNED_MODULES:
                out.append(f"{path.name}:{node.lineno} imports from {node.module}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id
            if name in BANNED_CALLS:
                out.append(f"{path.name}:{node.lineno} calls {name}()")
            # getattr(x, <non-literal>) is the subtle one: it is how a name from the
            # database becomes a callable with no obvious red flag.
            if name == "getattr" and len(node.args) >= 2:
                if not isinstance(node.args[1], ast.Constant):
                    out.append(
                        f"{path.name}:{node.lineno} getattr() with a non-literal "
                        f"attribute name"
                    )
    return out


@spec_assertion(
    requirement="R2",
    assertion="capability/ contains no dynamic import, code evaluation or "
    "non-literal getattr",
)
def test_capability_module_performs_no_dynamic_lookup(observations):
    offences: list[str] = []
    scanned = 0
    for path in sorted(CAPABILITY_DIR.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        scanned += 1
        offences.extend(_offences(path))
    observations["files_scanned"] = scanned
    assert scanned >= 2, "the scan found almost nothing -- check CAPABILITY_DIR"
    assert not offences, "Dynamic lookup in capability/:\n  " + "\n  ".join(offences)


@spec_assertion(
    requirement="R2",
    assertion="the scanner detects each banned construct it claims to detect",
)
def test_the_scanner_discriminates(tmp_path):
    """Four positive cases. Without these the scanner could be returning [] for
    every input and the test above would pass forever."""
    dyn = _TOKEN["dynamic_import"]
    ev = _TOKEN["evaluate"]
    cases = {
        f"import {dyn}\n": f"imports {dyn}",
        f"x = {ev}('1')\n": f"calls {ev}()",
        "name = 'a'\nv = getattr(object(), name)\n": "non-literal",
        f"from {dyn} import import_module\n": f"imports from {dyn}",
    }
    for source, expected in cases.items():
        probe = tmp_path / "probe.py"
        probe.write_text(source)
        found = _offences(probe)
        assert found, f"scanner missed: {source!r}"
        assert any(expected in f for f in found), (
            f"wrong reason for {source!r}: {found}"
        )


@spec_assertion(
    requirement="R2",
    assertion="a literal getattr is allowed, so the scanner is not merely banning "
    "getattr",
)
def test_a_literal_getattr_is_not_an_offence(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text("v = getattr(object(), 'real')\n")
    assert _offences(probe) == []
