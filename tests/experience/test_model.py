import pytest
from pydantic import ValidationError

from csearch.experience.model import (
    BannerCartridge,
    ProductCarouselCartridge,
    RichTextCartridge,
)


def test_banner_requires_a_headline():
    with pytest.raises(ValidationError):
        BannerCartridge(headline="")


def test_banner_round_trips_with_its_type_tag():
    assert BannerCartridge(headline="Winter sale").model_dump()["type"] == "banner"


def test_carousel_rejects_an_empty_doc_list():
    """A carousel with no products renders an empty box. That looks like a
    styling bug, so nobody reports it. Fail at write time instead."""
    with pytest.raises(ValidationError):
        ProductCarouselCartridge(title="Top picks", doc_ids=[])


def test_rich_text_requires_content():
    with pytest.raises(ValidationError):
        RichTextCartridge(html="")
