import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "csearch.workbench.settings")

from django.core.asgi import get_asgi_application  # noqa: E402

# Mounted by csearch.api.app at /workbench. Django reads its script prefix from
# the ASGI scope's root_path, which Starlette's Mount sets, so this application
# object is prefix-agnostic and must stay that way -- see the FORCE_SCRIPT_NAME
# note in settings.py.
application = get_asgi_application()
