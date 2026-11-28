"""The TV titles waiting for a TMDB match, and the decisions filed for them.

A decision is filed per (language, key) and kept across generations: tonight's film
and the same film next month share one row. A title is pending when no decision for
it is fresher than ``fresh_after``; the oldest airing first, so tonight's films are
matched before next week's.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.media.cinema import Film
from src.domains.media.models import (
    GenerationState,
    MediaTitleMatch,
    MediaTvBroadcast,
    MediaTvGeneration,
    MediaTvSource,
)


@dataclass(frozen=True, slots=True)
class PendingTitle:
    """A film of the guide with no fresh decision: its first airing still to come."""

    match_key: str
    title: str
    year: int | None
    slot_minutes: float
    start_at: datetime


@dataclass(frozen=True, slots=True)
class TitleDecision:
    """The film a key designates, or ``None`` (« no film matches »)."""

    match_key: str
    film: Film | None


async def read_generations(
    db: AsyncSession, *, now: datetime, requested_within: timedelta
) -> list[tuple[str, UUID]]:
    """The active generation of every guide someone read lately, by country code.

    Args:
        db: A session.
        now: The present.
        requested_within: How recent a read must be.

    Returns:
        ``(source key, generation id)`` pairs, ordered by key.
    """
    rows = await db.execute(
        select(MediaTvSource.key, MediaTvGeneration.id)
        .join(MediaTvGeneration, MediaTvGeneration.source_key == MediaTvSource.key)
        .where(
            MediaTvGeneration.state == GenerationState.ACTIVE,
            MediaTvSource.last_requested_at >= now - requested_within,
        )
        .order_by(MediaTvSource.key)
    )
    return [(key, generation_id) for key, generation_id in rows.tuples()]


async def pending_titles(
    db: AsyncSession,
    generation_id: UUID,
    *,
    language: str,
    now: datetime,
    fresh_after: datetime,
    limit: int,
) -> list[PendingTitle]:
    """The generation's films still airing whose key has no fresh decision.

    Args:
        db: A session.
        generation_id: The active generation.
        language: The guide's language (decisions are filed per language).
        now: The present (a film already over is not worth a request).
        fresh_after: A decision checked after this instant still holds.
        limit: How many titles at most.

    Returns:
        One title per key, from its first airing still to come, the soonest first.
    """
    fresh = exists().where(
        MediaTitleMatch.language == language,
        MediaTitleMatch.match_key == MediaTvBroadcast.match_key,
        MediaTitleMatch.checked_at > fresh_after,
    )
    first = (
        select(
            MediaTvBroadcast.match_key,
            MediaTvBroadcast.title,
            MediaTvBroadcast.year,
            MediaTvBroadcast.start_at,
            MediaTvBroadcast.stop_at,
        )
        .where(
            MediaTvBroadcast.generation_id == generation_id,
            MediaTvBroadcast.match_key.is_not(None),
            MediaTvBroadcast.stop_at > now,
            ~fresh,
        )
        .distinct(MediaTvBroadcast.match_key)
        .order_by(MediaTvBroadcast.match_key, MediaTvBroadcast.start_at)
        .subquery()
    )
    rows = await db.execute(
        select(first).order_by(first.c.start_at, first.c.match_key).limit(max(limit, 0))
    )
    return [
        PendingTitle(
            match_key=row.match_key,
            title=row.title,
            year=row.year,
            slot_minutes=(row.stop_at - row.start_at).total_seconds() / 60,
            start_at=row.start_at,
        )
        for row in rows
    ]


async def save_decisions(
    db: AsyncSession, language: str, decisions: Sequence[TitleDecision], *, now: datetime
) -> None:
    """File decisions, replacing whatever an older check decided for the same keys.

    Args:
        db: A session (the caller commits).
        language: The guides' language.
        decisions: The decisions, each key once.
        now: When they were checked.
    """
    # One statement may not touch a row twice: a key decided twice keeps its last word.
    unique = {decision.match_key: decision for decision in decisions}
    if not unique:
        return
    statement = pg_insert(MediaTitleMatch).values(
        [_row(language, decision, now) for decision in unique.values()]
    )
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=[MediaTitleMatch.language, MediaTitleMatch.match_key],
            set_={column: statement.excluded[column] for column in _REPLACED},
        )
    )


#: What a newer check replaces (the key and the creation stay).
_REPLACED = (
    "tmdb_id",
    "title",
    "release_year",
    "vote_average",
    "vote_count",
    "poster_path",
    "backdrop_path",
    "checked_at",
    "updated_at",
)


def _row(language: str, decision: TitleDecision, now: datetime) -> dict[str, object]:
    film = decision.film
    filed: dict[str, object] = {
        "language": language,
        "match_key": decision.match_key,
        "checked_at": now,
        "created_at": now,
        "updated_at": now,
    }
    if film is None:
        return {
            **filed,
            "tmdb_id": None,
            "title": None,
            "release_year": None,
            "vote_average": None,
            "vote_count": 0,
            "poster_path": None,
            "backdrop_path": None,
        }
    return {
        **filed,
        "tmdb_id": film.tmdb_id,
        "title": film.title,
        "release_year": film.release_date.year if film.release_date else None,
        "vote_average": film.vote_average,
        "vote_count": film.vote_count,
        "poster_path": film.poster_path,
        "backdrop_path": film.backdrop_path,
    }
