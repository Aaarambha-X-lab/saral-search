"""A page may only be written through PageService.

`validate_page` used to be called at the API boundary. That was correct for
exactly as long as the API was the only writer. The merchandiser workbench is
the second one, so the validation moved into PageService -- and this test is
what stops a third writer from bypassing it.

Without it the rule is a comment. Trap #8 in CLAUDE.md is the same failure: the
tenant filter lived in one code path and not the other, and nothing checked.
"""

import ast
import pathlib

SRC = pathlib.Path(__file__).parent.parent / "src" / "csearch"

# Where `.put(...)` on a page store is legitimately called. Keep this at ONE
# entry: each addition is a way to store a page nothing validated.
ALLOWED = {"experience/service.py"}

# The store defines put(); calling it on `self` inside the store is not a bypass.
DEFINING = {"experience/store.py"}


def _calls_put_on_pages(path: pathlib.Path) -> list[int]:
    """Lines calling `.put(...)` on something that looks like a page store.

    Matched by attribute name against a small set of receiver names rather than
    by type: this is a source scan, not a type checker, and the receivers in this
    codebase are consistently named. A rename is meant to trip it -- an
    unexplained failure here is a prompt to look, not to widen the list.
    """
    tree = ast.parse(path.read_text())
    hits: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr != "put":
            continue
        receiver = func.value
        name = (
            receiver.attr
            if isinstance(receiver, ast.Attribute)
            else receiver.id
            if isinstance(receiver, ast.Name)
            else ""
        )
        if name in {"pages", "_pages", "page_store", "pages_repo"}:
            hits.append(node.lineno)
    return hits


def test_only_page_service_writes_pages():
    offenders: dict[str, list[int]] = {}
    for path in SRC.rglob("*.py"):
        rel = str(path.relative_to(SRC))
        if rel in ALLOWED or rel in DEFINING:
            continue
        lines = _calls_put_on_pages(path)
        if lines:
            offenders[rel] = lines

    assert not offenders, (
        "these modules write a page without going through PageService.save(), so "
        f"an unrenderable page could reach the store: {offenders}. Call "
        "services().page_service.save(page) instead."
    )


def test_the_allowed_writer_actually_writes():
    """A guard that passes because the write moved somewhere this scan cannot
    see is worse than no guard. This fails if PageService stops calling put --
    at which point ALLOWED is stale and the scan above is checking nothing."""
    service = SRC / "experience" / "service.py"
    assert _calls_put_on_pages(service), (
        "PageService no longer calls pages.put(); test_only_page_service_writes_pages "
        "is now vacuous. Find the new write path and point this test at it."
    )
