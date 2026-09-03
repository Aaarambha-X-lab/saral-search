"""Tests for the Indexing & Collections screen in the Workbench."""

import pytest
from django.test import Client

pytestmark = [pytest.mark.django_db, pytest.mark.live]


def test_indexing_screen_requires_login(db):
    response = Client().get("/indexing/")
    assert response.status_code in (302, 403)


def test_indexing_screen_renders_for_merchandiser(merchandiser, db):
    response = merchandiser.get("/indexing/")
    assert response.status_code == 200
    assert response.context["active"] == "indexing"
    assert "collections_info" in response.context
    assert "record_count" in response.context
    assert "orphan_count" in response.context
    assert (
        b"Indexing &amp; Projections" in response.content
        or b"Indexing & Projections" in response.content
    )


def test_reindex_endpoint_requires_post(merchandiser, db):
    response = merchandiser.get("/indexing/reindex/")
    assert response.status_code == 302
    assert "/indexing" in response["Location"]
