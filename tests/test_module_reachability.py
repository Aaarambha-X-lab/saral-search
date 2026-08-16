"""A module with no caller outside its own tests is not a feature.

On 2026-08-16 six modules were written, tested and committed, and every one had
ZERO callers in production code: normalise, derive, classify, fast_lane,
relations and SolrAdapter.atomic_update. Lane A ran eight steps while the
pipeline document said twelve.

That is the capability manifest's defect one level up. The manifest proves a
FIELD reaches the index; this proves a MODULE reaches production.
"""

import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "csearch"
# tools/ are real entry points an operator runs, so a module reached only from
# one IS reachable -- ops/bin/*.sh invoke them. They are scanned as CALLERS and
# not as modules, because a tool is the end of a chain rather than a link in it.
TOOLS = ROOT / "tools"

# Reached by import machinery, framework dispatch or a shell script rather than
# by a Python caller. Each needs a reason, exactly like KNOWN_UNINDEXED.
NO_CALLER_EXPECTED = {
    "__init__",       # package markers
    "schema",         # table definitions, imported for their side effect
    "app",            # the ASGI entry point; uvicorn imports it
    "settings",       # read through Services
    "enums",          # pure data
    # Django finds these by convention, not by import: migrations are discovered
    # by name inside a migrations/ package, and AppConfig is named as a string
    # in INSTALLED_APPS.
    "apps",
    "0001_initial",
}


def _module_name(path: pathlib.Path) -> str:
    return path.stem


def _imported_names(tree: ast.AST) -> set[str]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[-1])
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.Import):
            for a in node.names:
                found.add(a.name.split(".")[-1])
    return found


def test_every_module_is_reachable_from_production_code():
    modules = {_module_name(p): p for p in SRC.rglob("*.py")}
    referenced: set[str] = set()
    for path in [*SRC.rglob("*.py"), *TOOLS.glob("*.py")]:
        tree = ast.parse(path.read_text())
        for name in _imported_names(tree):
            if name != _module_name(path):
                referenced.add(name)

    orphans = sorted(
        name for name in modules
        if name not in referenced and name not in NO_CALLER_EXPECTED
    )
    assert not orphans, (
        f"these modules have no importer in src/: {orphans}. A module that only "
        "its own tests reach is not a feature -- the code exists, the tests "
        "pass, and production never runs it. Either wire it up, or add it to "
        "NO_CALLER_EXPECTED with the reason it is reached another way."
    )


def test_the_check_can_actually_fail():
    """A guard on the guard. If the walk found no modules, the assertion above
    would pass vacuously."""
    modules = list(SRC.rglob("*.py"))
    assert len(modules) > 20, f"only {len(modules)} modules scanned"
