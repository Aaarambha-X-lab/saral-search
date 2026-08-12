from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import Fragment
from csearch.model.document import (
    CPD,
    AvailabilityBlock,
    Content,
    Eligibility,
    Identity,
    Price,
    Scope,
)
from csearch.model.enums import Availability, Domain, RecordType
from csearch.model.hashing import compute_content_hash, compute_media_hash


class Assembler:
    """Merges domain fragments into one canonical document."""

    def __init__(self, precedence: PrecedenceConfig) -> None:
        self._precedence = precedence

    def assemble(
        self, tenant_id: str, resolution_key: str, frags: list[Fragment]
    ) -> CPD | None:
        catalog = self._precedence.winner(Domain.CATALOG, frags)
        if catalog is None:
            return None  # orphan — no catalog fragment, no document

        p = catalog.payload
        doc = CPD(
            identity=Identity(
                record_type=RecordType(p["record_type"]),
                product_id=p["product_id"],
                variant_id=p.get("variant_id"),
                sku=p["sku"],
                rollup_key=p.get("rollup_key"),
                gtin=p.get("gtin"),
            ),
            scope=Scope(
                tenant_id=tenant_id,
                site_id=p["site_id"],
                catalog_id=p["catalog_id"],
                locale=p["locale"],
            ),
            content=Content(
                title=p["title"],
                brand=p.get("brand"),
                short_desc=p.get("short_desc", {}),
                long_desc=p.get("long_desc", {}),
            ),
        )
        provenance = {Domain.CATALOG.value: catalog.source_id}

        price_frag = self._precedence.winner(Domain.PRICE, frags)
        if price_frag:
            doc.prices = [Price(**pr) for pr in price_frag.payload.get("prices", [])]
            provenance[Domain.PRICE.value] = price_frag.source_id

        inv_frag = self._precedence.winner(Domain.INVENTORY, frags)
        if inv_frag:
            ip = inv_frag.payload
            doc.availability = AvailabilityBlock(
                status=Availability(ip.get("status", "in_stock")),
                inventory_total=ip.get("inventory_total", 0),
                inventory_by_location=ip.get("inventory_by_location", {}),
            )
            provenance[Domain.INVENTORY.value] = inv_frag.source_id

        ent_frag = self._precedence.winner(Domain.ENTITLEMENT, frags)
        if ent_frag:
            doc.eligibility = Eligibility(
                entitlement_tokens=ent_frag.payload.get("entitlement_tokens", ["public"])
            )
            provenance[Domain.ENTITLEMENT.value] = ent_frag.source_id

        doc.meta.provenance = provenance
        doc.meta.content_hash = compute_content_hash(doc)
        doc.meta.media_hash = compute_media_hash(doc)
        return doc
