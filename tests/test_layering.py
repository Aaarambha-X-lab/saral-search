"""Module boundaries are an architectural claim. Without a test they are a diagram.

model/    pure data, no I/O, depends on nothing
fragments/ owns Postgres, must not know about Solr
index/    owns Solr, must not know about Postgres
query/    orchestrates, must not import either datastore directly
"""

import ast
import pathlib

SRC = pathlib.Path(__file__).parent.parent / "src" / "csearch"

# NOTE: `api` is deliberately ABSENT from this map. It is the composition root
# -- the one module whose job is to know about Postgres, Solr, rules and the
# pipeline at once. Adding it here would forbid it from doing the only thing it
# does. The omission is intentional; please do not "fix" it.
FORBIDDEN = {
    "model": ("csearch.index", "csearch.fragments", "csearch.query", "csearch.enrich",
              "sqlalchemy", "httpx"),
    "fragments": ("csearch.index", "csearch.query", "httpx"),
    "index": ("csearch.fragments", "csearch.query", "sqlalchemy"),
    "query": ("csearch.fragments", "sqlalchemy"),
    "enrich": ("csearch.fragments", "csearch.index", "csearch.query", "sqlalchemy", "httpx"),
    # Rules must be ENGINE-AGNOSTIC -- that is the whole argument against putting
    # merchandising inside the engine (spec 6). A rule that imported Solr would
    # die on an engine swap.
    "rules": ("csearch.index", "csearch.query", "httpx", "sqlalchemy"),
    # The attribute registry must be ENGINE-AGNOSTIC for the same reason rules/
    # is: attribute policy that imported Solr would die on an engine swap. Only
    # its store and table may speak SQL.
    "registry": ("csearch.index", "csearch.query", "httpx", "sqlalchemy"),
    # The migration instruments read another vendor's configuration and emit OUR
    # models. They must not reach the engine or the database: an importer that
    # could write directly is an importer whose coverage report can disagree
    # with what it actually did.
    "migrate": ("csearch.index", "csearch.query", "csearch.fragments",
                "httpx", "sqlalchemy"),
    # nav/ is pure computation over facet counts. It has NO exemptions below,
    # and if one ever seems necessary the design has gone wrong.
    "nav": ("csearch.index", "csearch.fragments", "csearch.query", "sqlalchemy", "httpx"),
    # experience/ is cartridge and page DATA plus its registry. It must not
    # reach the engine, the pipeline or the rule engine. Only its store and
    # table may speak SQL -- the same arrangement as rules/, and for the same
    # reason: "the page model knows nothing about storage" has to be a checked
    # statement rather than a hope.
    "experience": ("csearch.index", "csearch.query", "csearch.rules",
                   "csearch.fragments", "httpx", "sqlalchemy"),
    # workbench/ is the Wagtail admin shell. It is NOT a second composition root:
    # exactly one module in it may reach into csearch, and everything else goes
    # through that. A view that built its own store would be the second write
    # path all over again -- which is the defect this whole screen set began by
    # fixing.
    #
    # It is also forbidden from speaking SQL or HTTP directly. The workbench asks
    # csearch for data; it does not fetch its own.
    #
    # NOTE the precision on rules/: the STORE and the ENGINE are banned, the
    # MODEL is not. The workbench EDITS synonyms, so it legitimately constructs a
    # SynonymSet -- exactly as it constructs a Page from experience/model. Banning
    # `csearch.rules` wholesale was inconsistent with that and forced an
    # exemption, which would have hidden the real rule instead of stating it.
    "workbench": ("csearch.api", "csearch.index", "csearch.fragments",
                  "csearch.rules.store", "csearch.rules.engine",
                  "sqlalchemy", "httpx"),
    # auth/ is credentials and permission checks. It must not know about the
    # engine, the pipeline, merchandising or pages -- an authorisation decision
    # that depended on a search result would be impossible to reason about, and
    # impossible to audit. Only its store and table may speak SQL, the same
    # arrangement as rules/ and experience/.
    "auth": ("csearch.index", "csearch.query", "csearch.rules",
             "csearch.fragments", "csearch.experience", "csearch.api",
             "httpx", "sqlalchemy"),
}

# (module path relative to src/csearch, import) pairs that are allowed despite
# the package-level ban. Keep this list SHORT: each entry is a hole in a claim.
EXEMPT = {
    # Only the store and its table may speak SQL. Forbidding sqlalchemy across
    # rules/ and then exempting exactly these two is what makes "the engine
    # knows nothing about storage" a checked statement rather than a hope.
    ("registry/store.py", "sqlalchemy"),
    ("registry/schema.py", "sqlalchemy"),
    ("registry/schema.py", "csearch.fragments"),
    ("rules/store.py", "sqlalchemy"),
    ("rules/schema.py", "sqlalchemy"),
    ("rules/schema.py", "csearch.fragments"),
    ("experience/store.py", "sqlalchemy"),
    ("experience/schema.py", "sqlalchemy"),
    ("experience/schema.py", "csearch.fragments"),
    # The ONE bridge from the workbench into csearch. Every view goes through
    # this, so there is a single place to audit what the admin can reach.
    ("workbench/services.py", "csearch.api"),
    ("auth/store.py", "sqlalchemy"),
    ("auth/schema.py", "sqlalchemy"),
    ("auth/schema.py", "csearch.fragments"),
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
            module = path.relative_to(SRC).as_posix()
            for imported in _imports(path):
                for bad in forbidden:
                    if imported == bad or imported.startswith(bad + "."):
                        if (module, bad) in EXEMPT:
                            continue
                        rel = path.relative_to(SRC.parent.parent)
                        violations.append(f"{rel} imports {imported} (forbidden in {package}/)")
    assert not violations, "Layering violations:\n" + "\n".join(violations)
