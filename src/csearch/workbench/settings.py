"""Django settings for the merchandiser workbench.

The workbench is an ADMIN SHELL, not an ORM (spec D2). Django's ORM owns its own
auth, session and Wagtail tables plus WorkbenchProfile, and NOTHING else. Pages,
triggers and cartridges stay pydantic in csearch.experience, so S4's forms are
generated from the same models the API validates against and the two cannot
drift.

The database is the SAME database csearch uses, deliberately. A workbench that
wrote pages to a different database than the API reads from is precisely the
silo this project keeps paying for.
"""

import os
from pathlib import Path
from urllib.parse import unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent


def _database_from_dsn(dsn: str) -> dict:
    """Turn csearch's SQLAlchemy DSN into Django's DATABASES entry.

    Parsed rather than duplicated into a second environment variable: two halves
    of one process reading two different settings is how they end up pointing at
    two different databases, and the symptom is a page that saves and then
    cannot be found.
    """
    parsed = urlparse(dsn.replace("+psycopg2", "").replace("+psycopg", ""))
    name = (parsed.path or "/").lstrip("/") or "csearch_test"
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": name,
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname or "localhost",
        "PORT": str(parsed.port or ""),
        # 🔴 pytest-django would otherwise create and use `test_csearch_test`
        # while csearch's own `db` fixture works directly in `csearch_test`. A
        # workbench view test would then find auth_user and pages in DIFFERENT
        # databases, and the failure reads as a missing relation rather than as
        # a configuration mistake.
        #
        # Safe because tests/conftest.py's teardown is metadata.drop_all(), which
        # drops only tables registered on csearch's own MetaData. Django's and
        # Wagtail's are not on it and survive. Asserted by
        # tests/workbench/test_shared_test_database.py -- do not take this on
        # trust if that teardown ever changes.
        "TEST": {"NAME": name},
    }


DATABASES = {
    "default": _database_from_dsn(
        os.environ.get("CSEARCH_DSN", "postgresql+psycopg://localhost/csearch_test")
    )
}

_DEV_SECRET = "dev-only-do-not-use-in-production"
SECRET_KEY = os.environ.get("WORKBENCH_SECRET_KEY", _DEV_SECRET)
DEBUG = os.environ.get("WORKBENCH_DEBUG", "0") == "1"

if SECRET_KEY == _DEV_SECRET and os.environ.get("CSEARCH_ENV", "dev") != "dev":
    # Django SIGNS SESSION COOKIES with this. A deployment left on the default
    # can have its sessions forged by anyone who has read this file -- which is
    # everyone, it is in the repo.
    #
    # Logged rather than raised: api/app.py mounts the workbench inside the
    # search process and swallows a failure so that SEARCH keeps serving. An
    # exception here would therefore disable the workbench silently, which is
    # the opposite of noticing.
    import logging

    logging.getLogger(__name__).error(
        "WORKBENCH_SECRET_KEY is unset and CSEARCH_ENV=%s. Django is signing "
        "session cookies with the public development key. SET IT.",
        os.environ.get("CSEARCH_ENV"),
    )

# The mount is reached through Apache, which is what terminates the public
# hostname; host validation is its job, not this app's. Revisit if the workbench
# is ever exposed directly.
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "csearch.workbench",
    "wagtail.contrib.forms",
    "wagtail.contrib.redirects",
    "wagtail.embeds",
    "wagtail.sites",
    "wagtail.users",
    "wagtail.snippets",
    "wagtail.documents",
    "wagtail.images",
    "wagtail.search",
    "wagtail.admin",
    "wagtail",
    "modelcluster",
    "taggit",
    "django_filters",
    # Required by wagtail.search's database backend on Postgres: IndexEntry uses
    # SearchVectorField, and Django's system check refuses to build the model
    # without this app. Not optional for us -- the DSN is always Postgres.
    "django.contrib.postgres",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "wagtail.contrib.redirects.middleware.RedirectMiddleware",
]

ROOT_URLCONF = "csearch.workbench.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

# ⚠️ FORCE_SCRIPT_NAME is deliberately NOT set.
#
# Starlette's Mount sets the child scope's root_path to "/workbench", and
# Django's ASGIHandler takes its script prefix from root_path
# (django/core/handlers/asgi.py:34-36) and calls set_script_prefix (:182), so
# reverse() and {% url %} already emit /workbench/... unaided. Verified against
# the INSTALLED Django 6.0.8, not assumed.
#
# Setting FORCE_SCRIPT_NAME would OVERRIDE root_path -- the mount would then only
# work at one hard-coded prefix, and would break silently if it ever moved.
STATIC_URL = "/workbench/static/"
STATIC_ROOT = BASE_DIR / "_static"
STATICFILES_DIRS = [BASE_DIR / "static"]

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

WAGTAIL_SITE_NAME = "Anvi workbench"
WAGTAILADMIN_BASE_URL = os.environ.get(
    "WORKBENCH_BASE_URL", "http://localhost:8080/workbench"
)
WAGTAILSEARCH_BACKENDS = {"default": {"BACKEND": "wagtail.search.backends.database"}}
WAGTAILDOCS_EXTENSIONS = ["csv", "pdf", "txt", "xlsx"]

LOGIN_URL = "wagtailadmin_login"


def bootstrap_settings_module() -> None:
    """Register csearch.workbench.settings as DJANGO_SETTINGS_MODULE when unset."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "csearch.workbench.settings")
