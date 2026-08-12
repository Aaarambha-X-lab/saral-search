import hashlib
import json

from csearch.model.document import CPD


def _sha256(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def compute_content_hash(doc: CPD) -> str:
    """Covers only fields that enrichment reads.

    Deliberately excludes prices, availability and signals so high-velocity
    updates never invalidate embeddings.
    """
    return _sha256(
        {
            "title": doc.content.title,
            "short_desc": doc.content.short_desc,
            "long_desc": doc.content.long_desc,
            "brand": doc.content.brand,
            "features": doc.content.features,
            "attributes": sorted(
                ((a.key, str(a.value)) for a in doc.attributes), key=lambda x: x[0]
            ),
            "category_paths": sorted(doc.taxonomy.category_paths),
        }
    )


def compute_media_hash(doc: CPD) -> str:
    """Covers image identity only — drives the image_embedder."""
    return _sha256(sorted((i.url, i.role) for i in doc.images))
