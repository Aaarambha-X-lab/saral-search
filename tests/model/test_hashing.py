from csearch.model.document import CPD, AvailabilityBlock, Content, Identity, Price, Scope
from csearch.model.enums import RecordType
from csearch.model.hashing import compute_content_hash, compute_media_hash


def _doc() -> CPD:
    return CPD(
        identity=Identity(record_type=RecordType.SIMPLE, product_id="p1", sku="S1"),
        scope=Scope(tenant_id="acme", site_id="US", catalog_id="master", locale="en-US"),
        content=Content(title={"en-US": "Running Shoe"}, brand="Nike"),
        prices=[Price(price_group="default", currency="USD", list_price=100.0)],
    )


def test_content_hash_is_stable():
    assert compute_content_hash(_doc()) == compute_content_hash(_doc())


def test_price_change_does_not_change_content_hash():
    """The whole point: a price webhook must not trigger re-embedding."""
    a = _doc()
    b = _doc()
    b.prices = [Price(price_group="default", currency="USD", list_price=59.0)]
    assert compute_content_hash(a) == compute_content_hash(b)


def test_inventory_change_does_not_change_content_hash():
    a = _doc()
    b = _doc()
    b.availability = AvailabilityBlock(inventory_total=0)
    assert compute_content_hash(a) == compute_content_hash(b)


def test_title_change_does_change_content_hash():
    a = _doc()
    b = _doc()
    b.content.title = {"en-US": "Trail Running Shoe"}
    assert compute_content_hash(a) != compute_content_hash(b)


def test_media_hash_tracks_image_urls_only():
    a = _doc()
    b = _doc()
    assert compute_media_hash(a) == compute_media_hash(b)
    b.content.title = {"en-US": "Different"}
    assert compute_media_hash(a) == compute_media_hash(b)


def test_media_hash_changes_when_images_change():
    """The negative case alone would pass for a function that always returns a
    constant — which is exactly what happens today, because Assembler never
    populates doc.images (see test_assembler_consumes_domains_explicitly)."""
    from csearch.model.document import Image

    a = _doc()
    b = _doc()
    b.images = [Image(url="https://x/1.jpg", role="hero")]
    assert compute_media_hash(a) != compute_media_hash(b)
