"""Print what an Endeca configuration would carry across, and what would not.

    uv run python tools/endeca_coverage.py <dimensions.xml> <thesaurus.xml>

🔴 This is the migration conversation, not a diagnostic. The product document
says the importer exists to print a coverage number; this is that number, and
every item it could not map is named with its source and the reason -- because a
percentage a merchandiser cannot trace back to a line in their own configuration
is a percentage they will not trust.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from csearch.migrate.endeca import EndecaImporter  # noqa: E402


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2

    dimensions = pathlib.Path(sys.argv[1]).read_text()
    thesaurus = pathlib.Path(sys.argv[2]).read_text()
    report = EndecaImporter(tenant_id="preview").load(dimensions, thesaurus)

    print(f"Endeca configuration coverage — {report.coverage:.1%}")
    print(f"scope: {', '.join(report.scope)}")
    print("⚠️  dynamic business rules, keyword redirects and landing pages are "
          "NOT read yet, so this describes the part that was looked at.\n")

    print(f"CARRIED ACROSS ({report.mapped_count})")
    for attr in report.attributes:
        values = report.value_order.get(attr.key, [])
        order = f", {len(values)} values in the merchandiser's order" if values else ""
        print(f"  dimension  {attr.key:24} {attr.facet_kind.value} facet{order}")
    for syn in report.synonyms:
        if syn.expansion == "one_way":
            print(f"  thesaurus  {syn.source} -> {', '.join(syn.terms)} (one way)")
        else:
            print(f"  thesaurus  {' = '.join(syn.terms)}")

    if not report.unmapped:
        print("\nNothing was dropped.")
        return 0

    print(f"\nNOT CARRIED ACROSS ({len(report.unmapped)})")
    for item in report.unmapped:
        print(f"  {item.kind}")
        print(f"    from   {item.source}")
        print(f"    why    {item.reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
