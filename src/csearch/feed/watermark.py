"""Per-document high-water marks for Lane B, in Postgres.

The guard is enforced by the DATABASE, not by a read-then-write in Python: two
workers processing the same document concurrently would both read the old mark
and both admit. `ON CONFLICT DO UPDATE ... WHERE excluded.source_version >
fast_lane_watermarks.source_version` makes the comparison atomic, and the row
count tells the caller whether it won.
"""

from __future__ import annotations

from sqlalchemy import Engine
from sqlalchemy.dialects.postgresql import insert

from csearch.feed.schema import fast_lane_watermarks


class WatermarkStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def admit(self, tenant_id: str, doc_id: str, source_version: int) -> bool:
        """True when this version is newer than anything seen for the document.

        A refused version leaves the stored mark untouched, so a burst of stale
        replays cannot walk the watermark backwards.
        """
        # RETURNING, not rowcount. On an INSERT ... ON CONFLICT DO UPDATE whose
        # WHERE fails, the driver's rowcount is not a reliable signal -- it read
        # 0 for a successful plain insert here. RETURNING emits a row only when
        # the insert or the update actually happened, which is precisely the
        # question being asked.
        stmt = (
            insert(fast_lane_watermarks)
            .values(tenant_id=tenant_id, doc_id=doc_id,
                    source_version=source_version)
            .on_conflict_do_update(
                index_elements=["tenant_id", "doc_id"],
                set_={"source_version": source_version},
                where=fast_lane_watermarks.c.source_version < source_version,
            )
            .returning(fast_lane_watermarks.c.doc_id)
        )
        with self._engine.begin() as conn:
            return conn.execute(stmt).first() is not None
