"""Lane C: relations, driven by dependency changes rather than by a clock.

Two jobs, and fitment is NOT one of them (parked 2026-08-15, auto parts out of
scope). What remains is small and well understood:

  bundle availability      a component running out makes the bundle unbuyable
  variant group membership a new variant changes its group's swatch set

🔴 The boundary rule. A bundle is patched when a component CROSSES the zero
boundary, not on every stock tick. Stock changes constantly; buyability changes
rarely. Patching per tick would turn a relation lane into a rewrite of the
catalogue and would put Lane C's atomic updates -- which reconstruct documents
-- on the hot path.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from csearch.index.solr import SolrAdapter
from csearch.model.enums import Availability


@dataclass
class RelationReport:
    bundles_patched: int = 0
    boundary_crossings: int = 0
    ticks_ignored: int = 0
    rejected: list[dict] = field(default_factory=list)


class RelationLane:
    """Dependency-driven. Nothing here runs on a schedule."""

    def __init__(self, adapter: SolrAdapter, collection: str,
                 dependencies, tenant_id: str) -> None:
        self._adapter = adapter
        self._collection = collection
        # A BundleDependencyStore. Postgres, because the dependencies outlive
        # any process and a restart must not forget which bundles a component
        # belongs to.
        #
        # The BOUNDARY state below stays in memory on purpose: after a restart
        # there is no previous side of the boundary, which is exactly why an
        # unseeded component does not patch. Persisting it would make a cold
        # start patch the whole bundle catalogue.
        self._dependencies = dependencies
        self._tenant_id = tenant_id
        # Last known in-stock state per component. The boundary rule needs the
        # PREVIOUS side of the boundary, not the current quantity.
        self._in_stock: dict[str, bool] = {}

    def seed(self, component_id: str, in_stock: bool) -> None:
        """Record a component's current side of the boundary without acting.

        Needed because the first event for a component would otherwise always
        look like a crossing, and a cold start would patch every bundle in the
        catalogue.
        """
        self._in_stock[component_id] = in_stock

    def on_stock_change(self, component_id: str, quantity: int) -> RelationReport:
        report = RelationReport()
        now_in_stock = quantity > 0
        was_in_stock = self._in_stock.get(component_id)

        self._in_stock[component_id] = now_in_stock

        if was_in_stock is None or was_in_stock == now_in_stock:
            # Not a crossing. Stock moves constantly; buyability rarely.
            report.ticks_ignored = 1
            return report

        report.boundary_crossings = 1
        status = (Availability.IN_STOCK if now_in_stock
                  else Availability.OUT_OF_STOCK)

        for bundle_id in self._dependencies.bundles_for(self._tenant_id, component_id):
            try:
                # A full atomic update, not a patch: availability_s is indexed
                # and cannot be written in place. Safe only because no schema
                # field is destroyed by reconstruction any more.
                self._adapter.atomic_update(
                    bundle_id, {"availability_s": status.value}, self._collection
                )
            except Exception as exc:  # noqa: BLE001 -- report, do not lose the batch
                report.rejected.append({"doc_id": bundle_id, "reason": str(exc)})
                continue
            report.bundles_patched += 1
        return report
