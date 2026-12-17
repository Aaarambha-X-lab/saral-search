"""Coveo Query Pipeline (QPL) JSON importer with item-level coverage reporting.

Reads exported Coveo query pipeline statements (featured results / `top`,
ranking expressions, thesaurus `expand`/`replace` rules, and `redirect` triggers)
and maps them onto Anvi's engine-agnostic `Rule` and `SynonymSet` models while
reporting every unsupported QPL expression explicitly in `unmapped`.
"""

from __future__ import annotations

import json
from typing import Any

from csearch.enrich.normalise import normalise_key
from csearch.migrate.algolia import SaasMigrationReport
from csearch.migrate.endeca import Unmapped
from csearch.rules.model import Condition, Effect, Rule, SynonymSet


class CoveoImporter:
    """Pure zero-I/O migration instrument for Coveo Query Pipeline exports."""

    def __init__(self, tenant_id: str) -> None:
        self._tenant_id = tenant_id

    def load(self, pipeline_json: str) -> SaasMigrationReport:
        report = SaasMigrationReport(vendor="coveo", scope=("qpl_statements",))
        try:
            parsed = json.loads(pipeline_json)
        except json.JSONDecodeError as exc:
            raise ValueError(f"could not parse coveo pipeline JSON: {exc}") from exc

        if isinstance(parsed, dict):
            statements = parsed.get("statements") or []
        elif isinstance(parsed, list):
            statements = parsed
        else:
            raise ValueError("coveo pipeline export must be a JSON object or array")

        for idx, stmt in enumerate(statements):
            if not isinstance(stmt, dict):
                continue
            self._convert_statement(idx, stmt, report)
        return report

    def _convert_statement(
        self, idx: int, stmt: dict[str, Any], report: SaasMigrationReport
    ) -> None:
        sid = str(stmt.get("id") or f"coveo-stmt-{idx}")
        feature = str(stmt.get("feature") or "").lower().strip()
        cond, cond_err = self._parse_condition(stmt)
        if cond_err:
            report.unmapped.append(Unmapped(kind="coveo_condition", source=sid, reason=cond_err))
            return

        if feature in ("top", "featured_result", "featured"):
            doc_ids = [
                str(d).strip()
                for d in (stmt.get("doc_ids") or stmt.get("uris") or [])
                if str(d).strip()
            ]
            if not doc_ids:
                report.unmapped.append(
                    Unmapped(
                        kind="coveo_featured_empty",
                        source=sid,
                        reason="featured result statement carries no target `doc_ids` or `uris`",
                    )
                )
                return
            report.rules.append(
                Rule(
                    rule_id=sid,
                    tenant_id=self._tenant_id,
                    conditions=[cond],
                    effects=[Effect(kind="pin", doc_ids=doc_ids)],
                )
            )
            return

        if feature == "ranking":
            field_raw = str(stmt.get("field") or "").lstrip("@").strip()
            value_raw = str(stmt.get("value") or "").strip()
            weight = float(stmt.get("weight", 25))
            if not field_raw or not value_raw:
                report.unmapped.append(
                    Unmapped(
                        kind="coveo_qre_complex",
                        source=sid,
                        reason=(
                            "arbitrary QRE expression without structured "
                            "`field`/`value` cannot be mapped losslessly"
                        ),
                    )
                )
                return
            if weight < 0:
                # Negative Coveo QRE demotes matching records; Anvi `bury` targets doc_ids
                # rather than dynamic field predicates, so report honestly rather than guess.
                report.unmapped.append(
                    Unmapped(
                        kind="coveo_negative_qre",
                        source=sid,
                        reason=(
                            "negative field-level QRE demotion has no "
                            "loss-free field-bury equivalent"
                        ),
                    )
                )
                return
            factor = round(1.0 + min(weight, 200.0) / 50.0, 2)
            report.rules.append(
                Rule(
                    rule_id=sid,
                    tenant_id=self._tenant_id,
                    conditions=[cond],
                    effects=[
                        Effect(
                            kind="boost",
                            field=f"attr_s_{normalise_key(field_raw)}",
                            value=value_raw,
                            factor=factor,
                        )
                    ],
                )
            )
            return

        if feature == "thesaurus":
            mode = str(stmt.get("kind") or "expand_any").lower()
            terms = [str(t).strip() for t in (stmt.get("terms") or []) if str(t).strip()]
            source_term = str(stmt.get("source") or "").strip()
            if mode in ("expand_any", "equivalent") and len(terms) >= 2:
                report.synonyms.append(
                    SynonymSet(
                        set_id=sid,
                        tenant_id=self._tenant_id,
                        terms=terms,
                        expansion="equivalent",
                    )
                )
                return
            if mode in ("expand_one_way", "one_way") and source_term and terms:
                report.synonyms.append(
                    SynonymSet(
                        set_id=sid,
                        tenant_id=self._tenant_id,
                        terms=terms,
                        expansion="one_way",
                        source=source_term,
                    )
                )
                return
            report.unmapped.append(
                Unmapped(
                    kind=f"coveo_thesaurus_{mode}",
                    source=sid,
                    reason=(
                        f"Coveo thesaurus mode {mode!r} (such as destructive `replace` "
                        "token deletion) is not equivalent to Anvi query-side synonym expansion"
                    ),
                )
            )
            return

        if feature in ("trigger", "redirect"):
            target = str(stmt.get("redirect_to") or stmt.get("target") or "").strip()
            if target:
                report.rules.append(
                    Rule(
                        rule_id=sid,
                        tenant_id=self._tenant_id,
                        conditions=[cond],
                        effects=[Effect(kind="redirect", target=target)],
                    )
                )
                return

        report.unmapped.append(
            Unmapped(
                kind=f"coveo_{feature or 'unknown'}",
                source=sid,
                reason=f"Coveo QPL feature {feature!r} has no direct Anvi rule/synonym mapping",
            )
        )

    @staticmethod
    def _parse_condition(stmt: dict[str, Any]) -> tuple[Condition, str | None]:
        match_kind = str(stmt.get("match") or "always").lower()
        query_val = str(stmt.get("query") or "").strip()
        if stmt.get("condition_expr"):
            return Condition(kind="always"), (
                f"Coveo context predicate {stmt['condition_expr']!r} requires "
                "manual profile/page trigger review"
            )
        if not query_val or match_kind == "always":
            return Condition(kind="always"), None
        if match_kind in ("is", "exact"):
            return Condition(kind="query_is", value=query_val), None
        if match_kind in ("contains", "matches"):
            return Condition(kind="query_contains", value=query_val), None
        return Condition(kind="always"), f"unsupported Coveo query match operator {match_kind!r}"
