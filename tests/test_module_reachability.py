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
    "__init__",       # package markers, matched by suffix below
    "schema",         # table definitions, imported for their side effect
    "app",            # the ASGI entry point; uvicorn imports it
    "settings",       # read through Services
    "enums",          # pure data
    # Django finds these by convention, not by import: migrations are discovered
    # by name inside a migrations/ package, and AppConfig is named as a string
    # in INSTALLED_APPS.
    "apps",
    "0001_initial",
    # ROOT_URLCONF and the ASGI entry point are named as STRINGS in settings and
    # in the uvicorn invocation, so no Python file imports them.
    "urls",
    "asgi",
    # Reached from ops/, not from src/: ops/bin/partition-impressions.py runs it
    # from cron and ops/bin/init-db.sh calls it after create_all.
    #
    # 🔴 It must NOT be reachable from the request path. Creating a partition is
    # DDL and takes an ACCESS EXCLUSIVE lock on the parent, blocking every
    # concurrent insert -- a shopper's search must never be the thing that does
    # that. So "no importer in src/" is the CORRECT state here, not an oversight.
    "retention",
}


def _module_name(path: pathlib.Path) -> str:
    """The DOTTED path, not the filename.

    Keying by stem let three modules named engine.py collapse into one, so
    rules/engine and nav/engine (both imported) masked recommend/engine, which
    nothing imported at all. The guard written to catch unreachable modules was
    fooled by a name collision -- the same bug already fixed in the field-usage
    scan, in a different file, hours earlier.
    """
    return ".".join(path.relative_to(SRC).with_suffix("").parts)


def _imported_names(tree: ast.AST) -> set[str]:
    """Dotted module paths, relative to csearch, that this file imports."""
    found = set()

    def add(dotted: str) -> None:
        if dotted.startswith("csearch."):
            found.add(dotted[len("csearch."):])

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            add(node.module)
            # `from csearch.recommend import engine` imports a MODULE by name.
            for alias in node.names:
                add(f"{node.module}.{alias.name}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                add(alias.name)
    return found


def test_every_module_is_reachable_from_production_code():
    modules = {_module_name(p): p for p in SRC.rglob("*.py")}
    referenced: set[str] = set()
    for path in [*SRC.rglob("*.py"), *TOOLS.glob("*.py")]:
        # A module importing itself proves nothing, so its own dotted name is
        # excluded -- but only src files HAVE one; tools live outside the
        # package and are pure callers.
        own = _module_name(path) if path.is_relative_to(SRC) else None
        for name in _imported_names(ast.parse(path.read_text())):
            if name != own:
                referenced.add(name)

    def exempt(dotted: str) -> bool:
        return dotted.split(".")[-1] in NO_CALLER_EXPECTED

    orphans = sorted(
        name for name in modules
        if name not in referenced and not exempt(name)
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
