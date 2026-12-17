#!/usr/bin/env python3
"""Unified migration coverage calculator across Endeca, Algolia, and Coveo exports.

Examples:
  uv run python tools/migration_coverage.py --vendor endeca \
    --dimensions dim.xml --thesaurus thes.xml
  uv run python tools/migration_coverage.py --vendor algolia --rules rules.json --synonyms syns.json
  uv run python tools/migration_coverage.py --vendor coveo --pipeline qpl.json
"""

from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from csearch.migrate.algolia import AlgoliaImporter  # noqa: E402
from csearch.migrate.coveo import CoveoImporter  # noqa: E402
from csearch.migrate.endeca import EndecaImporter  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vendor", choices=("endeca", "algolia", "coveo"), required=True)
    parser.add_argument("--tenant", default="preview")
    parser.add_argument("--dimensions", type=pathlib.Path)
    parser.add_argument("--thesaurus", type=pathlib.Path)
    parser.add_argument("--rules", type=pathlib.Path)
    parser.add_argument("--synonyms", type=pathlib.Path)
    parser.add_argument("--pipeline", type=pathlib.Path)
    args = parser.parse_args()

    if args.vendor == "endeca":
        if not args.dimensions or not args.thesaurus:
            parser.error("--vendor endeca requires --dimensions and --thesaurus")
        rep = EndecaImporter(args.tenant).load(
            args.dimensions.read_text(encoding="utf-8"),
            args.thesaurus.read_text(encoding="utf-8"),
        )
    elif args.vendor == "algolia":
        rules_txt = args.rules.read_text(encoding="utf-8") if args.rules else "[]"
        syns_txt = args.synonyms.read_text(encoding="utf-8") if args.synonyms else "[]"
        rep = AlgoliaImporter(args.tenant).load(rules_txt, syns_txt)
    else:
        if not args.pipeline:
            parser.error("--vendor coveo requires --pipeline")
        rep = CoveoImporter(args.tenant).load(args.pipeline.read_text(encoding="utf-8"))

    print(f"{args.vendor.upper()} migration coverage: {rep.coverage:.1%}")
    print(f"  carried across : {rep.mapped_count}")
    print(f"  unmapped items : {len(rep.unmapped)}")
    for item in rep.unmapped:
        print(f"    - [{item.kind}] {item.source}: {item.reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
