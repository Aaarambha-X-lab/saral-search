"""Which indexed fields does the SYSTEM actually read?

The audit behind a defect class. `exclude_from_search_b` was declared
`indexed="true"` **"because it is filtered on"** and nothing filtered on it, so
a merchandiser's hidden product came back from search. `desc_en` was indexed,
populated, measured at +0.042 nDCG@10 -- and not searched, so the measured win
sat inert while a commit message claimed it.

Both are the same shape: a field whose stated purpose was never implemented.
The capability manifest proves a field REACHES the index; this asks whether
anything READS it.

    uv run python tools/field_usage.py
"""

import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from csearch.capability.contract import emitted_field_flags  # noqa: E402
from csearch.index.solr import SolrAdapter  # noqa: E402

SRC = ROOT / "src" / "csearch"
COLLECTION = "catalog_esci_v1"

# mapping.py WRITES every field, so it can never distinguish a field that is
# read from one that is merely produced.
WRITERS = {"mapping.py", "reference_document.py"}

# Dynamic-field instances. The registry names them at runtime, so a literal
# would be wrong -- their reader is the registry, not a string in the source.
DYNAMIC = ("attr_", "pos_i_", "price_grp_f_", "price_flt_f_")


def code_strings(text: str) -> list[str]:
    """Every string CONSTANT in a module, excluding docstrings.

    Not a regex over raw source. A field name lives INSIDE Solr syntax --
    `"-effective_from:[NOW TO *]"` -- so requiring it to be quote-delimited
    reports a field that IS used as unused, which is how this scan first
    misjudged the effectivity filter.

    Docstrings are excluded deliberately: a field named only in prose is
    documented, not read, and this audit exists because those two look identical
    from the outside.
    """
    tree = ast.parse(text)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef
                      | ast.AsyncFunctionDef):
            doc = ast.get_docstring(node, clean=False)
            if doc:
                docstrings.add(doc)
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and n.value not in docstrings]


def sources() -> dict[str, list[str]]:
    """Keyed by RELATIVE PATH. There are several schema.py files, and keying by
    name collapsed them into one so a field read in fragments/schema.py looked
    unread."""
    return {p.relative_to(SRC).as_posix(): code_strings(p.read_text())
            for p in SRC.rglob("*.py") if p.name not in WRITERS}


def readers_of(name: str, scanned: dict) -> list[str]:
    return sorted({path for path, constants in scanned.items()
                   if any(name in c for c in constants)})


def main() -> int:
    parts = SolrAdapter("http://localhost:8983/solr")._field_flags(COLLECTION)
    flags = emitted_field_flags(*parts)
    scanned = sources()

    unread = []
    print(f"{'field':26} {'I·S·D':8} read by")
    print("-" * 78)
    for name, f in sorted(flags.items()):
        if not f.indexed:
            continue
        isd = (f"{'y' if f.indexed else 'n'}·{'y' if f.stored else 'n'}"
               f"·{'y' if f.doc_values else 'n'}")
        where = readers_of(name, scanned)
        if where:
            print(f"{name:26} {isd:8} {', '.join(where[:3])}")
        elif name.startswith(DYNAMIC):
            print(f"{name:26} {isd:8} (dynamic — named by the registry)")
        else:
            unread.append(name)
            print(f"{name:26} {isd:8} 🔴 NOTHING")

    if not unread:
        print("\nEvery indexed field has a reader.")
        return 0

    print(f"\n{len(unread)} indexed fields are read by no module in src/:\n")
    for name in unread:
        print(f"  - {name}")
    print("\nEach is one of three things, and the difference matters:")
    print("  a FEATURE NOT WIRED    -- like desc_en: indexed, populated, and")
    print("                            never searched, so its measured value")
    print("                            is not live")
    print("  b CLIENT-ONLY          -- reachable through /search filters and")
    print("                            never used by the system itself")
    print("  c DEAD WEIGHT          -- paying index cost for nothing; stop")
    print("                            indexing it")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
