import json
import logging

from csearch.enrich.qa_reader import ExtractiveQAReader
from csearch.model.context import QueryContext

_log = logging.getLogger(__name__)

# Known page regions, in render order.
_ZONE_ORDER = ("top", "above_results", "sidebar", "below_results", "bottom")


class PresentStage:
    """Hydrates display data and emits layout slots rather than a bare result list."""

    name = "present"

    def __init__(self, qa_reader: ExtractiveQAReader | None = None) -> None:
        self._qa = qa_reader or ExtractiveQAReader()

    def run(self, ctx: QueryContext) -> QueryContext:
        results = ctx.output.results
        if results is None:
            return ctx

        rows = []
        for hit in results.hits:
            row = {"doc_id": hit.doc_id, "score": hit.score}
            raw = hit.fields.get("display_min_s")
            if raw:
                try:
                    display = json.loads(raw)
                except (ValueError, TypeError):
                    display = None
                # A corrupt or non-object payload on ONE document must not blank the
                # whole results page. Degrade that row to id+score and keep going.
                if isinstance(display, dict):
                    row.update(display)
            rows.append(row)

        ctx.output.layout = [
            {
                "slot": "main",
                "type": "product_grid",
                "results": rows,
                "total": results.total,
                "facets": results.facets,
            }
        ]

        # Zones render in a FIXED order, not dict order. Two identical requests
        # must produce the same page; letting insertion order decide would make
        # the banner move depending on which rule the store returned first.
        for zone in _ZONE_ORDER:
            for item in ctx.output.zones.get(zone, []):
                ctx.output.layout.append(
                    {
                        "slot": zone,
                        "type": item["style"],
                        "rule_id": item["rule_id"],
                        "payload": item["payload"],
                    }
                )
        # Any zone a merchandiser invented that is not in _ZONE_ORDER still
        # renders -- after the known ones -- rather than disappearing silently.
        for zone in sorted(set(ctx.output.zones) - set(_ZONE_ORDER)):
            for item in ctx.output.zones[zone]:
                ctx.output.layout.append(
                    {
                        "slot": zone,
                        "type": item["style"],
                        "rule_id": item["rule_id"],
                        "payload": item["payload"],
                    }
                )

        if ctx.output.refinements:
            ctx.output.layout.append(
                {
                    "slot": "refinements",
                    "type": "guided_navigation",
                    # Implicit dimensions are RETURNED but flagged, not dropped.
                    # The client can render them as breadcrumbs; filtering them
                    # out here would make them impossible to explain.
                    "refinements": [r.model_dump() for r in ctx.output.refinements],
                }
            )

        # Smart Snippet extractive QA reader (Phase 3)
        query = ctx.input.raw if ctx.input else ""
        if self._qa.is_question_intent(query) and results.hits:
            top_hit = results.hits[0]
            text_candidates: list[str] = []
            if "desc_en" in top_hit.fields:
                desc_val = top_hit.fields["desc_en"]
                if isinstance(desc_val, list):
                    text_candidates.extend(str(item) for item in desc_val)
                else:
                    text_candidates.append(str(desc_val))
            if not text_candidates:
                if "title_en" in top_hit.fields:
                    text_candidates.append(str(top_hit.fields["title_en"]))
                else:
                    raw_display = top_hit.fields.get("display_min_s")
                    if raw_display:
                        try:
                            d = json.loads(raw_display)
                            if isinstance(d, dict) and "title" in d:
                                text_candidates.append(str(d["title"]))
                        except (ValueError, TypeError) as exc:
                            _log.warning(
                                "present.smart_snippet_display_parse_failed doc_id=%s err=%s",
                                top_hit.doc_id,
                                exc,
                            )
            combined_text = ". ".join(text_candidates)
            snippet = self._qa.extract_snippet(query, top_hit.doc_id, combined_text)
            if snippet:
                ctx.output.layout.insert(
                    0,
                    {
                        "slot": "top",
                        "type": "smart_snippet",
                        "snippet": snippet.to_dict(),
                    },
                )
                ctx.diag.notes["smart_snippet"] = snippet.to_dict()
        return ctx
