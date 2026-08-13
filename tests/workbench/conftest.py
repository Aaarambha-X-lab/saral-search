import pytest


@pytest.fixture()
def merchandiser(django_user_model):
    """A logged-in merchandiser bound to tenant `acme`, sites US and MX.

    `django_user_model` rather than importing User directly, so this keeps
    working if the project ever swaps in a custom user model.
    """
    from django.test import Client

    from csearch.workbench.models import WorkbenchProfile

    user = django_user_model.objects.create_user("merch", password="x", is_staff=True)
    WorkbenchProfile.objects.create(user=user, tenant="acme", sites=["US", "MX"])
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture()
def rival(django_user_model):
    """A second tenant's login, to prove the two cannot see each other."""
    from django.test import Client

    from csearch.workbench.models import WorkbenchProfile

    user = django_user_model.objects.create_user("rival", password="x", is_staff=True)
    WorkbenchProfile.objects.create(user=user, tenant="globex", sites=["US"])
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture()
def unbound(django_user_model):
    """A login with NO profile. Must be refused, never defaulted."""
    from django.test import Client

    user = django_user_model.objects.create_user("nobody", password="x", is_staff=True)
    client = Client()
    client.force_login(user)
    return client
