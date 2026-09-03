"""URLs for the workbench.

Mounted at /workbench, so every path here is relative to that. Django derives the
prefix from the ASGI scope's root_path, which means nothing in this file names
"/workbench" -- moving the mount is a one-line change in api/app.py.

Wagtail's admin is included at `admin/` because the workbench needs its login,
user management and permissions; our own screens sit alongside it rather than
inside it, because they are not ModelAdmin forms.
"""

from django.urls import include, path
from wagtail.admin import urls as wagtailadmin_urls
from wagtail.documents import urls as wagtaildocs_urls

from csearch.workbench.views import (
    editor,
    facets,
    health,
    indexing,
    inspector,
    preview,
    readiness,
    synonyms,
    timeline,
    tree,
)

urlpatterns = [
    path("", inspector.home, name="workbench_home"),
    path("inspector/", inspector.inspector, name="workbench_inspector"),
    path("tree/", tree.tree, name="workbench_tree"),
    path("preview/", preview.preview, name="workbench_preview"),
    path("timeline/", timeline.timeline, name="workbench_timeline"),
    path("health/", health.health, name="workbench_health"),
    path("indexing/", indexing.indexing, name="workbench_indexing"),
    path("indexing/reindex/", indexing.trigger_reindex, name="workbench_indexing_reindex"),
    path("facets/", facets.facets, name="workbench_facets"),
    path("readiness/", readiness.readiness, name="workbench_readiness"),
    path("synonyms/", synonyms.synonyms, name="workbench_synonyms"),
    path("synonyms/save/", synonyms.save_synonyms, name="workbench_synonyms_save"),
    path("editor/", editor.editor, name="workbench_editor"),
    path("editor/save/", editor.save, name="workbench_editor_save"),
    path("editor/delete/", editor.delete, name="workbench_editor_delete"),
    path("picker/", editor.picker, name="workbench_picker"),
    path("admin/", include(wagtailadmin_urls)),
    path("documents/", include(wagtaildocs_urls)),
]
