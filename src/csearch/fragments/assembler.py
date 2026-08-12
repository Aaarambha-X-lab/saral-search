from csearch.fragments.precedence import PrecedenceConfig
from csearch.fragments.store import Fragment
from csearch.model.document import (
    CPD,
    Attribute,
    AvailabilityBlock,
    Content,
    Eligibility,
    Identity,
    Image,
    Price,
    Scope,
    Signals,
    Taxonomy,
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
                manufacturer=p.get("manufacturer"),
                short_desc=p.get("short_desc", {}),
                long_desc=p.get("long_desc", {}),
                features=p.get("features", []),
            ),
            # Attributes and taxonomy come off the CATALOG payload and were
            # dropped here until 2026-08-12. Nothing errored: documents indexed
            # cleanly and every attr_s_* and category facet returned an empty
            # list, on all 4,998 products.
            attributes=[Attribute(**a) for a in p.get("attributes", [])],
            taxonomy=Taxonomy(
                primary_category=p.get("primary_category"),
                category_paths=p.get("category_paths", []),
                position_in_category=p.get("position_in_category", {}),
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

        content_frag = self._precedence.winner(Domain.CONTENT, frags)
        if content_frag:
            cp = content_frag.payload
            # Enriches, never renames. The title is the CATALOG's claim; a
            # content source overwriting it would let marketing copy silently
            # rename a product, and precedence could not express the difference
            # because both would be claiming the same field.
            doc.content.long_desc = cp.get("long_desc", doc.content.long_desc)
            doc.content.short_desc = cp.get("short_desc", doc.content.short_desc)
            doc.content.features = cp.get("features", doc.content.features)
            provenance[Domain.CONTENT.value] = content_frag.source_id

        reviews_frag = self._precedence.winner(Domain.REVIEWS, frags)
        if reviews_frag:
            # rating_bayes_f is what the Endeca `static` sort module sorts on.
            # Unassembled, it was 0 for every document and the module ranked
            # nothing while appearing to work.
            rp = reviews_frag.payload
            doc.signals = Signals(
                rating_avg=rp.get("rating_avg"),
                rating_bayesian=rp.get("rating_bayesian", rp.get("rating_avg")),
                rating_count=rp.get("rating_count", 0),
                views_30d=rp.get("views_30d", 0),
                purchases_30d=rp.get("purchases_30d", 0),
            )
            provenance[Domain.REVIEWS.value] = reviews_frag.source_id

        media_frag = self._precedence.winner(Domain.MEDIA, frags)
        if media_frag:
            doc.images = [Image(**i) for i in media_frag.payload.get("images", [])]
            provenance[Domain.MEDIA.value] = media_frag.source_id

        doc.meta.provenance = provenance
        doc.meta.content_hash = compute_content_hash(doc)
        doc.meta.media_hash = compute_media_hash(doc)
        return doc
