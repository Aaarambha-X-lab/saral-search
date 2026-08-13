"""The ONE module in `workbench` allowed to reach into `csearch`.

Not a second composition root: it reuses api.deps.Services, so exactly one module
in the codebase still knows how to build a store, an adapter and a pipeline.
Views import from here and never from csearch.experience.store or
csearch.api.deps directly -- tests/test_layering.py enforces it.

Why that matters here specifically: the workbench is the SECOND writer of pages.
The first thing a second writer does wrong is find its own way to the database.
"""

from csearch.api.deps import Services, get_services


def services() -> Services:
    """The SAME Services the FastAPI half of the process uses.

    Not a second singleton. The workbench runs mounted inside the same uvicorn
    process (spec D3), so its own instance would mean a second SQLAlchemy engine,
    a second connection pool and -- with semantic search on -- a second 450 MB
    ONNX session. The singleton therefore lives in api/deps.py, which is the
    composition root, and both front ends call it.
    """
    return get_services()
