"""The nav_state space as a tree.

Pure computation over a list of pages: no Django, no database, no I/O. That is
deliberate and matches nav/'s convention -- the shape of the tree is the part
worth testing, and a function that also fetched would need a database to test at
all.

The nav_state space is a tree and MOST NODES HAVE NO PAGE. A retailer has
thousands of category paths and a handful of configured pages, so rendering the
full taxonomy is unusable and, worse, buries the few nodes that matter. This
builds only the configured nodes and the ancestors needed to reach them.
"""

from dataclasses import dataclass, field

from csearch.experience.model import Page, PageStatus


@dataclass
class TreeNode:
    """One nav_state node.

    `configured` is False for a node that exists only to carry its descendants.
    Those are shown so the path is navigable, but they are not pages and must not
    look like pages -- a merchandiser clicking one expects to create, not edit.
    """

    path: tuple[str, ...]
    label: str
    configured: bool = False
    inherits_from: tuple[str, ...] | None = None
    widget_count: int = 0
    status: str | None = None
    start_time: object | None = None
    end_time: object | None = None
    # Profile variants live ON the node, not beside it: mens@test_a is the same
    # navigation path as mens, seen by a different segment. Showing it as a
    # sibling would imply a second path that does not exist.
    variant_count: int = 0
    children: list["TreeNode"] = field(default_factory=list)

    @property
    def depth(self) -> int:
        return len(self.path)

    @property
    def never_published(self) -> bool:
        """Configured, and never made live. One of the two states this screen
        exists to make visible -- and invisible before `list_all`, because
        `list_active` could not see drafts at all."""
        return self.configured and self.status == PageStatus.DRAFT.value

    @property
    def scheduled(self) -> bool:
        return self.start_time is not None or self.end_time is not None


def _widget_count(page: Page) -> int:
    return sum(len(widgets) for widgets in page.zones.values())


def build_tree(pages: list[Page], page_type: str) -> list[TreeNode]:
    """Configured nodes plus the ancestors needed to reach them.

    One tree per page_type: a `search` page and a `category` page at the same
    nav_state are different pages, and merging them into one node would hide one
    of them.
    """
    relevant = [p for p in pages if p.trigger.page_type == page_type]

    # Generic (profile-less) pages define the nodes. Profile variants are counted
    # onto whichever node they belong to, and a variant at a path with no generic
    # page still creates the node -- otherwise a segment-only page would be
    # invisible in the tree that is supposed to list every configured page.
    nodes: dict[tuple[str, ...], TreeNode] = {}

    def ensure(path: tuple[str, ...]) -> TreeNode:
        if path not in nodes:
            nodes[path] = TreeNode(path=path, label=path[-1] if path else "(default)")
        return nodes[path]

    for page in relevant:
        path = tuple(page.trigger.nav_state)
        node = ensure(path)
        if page.trigger.profile:
            node.variant_count += 1
            continue
        node.configured = True
        node.widget_count = _widget_count(page)
        node.status = page.status.value
        node.start_time = page.start_time
        node.end_time = page.end_time

    # Synthesise every ancestor, so a page at mens>shoes>running with nothing
    # above it still renders a path down to it instead of appearing as an orphan.
    for path in list(nodes):
        for depth in range(1, len(path)):
            ensure(path[:depth])

    # An unconfigured node inherits from its nearest configured ancestor. Naming
    # that ancestor is what makes "why does this node look like that?" answerable
    # without opening the inspector.
    for path, node in nodes.items():
        if node.configured:
            continue
        for depth in range(len(path) - 1, -1, -1):
            ancestor = nodes.get(path[:depth])
            if ancestor is not None and ancestor.configured:
                node.inherits_from = ancestor.path
                break

    roots: list[TreeNode] = []
    for path in sorted(nodes, key=lambda p: (len(p), p)):
        node = nodes[path]
        parent = nodes.get(path[:-1]) if len(path) > 1 else None
        (parent.children if parent is not None else roots).append(node)

    for node in nodes.values():
        node.children.sort(key=lambda n: n.path)
    roots.sort(key=lambda n: n.path)
    return roots


def flatten(nodes: list[TreeNode]) -> list[TreeNode]:
    """Depth-first, parents before children -- the order a template renders."""
    out: list[TreeNode] = []
    for node in nodes:
        out.append(node)
        out.extend(flatten(node.children))
    return out


def filter_tree(nodes: list[TreeNode], show: str) -> list[TreeNode]:
    """Prune to a view.

    `configured` is the DEFAULT rather than `all` because the point of the screen
    is the handful of nodes that carry a page. A node is kept when it matches, or
    when a descendant does -- dropping an unconfigured ancestor would orphan
    everything beneath it.
    """
    if show == "all":
        return nodes

    def matches(node: TreeNode) -> bool:
        if show == "configured":
            return node.configured
        if show == "drafts":
            return node.never_published
        if show == "scheduled":
            return node.configured and node.scheduled
        if show == "variants":
            return node.variant_count > 0
        return node.configured

    def prune(node: TreeNode) -> TreeNode | None:
        kept = [child for child in (prune(c) for c in node.children) if child is not None]
        if not matches(node) and not kept:
            return None
        clone = TreeNode(
            path=node.path,
            label=node.label,
            configured=node.configured,
            inherits_from=node.inherits_from,
            widget_count=node.widget_count,
            status=node.status,
            start_time=node.start_time,
            end_time=node.end_time,
            variant_count=node.variant_count,
            children=kept,
        )
        return clone

    return [n for n in (prune(node) for node in nodes) if n is not None]


def search_tree(nodes: list[TreeNode], term: str) -> list[TreeNode]:
    """Keep nodes whose path contains `term`, and their ancestors.

    Substring over the joined path rather than per-segment, so "mens>sh" works --
    a merchandiser searching a tree is usually retyping a path they half
    remember.
    """
    needle = term.strip().lower()
    if not needle:
        return nodes

    def prune(node: TreeNode) -> TreeNode | None:
        kept = [child for child in (prune(c) for c in node.children) if child is not None]
        if needle not in ">".join(node.path).lower() and not kept:
            return None
        return TreeNode(
            path=node.path,
            label=node.label,
            configured=node.configured,
            inherits_from=node.inherits_from,
            widget_count=node.widget_count,
            status=node.status,
            start_time=node.start_time,
            end_time=node.end_time,
            variant_count=node.variant_count,
            children=kept,
        )

    return [n for n in (prune(node) for node in nodes) if n is not None]
