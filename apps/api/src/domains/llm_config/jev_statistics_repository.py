"""The one writer of JEV's daily statistics: sorted, chunked, atomic UPSERTs (ADR-374).

Several workers flush the same keys at once. Each statement carries every key once
(PostgreSQL refuses ``ON CONFLICT DO UPDATE`` touching a row twice in one statement)
and in ONE global order — tables in a fixed order, keys sorted — so two concurrent
flushes take their row locks in the same order and cannot deadlock. The arithmetic is
the server's (``count = count + EXCLUDED.count``): never read, add, write.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.time_utils import now_utc
from src.domains.llm_config.jev_statistics_models import (
    JevFallbackAgreementDaily,
    JevJudgementDaily,
    JevOutcomeDaily,
    JevTallyDaily,
)
from src.infrastructure.database.models import BaseModel

#: (day, usage, gate key, bucket)
JudgementKey = tuple[date, str, str, int]
#: (day, usage, outcome)
OutcomeKey = tuple[date, str, str]
#: (day, usage, gate key, bucket, agreed)
FallbackKey = tuple[date, str, str, int, bool]
#: (day, usage, tally)
TallyKey = tuple[date, str, str]

_JUDGEMENT_COLUMNS = ("day", "usage", "gate_key", "bucket")
_OUTCOME_COLUMNS = ("day", "usage", "outcome")
_FALLBACK_COLUMNS = ("day", "usage", "gate_key", "bucket", "agreed")
_TALLY_COLUMNS = ("day", "usage", "tally")
#: Rows per statement: 9 bound values per row at most, far under asyncpg's 32 767.
_ROWS_PER_STATEMENT = 1_000


@dataclass
class JevStatisticsBatch:
    """Counts waiting to be written, one entry per natural key."""

    judgements: Counter[JudgementKey] = field(default_factory=Counter)
    outcomes: Counter[OutcomeKey] = field(default_factory=Counter)
    fallback: Counter[FallbackKey] = field(default_factory=Counter)
    tallies: Counter[TallyKey] = field(default_factory=Counter)

    @property
    def rows(self) -> int:
        """How many rows the batch writes (one per key)."""
        return len(self.judgements) + len(self.outcomes) + len(self.fallback) + len(self.tallies)

    def merge(self, other: JevStatisticsBatch) -> None:
        """Add ``other``'s counts to this batch; counts are additive, so nothing is lost."""
        self.judgements.update(other.judgements)
        self.outcomes.update(other.outcomes)
        self.fallback.update(other.fallback)
        self.tallies.update(other.tallies)


class JevStatisticsRepository:
    """Reads and writes the four daily counters; the caller owns the transaction.

    Four tables, so not a ``BaseRepository[T]`` (one model's CRUD): the same shape as
    ``DecisionRepository``.
    """

    def __init__(self, db: AsyncSession) -> None:
        """Bind the repository to a session the caller commits.

        Args:
            db: The session every statement runs on.
        """
        self.db = db

    async def observation_span(self, usage: str, outcome: str) -> tuple[date | None, int]:
        """The first day a usage filed ``outcome``, and how many it has filed since.

        What a provisional observation's counter reads (``jev_admin.observation_window``):
        counted from the first observation, never from the switch.

        Args:
            usage: The usage's value.
            outcome: The outcome code its observations are filed under.

        Returns:
            ``(first day, total)``; ``(None, 0)`` before the first.
        """
        first, total = (
            await self.db.execute(
                select(
                    func.min(JevOutcomeDaily.day),
                    func.coalesce(func.sum(JevOutcomeDaily.count), 0),
                ).where(JevOutcomeDaily.usage == usage, JevOutcomeDaily.outcome == outcome)
            )
        ).one()
        return first, int(total)

    async def upsert(self, batch: JevStatisticsBatch) -> int:
        """Add every count of ``batch`` to its row, creating the rows that do not exist.

        Args:
            batch: The counts to add.

        Returns:
            How many rows were written (inserted or incremented).
        """
        written = await self._upsert(JevJudgementDaily, _JUDGEMENT_COLUMNS, batch.judgements)
        written += await self._upsert(JevOutcomeDaily, _OUTCOME_COLUMNS, batch.outcomes)
        written += await self._upsert(JevFallbackAgreementDaily, _FALLBACK_COLUMNS, batch.fallback)
        written += await self._upsert(JevTallyDaily, _TALLY_COLUMNS, batch.tallies)
        return written

    async def _upsert[K: tuple[date | str | int | bool, ...]](
        self,
        model: type[BaseModel],
        columns: Sequence[str],
        counts: Mapping[K, int],
    ) -> int:
        stamp = now_utc()
        rows = [
            {
                "id": uuid4(),
                "created_at": stamp,
                "updated_at": stamp,
                **dict(zip(columns, key, strict=True)),
                "count": count,
            }
            for key, count in sorted(counts.items())
            if count > 0
        ]
        for start in range(0, len(rows), _ROWS_PER_STATEMENT):
            statement = pg_insert(model).values(rows[start : start + _ROWS_PER_STATEMENT])
            statement = statement.on_conflict_do_update(
                index_elements=list(columns),
                set_={
                    "count": model.__table__.c["count"] + statement.excluded["count"],
                    "updated_at": statement.excluded["updated_at"],
                },
            )
            await self.db.execute(statement)
        return len(rows)
