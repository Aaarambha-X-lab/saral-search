"""Module boundaries are an architectural claim. Without a test they are a diagram.

model/    pure data, no I/O, depends on nothing
fragments/ owns Postgres, must not know about Solr
index/    owns Solr, must not know about Postgres
query/    orchestrates, must not import either datastore directly
"""

import ast
import pathlib

SRC = pathlib.Path(__file__).parent.parent / "src" / "csearch"

FORBIDDEN = {
    "model": ("csearch.index", "csearch.fragments", "csearch.query", "csearch.enrich",
              "sqlalchemy", "httpx"),
    "fragments": ("csearch.index", "csearch.query", "httpx"),
    "index": ("csearch.fragments", "csearch.query", "sqlalchemy"),
    "query": ("csearch.fragments", "sqlalchemy"),
    "enrich": ("csearch.fragments", "csearch.index", "csearch.query", "sqlalchemy", "httpx"),
}


def _imports(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text())
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_module_boundaries_hold():
    violations = []
    for package, forbidden in FORBIDDEN.items():
        for path in (SRC / package).rglob("*.py"):
            for imported in _imports(path):
                for bad in forbidden:
                    if imported == bad or imported.startswith(bad + "."):
                        rel = path.relative_to(SRC.parent.parent)
                        violations.append(f"{rel} imports {imported} (forbidden in {package}/)")
    assert not violations, "Layering violations:\n" + "\n".join(violations)
