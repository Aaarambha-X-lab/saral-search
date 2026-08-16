"""Read an Endeca configuration and report what maps.

🔴 The coverage REPORT is the product, not the importer.

The positioning rests on this: "years of merchandising configuration would have
to be rebuilt in a new vendor's model — and the merchandisers who own that
configuration correctly see it as risk with no upside for them. Migrations die
in that room, not in procurement."

A tool that silently drops 30% of that configuration makes the room worse, not
better: the gap is found in production by the merchandiser who trusted it. So
every item that does not map is named, with the source it came from and the
reason it could not be carried, and the percentage is COMPUTED from those two
counts rather than asserted.

⚠️ Scope. This reads dimensions and the thesaurus. Dynamic business rules,
keyword redirects and landing pages are not read yet, and a coverage figure from
this importer therefore describes the part it looked at -- which the report says
in `scope`, so nobody quotes it as the whole migration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from xml.etree import ElementTree

from csearch.enrich.normalise import normalise_key
from csearch.registry.model import AttributeDef, FacetKind
from csearch.rules.model import SynonymSet


@dataclass(frozen=True)
class Unmapped:
    kind: str
    source: str
    reason: str


@dataclass
class CoverageReport:
    attributes: list[AttributeDef] = field(default_factory=list)
    synonyms: list[SynonymSet] = field(default_factory=list)
    # Dimension key -> the value order the merchandiser arranged by hand.
    value_order: dict[str, list[str]] = field(default_factory=dict)
    unmapped: list[Unmapped] = field(default_factory=list)
    scope: tuple[str, ...] = ("dimensions", "thesaurus")

    @property
    def mapped_count(self) -> int:
        return len(self.attributes) + len(self.synonyms)

    @property
    def coverage(self) -> float:
        """Mapped over everything found. 0.0 for an empty configuration, which
        is honest: nothing was carried across because nothing was there."""
        total = self.mapped_count + len(self.unmapped)
        return round(self.mapped_count / total, 4) if total else 0.0


class EndecaImporter:
    def __init__(self, tenant_id: str) -> None:
        self._tenant_id = tenant_id

    def load(self, dimensions: str, thesaurus: str) -> CoverageReport:
        report = CoverageReport()
        self._load_dimensions(self._parse(dimensions, "dimensions"), report)
        self._load_thesaurus(self._parse(thesaurus, "thesaurus"), report)
        return report

    @staticmethod
    def _parse(xml: str, what: str):
        """Refuse rather than half-import.

        A migration that imports the readable half leaves the merchandiser
        unable to tell WHICH half, which is worse than one that stops.
        """
        try:
            return ElementTree.fromstring(xml)
        except ElementTree.ParseError as exc:
            raise ValueError(f"could not parse the {what} file: {exc}") from exc

    # ---------- dimensions -> attribute definitions ----------

    def _load_dimensions(self, root, report: CoverageReport) -> None:
        for dimension in root.iter("DIMENSION"):
            name = dimension.get("NAME")
            if not name:
                report.unmapped.append(Unmapped(
                    kind="dimension_unnamed",
                    source=f"DIMENSION ID={dimension.get('ID', '?')}",
                    reason="the dimension has no NAME, so it has no registry key",
                ))
                continue

            values = [v.get("NAME") for v in dimension.iter("DIMENSION_VALUE")
                      if v.get("NAME")]
            # normalise_key, the same function ingestion uses. An imported
            # dimension and a fed attribute must land on the SAME key, or the
            # workbench shows two entries that look identical.
            key = normalise_key(name)

            report.attributes.append(AttributeDef(
                tenant_id=self._tenant_id,
                key=key,
                display_name={"en-US": name},
                facetable=True,
                facet_kind=(FacetKind.RANGE
                            if dimension.get("TYPE") == "range"
                            else FacetKind.TERMS),
                # Sized to what the dimension actually held. The default of 10
                # would silently truncate a 40-value dimension, and the
                # merchandiser would see a shorter facet than they had.
                facet_limit=max(10, len(values)),
            ))
            if values:
                # Order is merchandising work somebody did by hand. Carried
                # across explicitly, because nothing else would preserve it.
                report.value_order[key] = values

    # ---------- thesaurus -> synonyms, where it can ----------

    def _load_thesaurus(self, root, report: CoverageReport) -> None:
        for index, entry in enumerate(root.iter("THESAURUS_ENTRY")):
            kind = (entry.get("TYPE") or "equivalent").lower()
            forms = [f.text.strip() for f in entry.iter("THESAURUS_FORM")
                     if f.text]
            source = next((f.text.strip() for f in entry.iter("THESAURUS_FORM_FROM")
                           if f.text), None)
            targets = [f.text.strip() for f in entry.iter("THESAURUS_FORM_TO")
                       if f.text]

            if kind == "equivalent" and len(forms) >= 2:
                report.synonyms.append(SynonymSet(
                    set_id=f"endeca-{index}", tenant_id=self._tenant_id,
                    terms=forms, expansion="equivalent",
                ))
            elif kind == "oneway" and source and targets:
                report.synonyms.append(SynonymSet(
                    set_id=f"endeca-{index}", tenant_id=self._tenant_id,
                    terms=targets, expansion="one_way", source=source,
                ))
            elif kind in ("broader", "narrower"):
                # 🔴 We have synonyms only: equivalent sets and one-way
                # expansion. Importing "brogues -> footwear" as a one-way
                # synonym would make every search for brogues also return
                # wellingtons -- adjacent, wrong, and discovered in production.
                report.unmapped.append(Unmapped(
                    kind=f"thesaurus_{kind}",
                    source=f"{source or '?'} -> {', '.join(targets) or '?'}",
                    reason=(
                        f"Endeca's {kind} relation has no equivalent here. Anvi "
                        "has synonyms only -- equivalent sets and one-way "
                        "expansion -- and a thesaurus hierarchy is roadmap, not "
                        "shipping. Importing it as a synonym would broaden every "
                        "search for the narrower term to the whole parent."
                    ),
                ))
            else:
                report.unmapped.append(Unmapped(
                    kind="thesaurus_unreadable",
                    source=f"THESAURUS_ENTRY #{index} TYPE={kind}",
                    reason="the entry has neither two equivalent forms nor a "
                           "from/to pair, so there is nothing to expand",
                ))
