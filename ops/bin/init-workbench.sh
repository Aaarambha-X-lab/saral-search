#!/usr/bin/env bash
set -euo pipefail

# Restore the merchandiser workbench's Django state.
#
# WHY THIS EXISTS -- it is init-db.sh's problem in a second form:
#
#   tests/api/test_workbench_mount.py runs one test with transaction=True. It has
#   to: TestClient drives the ASGI app in a SEPARATE THREAD with its own database
#   connection, so a session written inside the default transaction-wrapped test
#   is invisible to the request and the assertion measures the login page.
#
#   The cost is that pytest-django FLUSHES every Django table at teardown, which
#   deletes the root Page and default Site that wagtailcore's migrations created.
#   /workbench/admin/ then answers HTTP 500 with NoReverseMatch on
#   'wagtailadmin_explore' -- a failure that says nothing about its cause.
#
# So: run this after a test run, exactly as you run init-db.sh.
#
# Idempotent. Safe to run at any time, including on a fresh deployment, where
# migrations create this data anyway and every step below is a no-op.

cd "$(dirname "$0")/../.."

.venv/bin/python manage.py migrate --noinput

.venv/bin/python manage.py shell <<'PY'
from django.conf import settings
from django.contrib.contenttypes.models import ContentType

from wagtail.coreutils import get_supported_content_language_variant
from wagtail.models import Locale, Page, Site

# A Locale must exist before a Page can be created -- Page.add_root looks up the
# default one and raises Locale.DoesNotExist otherwise. Ordering matters here.
#
# The code is resolved through Wagtail's OWN helper rather than taken from
# LANGUAGE_CODE directly: Locale.get_default() looks up the supported *variant*,
# so settings' "en-us" resolves to "en", and a row created as "en-us" is found by
# nothing. Two locale rows, neither of them the default, and the same
# Locale.DoesNotExist as before.
code = get_supported_content_language_variant(settings.LANGUAGE_CODE)
locale, made = Locale.objects.get_or_create(language_code=code)
Locale.objects.exclude(pk=locale.pk).filter(language_code=settings.LANGUAGE_CODE).delete()
print(f"{'created' if made else 'found'} locale {locale.language_code}")

# Mirrors wagtailcore's 0002_initial_data. Recreated rather than re-run because
# a migration that is already applied will not run again, and `migrate` has no
# way to notice its DATA was removed.
if not Page.objects.exists():
    root = Page.add_root(
        title="Root",
        slug="root",
        content_type=ContentType.objects.get_for_model(Page),
        url_path="/",
    )
    print(f"created Wagtail root page id={root.id}")
else:
    root = Page.objects.filter(depth=1).first() or Page.objects.first()
    print(f"Wagtail root page present id={root.id}")

if not Site.objects.exists():
    Site.objects.create(
        hostname="localhost", port=80, root_page=root, is_default_site=True
    )
    print("created default Wagtail site")
else:
    print("Wagtail site present")
PY

cat <<'EOF'

workbench ready. To create or reset a login:

  .venv/bin/python manage.py createsuperuser
  .venv/bin/python manage.py shell -c "
from django.contrib.auth.models import User
from csearch.workbench.models import WorkbenchProfile
u = User.objects.get(username='YOURNAME')
WorkbenchProfile.objects.update_or_create(user=u, defaults={'tenant':'acme','sites':['US']})"

A login WITHOUT a WorkbenchProfile is refused with 403 -- deliberately. A default
tenant would be the spoofable-tenancy hole with extra steps.
EOF
