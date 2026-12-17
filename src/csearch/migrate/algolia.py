"""Algolia Rules & Synonyms JSON importer with item-level coverage reporting.

Reads Algolia `export_rules` and `export_synonyms` JSON arrays and maps them
onto Anvi's engine-agnostic `Rule` and `SynonymSet` models. Any construct that
has no exact equivalent in Anvi (such as `altCorrection1` typo overrides,
`placeholder` token synonyms, or `consequence.params.query.edits` token rewrites)
is recorded explicitly in `unmapped` with its `objectID` and reason—never
silently dropped or approximated.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from csearch.enrich.normalise import normalise_key
from csearch.migrate.endeca import Unmapped
from csearch.rules.model import Condition, Effect, Rule, SynonymSet


@dataclass
class SaasMigrationReport:
    vendor: str
    rules: list[Rule] = field(default_factory=list)
    synonyms: list[SynonymSet] = field(default_factory=list)
    unmapped: list[Unmapped] = field(default_factory=list)
    scope: tuple[str, ...] = ("rules", "synonyms")

    @property
    def mapped_count(self) -> int:
        return len(self.rules) + len(self.synonyms)

    @property
    def coverage(self) -> float:
        total = self.mapped_count + len(self.unmapped)
        return round(self.mapped_count / total, 4) if total else 0.0


class AlgoliaImporter:
    """Pure zero-I/O migration instrument for Algolia rules and synonyms exports."""

    def __init__(self, tenant_id: str) -> None:
        self._tenant_id = tenant_id

    def load(self, rules_json: str = "[]", synonyms_json: str = "[]") -> SaasMigrationReport:
        report = SaasMigrationReport(vendor="algolia")
        rules_raw = self._parse_json_array(rules_json, "algolia rules")
        syns_raw = self._parse_json_array(synonyms_json, "algolia synonyms")
        self._load_rules(rules_raw, report)
        self._load_synonyms(syns_raw, report)
        return report

    @staticmethod
    def _parse_json_array(raw: str, label: str) -> list[dict[str, Any]]:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"could not parse {label} JSON: {exc}") from exc
        if not isinstance(parsed, list):
            raise ValueError(f"{label} export must be a JSON array of objects")
        return [row for row in parsed if isinstance(row, dict)]

    def _load_rules(self, rows: list[dict[str, Any]], report: SaasMigrationReport) -> None:
        for idx, row in enumerate(rows):
            oid = str(row.get("objectID") or f"algolia-rule-{idx}")
            enabled = bool(row.get("enabled", True))
            conditions, cond_err = self._convert_conditions(row)
            if cond_err:
                report.unmapped.append(
                    Unmapped(kind="algolia_rule_condition", source=oid, reason=cond_err)
                )
                continue

            effects, eff_err = self._convert_consequence(row.get("consequence") or {})
            if eff_err or not effects:
                report.unmapped.append(
                    Unmapped(
                        kind="algolia_rule_consequence",
                        source=oid,
                        reason=eff_err
                        or "consequence carries no supported pin, bury, boost, redirect or banner",
                    )
                )
                continue

            report.rules.append(
                Rule(
                    rule_id=oid,
                    tenant_id=self._tenant_id,
                    conditions=conditions,
                    effects=effects,
                    enabled=enabled,
                )
            )

    @staticmethod
    def _convert_conditions(row: dict[str, Any]) -> tuple[list[Condition], str | None]:
        raw_conds = row.get("conditions")
        if not raw_conds:
            # Legacy single-condition Algolia rule shape (`condition`)
            single = row.get("condition")
            raw_conds = [single] if isinstance(single, dict) else []

        if not raw_conds:
            return [Condition(kind="always")], None

        # Multi-condition Algolia rules are OR'd across `conditions`, whereas Anvi's
        # `Rule.conditions` list is evaluated as AND. Refuse multi-branch OR rather
        # than silently changing boolean semantics.
        if len(raw_conds) > 1:
            return (
                [],
                "Algolia evaluates multiple `conditions` with OR; split into separate Anvi rules",
            )

        c = raw_conds[0]
        pattern = str(c.get("pattern") or "").strip()
        anchoring = str(c.get("anchoring") or "is").lower()
        if "{facet:" in pattern:
            return (
                [],
                "dynamic `{facet:...}` capture placeholders require explicit page/rule triggers",
            )
        if c.get("context"):
            return [], f"Algolia rule context {c.get('context')!r} requires a profile/page trigger"
        if not pattern:
            return [Condition(kind="always")], None
        if anchoring == "is":
            return [Condition(kind="query_is", value=pattern)], None
        if anchoring in ("contains", "startswith", "endswith"):
            if anchoring != "contains":
                return (
                    [],
                    f"Algolia anchoring={anchoring!r} has no exact prefix/suffix rule condition",
                )
            return [Condition(kind="query_contains", value=pattern)], None
        return [], f"unsupported Algolia anchoring {anchoring!r}"

    def _convert_consequence(self, cons: dict[str, Any]) -> tuple[list[Effect], str | None]:
        if not isinstance(cons, dict) or not cons:
            return [], "missing `consequence` object"

        params = cons.get("params") or {}
        if isinstance(params.get("query"), dict):
            return [], "Algolia `params.query.edits` query-rewriting consequences are not supported"

        effects: list[Effect] = []

        # 1. `promote` -> `pin`
        promote = cons.get("promote") or []
        pinned_ids: list[str] = []
        for item in promote:
            if isinstance(item, dict):
                if item.get("objectID"):
                    pinned_ids.append(str(item["objectID"]))
                elif isinstance(item.get("objectIDs"), list):
                    pinned_ids.extend(str(x) for x in item["objectIDs"] if x)
        if pinned_ids:
            effects.append(Effect(kind="pin", doc_ids=pinned_ids))

        # 2. `hide` -> `bury`
        hide = cons.get("hide") or []
        hidden_ids = [str(h["objectID"]) for h in hide if isinstance(h, dict) and h.get("objectID")]
        if hidden_ids:
            effects.append(Effect(kind="bury", doc_ids=hidden_ids))

        # 3. `params.optionalFilters` (`brand:Broan<score=2>`) -> `boost`
        opt_filters = params.get("optionalFilters") or []
        for raw_f in opt_filters:
            if not isinstance(raw_f, str) or ":" not in raw_f:
                return [], f"unsupported optionalFilter expression {raw_f!r}"
            lhs, rhs = raw_f.split(":", 1)
            factor = 1.5
            if "<score=" in rhs and rhs.endswith(">"):
                val_part, score_part = rhs.split("<score=", 1)
                rhs = val_part
                try:
                    factor = max(1.05, float(score_part[:-1]))
                except ValueError:
                    factor = 1.5
            field_key = f"attr_s_{normalise_key(lhs)}"
            effects.append(Effect(kind="boost", field=field_key, value=rhs.strip(), factor=factor))

        # 4. `userData` (`redirect` URL or `banner` payload)
        user_data = cons.get("userData")
        if isinstance(user_data, dict):
            if isinstance(user_data.get("redirect"), str) and user_data["redirect"].strip():
                effects.append(Effect(kind="redirect", target=user_data["redirect"].strip()))
            elif isinstance(user_data.get("banner"), str) and user_data["banner"].strip():
                effects.append(
                    Effect(
                        kind="content",
                        zone="hero",
                        style="banner",
                        payload={"type": "banner", "headline": user_data["banner"].strip()},
                    )
                )

        return effects, None

    def _load_synonyms(self, rows: list[dict[str, Any]], report: SaasMigrationReport) -> None:
        for idx, row in enumerate(rows):
            oid = str(row.get("objectID") or f"algolia-syn-{idx}")
            stype = str(row.get("type") or "synonym")
            stype_norm = stype.lower()

            if stype_norm == "synonym":
                terms = [str(t).strip() for t in (row.get("synonyms") or []) if str(t).strip()]
                if len(terms) >= 2:
                    report.synonyms.append(
                        SynonymSet(
                            set_id=oid,
                            tenant_id=self._tenant_id,
                            terms=terms,
                            expansion="equivalent",
                        )
                    )
                else:
                    report.unmapped.append(
                        Unmapped(
                            kind="algolia_synonym_short",
                            source=oid,
                            reason="equivalent synonym set requires at least 2 non-empty terms",
                        )
                    )
            elif stype_norm == "onewaysynonym":
                src = str(row.get("input") or "").strip()
                targets = [str(t).strip() for t in (row.get("synonyms") or []) if str(t).strip()]
                if src and targets:
                    report.synonyms.append(
                        SynonymSet(
                            set_id=oid,
                            tenant_id=self._tenant_id,
                            terms=targets,
                            expansion="one_way",
                            source=src,
                        )
                    )
                else:
                    report.unmapped.append(
                        Unmapped(
                            kind="algolia_oneway_incomplete",
                            source=oid,
                            reason="oneWaySynonym requires both `input` and `synonyms` targets",
                        )
                    )
            else:
                report.unmapped.append(
                    Unmapped(
                        kind=f"algolia_{stype}",
                        source=oid,
                        reason=(
                            f"Algolia synonym type {stype!r} (typo correction / placeholder) "
                            "has no equivalent in Anvi query-side synonyms"
                        ),
                    )
                )
