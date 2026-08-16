"""Lane B: price and stock, at minutes-to-seconds rather than a rebuild.

Four steps, not twelve. It skips orphan parking, precedence merge, enrichment
and the blue/green build, because none of them apply to a number changing on an
existing document -- and running them would make the fast lane as slow as the
catalogue lane, which is the whole reason it exists.

What makes this safe to build now
---------------------------------
`SolrAdapter.patch()` refuses any field that is not in-place updatable. Before
that guard, a Lane B write naming an indexed field would make Solr reconstruct
the document and silently drop `title_es`, `brand_text`, `attr_t_*` and
`exclude_from_search_b` -- damage landing on fields the caller never mentioned,
so it could not be noticed at the call site.

🔴 The monotonic guard is NOT optional here. DeepSeek's review was explicit that
no lane may skip it, and a stale price replaying over a current one is a
customer-visible error that nothing downstream would catch.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from csearch.index.solr import NotInPlaceUpdatableError, SolrAdapter

# The only fields Lane B may write. Kept as an explicit list rather than
# "whatever is in-place updatable", because manual_boost_f and nterms_i are also
# docValues-only and a price feed has no business touching either.
FAST_LANE_FIELDS = frozenset({
    "inv_total_i",
    "views_30d_i",
    "variant_rank_i",
    "parent_rep_score_f",
})

# price_grp_f_<group> is dynamic, so it cannot be enumerated.
FAST_LANE_PREFIXES = ("price_grp_f_",)


@dataclass
class FastLaneReport:
    applied: int = 0
    dropped_stale: int = 0
    rejected: list[dict] = field(default_factory=list)


class FastLane:
    """Step 1 receive/validate, 2 monotonic guard, 3 identity, 4 in-place write."""

    def __init__(self, adapter: SolrAdapter, collection: str) -> None:
        self._adapter = adapter
        self._collection = collection
        # doc_id -> highest source_version applied. In-process, which is a real
        # limitation: N workers keep N high-water marks, so a stale replay can
        # still land through a different worker. Postgres-backed is the correct
        # home; this is honest about being a single-process guard.
        self._high_water: dict[str, int] = {}

    def apply(self, updates: list[dict]) -> FastLaneReport:
        report = FastLaneReport()
        for update in updates:
            try:
                doc_id = update["doc_id"]
                version = int(update["source_version"])
                fields = update["fields"]
                if not isinstance(fields, dict) or not fields:
                    raise ValueError("fields must be a non-empty object")
                self._validate_fields(fields)
            except (KeyError, TypeError, ValueError) as exc:
                # Per RECORD, not per batch: one malformed row must not lose the
                # good rows beside it in the same push.
                report.rejected.append(
                    {"doc_id": str(update.get("doc_id")), "reason": str(exc)}
                )
                continue

            # Step 2. `<=` not `<`: replaying the SAME version is a replay.
            if version <= self._high_water.get(doc_id, -1):
                report.dropped_stale += 1
                continue

            try:
                self._adapter.patch(doc_id, fields, self._collection)
            except NotInPlaceUpdatableError as exc:
                # The guard fired. Report it rather than swallowing it: a fast
                # lane silently falling back to a full update is how a rebuild
                # ends up running once per inventory tick.
                report.rejected.append({"doc_id": doc_id, "reason": str(exc)})
                continue

            self._high_water[doc_id] = version
            report.applied += 1
        return report

    @staticmethod
    def _validate_fields(fields: dict) -> None:
        for name in fields:
            if name in FAST_LANE_FIELDS:
                continue
            if any(name.startswith(p) for p in FAST_LANE_PREFIXES):
                continue
            raise ValueError(
                f"{name!r} is not a fast-lane field. Lane B writes stock, price "
                "and popularity only; anything else belongs in the catalogue "
                "lane, which reprojects the whole document"
            )
