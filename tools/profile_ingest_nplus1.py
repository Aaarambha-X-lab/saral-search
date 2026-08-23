"""The N+1 in the ingestion hot path.

FeedService._project builds its document list with:

    [self.assemble_one(tenant_id, k) for k in keys]

and assemble_one calls store.fragments_for_record(tenant_id, key), which opens a
connection from the pool and issues ONE query, PER DOCUMENT. This measures what
that costs against fetching the same fragments in one round trip.
"""
import sys
import time

sys.path.insert(0, "src")

from sqlalchemy import create_engine, insert, select  # noqa: E402

from csearch.fragments.schema import fragments  # noqa: E402
from csearch.fragments.store import FragmentStore  # noqa: E402

DSN = "postgresql+psycopg://localhost/csearch_test"
engine = create_engine(DSN, future=True)
N = 600
KEYS = [f"NPLUS{i}" for i in range(N)]

with engine.begin() as c:
    c.execute(
        insert(fragments),
        [
            {
                "tenant_id": "prof", "resolution_key": k, "domain": "content",
                "source_id": "s1", "payload": {"title": {"en": "ceiling fan"}},
                "source_version": 1, "content_hash": f"h{k}",
            }
            for k in KEYS
        ],
    )

store = FragmentStore(engine)

# arm 1: one call per document, as _project does today
t0 = time.perf_counter()
for k in KEYS:
    store.fragments_for_record("prof", k)
per_doc = time.perf_counter() - t0

# arm 2: one query for the whole batch
t0 = time.perf_counter()
with engine.connect() as conn:
    rows = conn.execute(
        select(fragments)
        .where(fragments.c.tenant_id == "prof", fragments.c.resolution_key.in_(KEYS))
        .order_by(fragments.c.resolution_key, fragments.c.domain, fragments.c.source_id)
    ).mappings().all()
batched = time.perf_counter() - t0

print(f"  {N} documents\n")
print(f"  one query per document (today)   {per_doc*1000:8.1f} ms   {N/per_doc:8.1f} docs/s")
print(f"  one query for the batch          {batched*1000:8.1f} ms   {N/batched:8.1f} docs/s")
print(f"  rows fetched by the batched read: {len(rows)}")
print(f"\n  -> the N+1 costs {(per_doc-batched)*1000:.0f} ms for {N} docs"
      f"  ({per_doc/batched:.0f}x slower)")
print(f"  -> at 400,000 documents that is {(per_doc/N)*400_000/60:.0f} minutes"
      f" versus {(batched/N)*400_000/60:.1f} minutes")

with engine.begin() as c:
    c.execute(fragments.delete().where(fragments.c.tenant_id == "prof"))
