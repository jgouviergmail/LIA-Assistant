"""Session summaries: what a debriefed session or a completed exercise set taught, in counts.

Written under the caller's fences in the transaction that publishes the debrief or records
the exercise answers, one row per session (a later debrief of the same session replaces
it, atomically). No words.
"""

from collections import Counter
from collections.abc import Mapping
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import LANGUAGE_CORRECTION_TREND_SESSIONS
from src.domains.language_learning.models import LanguageSessionMetrics


async def record_session(
    db: AsyncSession,
    *,
    owner: UUID,
    attempt: UUID,
    language: str,
    level: str,
    activity: str,
    situation: str | None,
    modality: str,
    objectives: tuple[int, int],
    corrections: Mapping[str, int],
    entries_added: int,
    challenge: str | None,
    now: datetime,
) -> None:
    """Upsert the session's summary; a newer debrief of the session replaces the older one."""
    met, total = objectives
    values = {
        "language": language,
        "level": level,
        "activity": activity,
        "situation": situation,
        "modality": modality,
        "objectives_met": met,
        "objectives_total": total,
        "corrections": dict(corrections),
        "entries_added": entries_added,
        "challenge": challenge,
        "updated_at": now,
    }
    statement = pg_insert(LanguageSessionMetrics).values(
        attempt_id=attempt, user_id=owner, created_at=now, **values
    )
    await db.execute(
        statement.on_conflict_do_update(constraint="uq_language_metrics_attempt", set_=values)
    )


async def recent_corrections(db: AsyncSession, owner: UUID, language: str) -> dict[str, int]:
    """Correction categories over the latest debriefed sessions, most frequent first."""
    rows = await db.scalars(
        select(LanguageSessionMetrics.corrections)
        .where(
            LanguageSessionMetrics.user_id == owner,
            LanguageSessionMetrics.language == language,
        )
        .order_by(LanguageSessionMetrics.created_at.desc(), LanguageSessionMetrics.id)
        .limit(LANGUAGE_CORRECTION_TREND_SESSIONS)
    )
    counter: Counter[str] = Counter()
    for corrections in rows:
        counter.update(corrections)
    return dict(counter.most_common())
