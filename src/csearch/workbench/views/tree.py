"""S2 · Trigger Tree -- the navigation hub.

The nav_state space as a tree, each node marked *configured here* or *inherited
from <ancestor>*. Read-only; every node links out to the Inspector and the
Editor.
"""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from csearch.experience.templates import default_templates
from csearch.workbench.context import WorkbenchContext
from csearch.workbench.services import services
from csearch.workbench.tree import build_tree, filter_tree, flatten, search_tree

SHOW_CHOICES = [
    ("configured", "configured only"),
    ("all", "all"),
    ("drafts", "drafts"),
    ("scheduled", "scheduled"),
    ("variants", "has profile variants"),
]


@login_required
def tree(request):
    ctx = WorkbenchContext.build(request)
    page_types = default_templates().names()

    asked = request.GET.get("page_type", "category")
    page_type = asked if asked in page_types else page_types[0]

    show = request.GET.get("show", "configured")
    if show not in dict(SHOW_CHOICES):
        show = "configured"
    term = request.GET.get("q", "")

    # list_all, NOT list_active. The "never published" badge is one of the two
    # things this screen exists to show, and list_active cannot see drafts --
    # which is why the store had to grow a second method before this was built.
    pages = services().pages.list_all(ctx.tenant, ctx.site)

    nodes = build_tree(pages, page_type)
    nodes = search_tree(nodes, term)
    nodes = filter_tree(nodes, show)

    rows = [
        {
            "node": node,
            "nav_state": ">".join(node.path),
            # Indentation is computed here rather than in the template: Django's
            # template language cannot multiply, and a nested {% include %} for
            # depth is harder to read than a flat list with a margin.
            "indent": 20 * (node.depth - 1),
            "inherits_label": ">".join(node.inherits_from)
            if node.inherits_from
            else "",
        }
        for node in flatten(nodes)
    ]

    return render(
        request,
        "workbench/tree.html",
        {
            "ctx": ctx,
            "page_types": page_types,
            "page_type": page_type,
            "show": show,
            "show_choices": SHOW_CHOICES,
            "q": term,
            "rows": rows,
            "total_pages": len(pages),
            "active": "tree",
        },
    )
