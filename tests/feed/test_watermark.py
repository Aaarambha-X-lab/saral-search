"""Lane B's monotonic guard, made durable.

In-process marks mean N workers keep N marks, so a stale replay lands through
whichever worker has not seen the newer version. The guard looked correct in a
single-process test and was wrong in every real deployment.
"""

import pytest

from csearch.feed.watermark import WatermarkStore


@pytest.fixture
def marks(db):
    return WatermarkStore(db)


def test_an_unseen_document_admits_any_version(marks):
    assert marks.admit("acme", "acme!US!S1", 1) is True


def test_a_newer_version_is_admitted(marks):
    marks.admit("acme", "acme!US!S1", 1)
    assert marks.admit("acme", "acme!US!S1", 2) is True


def test_an_older_version_is_refused(marks):
    marks.admit("acme", "acme!US!S1", 5)
    assert marks.admit("acme", "acme!US!S1", 2) is False


def test_the_same_version_is_refused_as_a_replay(marks):
    """`<=`, not `<`. A source resending the version it already sent is a
    replay, and treating it as new re-applies whatever that payload said."""
    marks.admit("acme", "acme!US!S1", 3)
    assert marks.admit("acme", "acme!US!S1", 3) is False


def test_a_refused_version_does_not_lower_the_mark(marks):
    marks.admit("acme", "acme!US!S1", 5)
    marks.admit("acme", "acme!US!S1", 2)
    assert marks.admit("acme", "acme!US!S1", 4) is False
    assert marks.admit("acme", "acme!US!S1", 6) is True


def test_marks_are_scoped_per_tenant(marks):
    """Two tenants sharing a doc_id shape must not share a watermark."""
    marks.admit("acme", "x!US!S1", 5)
    assert marks.admit("globex", "x!US!S1", 1) is True


def test_a_second_store_on_the_same_database_sees_the_same_marks(db):
    """The point of the whole task: this is what an in-process dict cannot do,
    and what a second uvicorn worker is."""
    WatermarkStore(db).admit("acme", "acme!US!S1", 7)
    assert WatermarkStore(db).admit("acme", "acme!US!S1", 6) is False
