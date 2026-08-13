"""Django's tables and csearch's tables must live in ONE database.

settings.py pins Django's TEST database name to csearch's, so a workbench view
test can have a logged-in user and a stored page at the same time. That
arrangement rests on one property: csearch's test teardown drops only ITS OWN
tables.

If that ever stops being true -- someone replaces `metadata.drop_all` with a
schema drop, say -- every workbench test starts failing with a missing relation
and the cause is three files away. These tests make it fail HERE, with a message
that says what happened.
"""

import pytest
from sqlalchemy import inspect

pytestmark = [pytest.mark.django_db, pytest.mark.live]


def test_django_and_csearch_share_one_database():
    from django.conf import settings

    from csearch.api.config import Settings

    django_name = settings.DATABASES["default"]["TEST"]["NAME"]
    csearch_name = Settings().dsn.rsplit("/", 1)[-1]
    assert django_name == csearch_name, (
        "Django's test database and csearch's have diverged. A workbench test "
        "would then find auth_user and pages in different databases, and the "
        "failure would read as a missing relation rather than a misconfiguration."
    )


def test_the_csearch_teardown_does_not_drop_djangos_tables(db):
    """The `db` fixture has already run drop_all/create_all by the time this
    body executes. Django's tables must still be there.

    Asserting on auth_user specifically, not on a table count: a count would
    pass against a database that had been rebuilt with different tables.
    """
    present = set(inspect(db).get_table_names())
    assert "auth_user" in present, (
        "csearch's test teardown removed Django's tables. The workbench test "
        "suite cannot work in this configuration -- check that tests/conftest.py "
        "still uses metadata.drop_all rather than dropping the schema."
    )
    assert "workbench_workbenchprofile" in present
    # And csearch's own tables were created, so the fixture did run.
    assert "pages" in present


def test_a_django_write_survives_the_csearch_fixture(db, django_user_model):
    """The property that actually matters, stated as behaviour rather than as a
    table listing."""
    django_user_model.objects.create_user("survivor", password="x")
    assert django_user_model.objects.filter(username="survivor").exists()
