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

import pathlib
import re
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


def readers_of(name: str, sources: dict) -> list[str]:
    pattern = re.compile(rf'["\']{re.escape(name)}["\']')
    return sorted({path for path, text in sources.items() if pattern.search(text)})


def main() -> int:
    parts = SolrAdapter("http://localhost:8983/solr")._field_flags(COLLECTION)
    flags = emitted_field_flags(*parts)
    sources = {p.relative_to(SRC).as_posix(): p.read_text()
               for p in SRC.rglob("*.py") if p.name not in WRITERS}

    unread = []
    print(f"{'field':26} {'I·S·D':8} read by")
    print("-" * 78)
    for name, f in sorted(flags.items()):
        if not f.indexed:
            continue
        isd = (f"{'y' if f.indexed else 'n'}·{'y' if f.stored else 'n'}"
               f"·{'y' if f.doc_values else 'n'}")
        where = readers_of(name, sources)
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
