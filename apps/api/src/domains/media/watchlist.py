"""The films a person keeps to watch (Media, lot G): their own list, bounded and exact.

A film is kept with a snapshot read from TMDB (never from the client), at most
``MEDIA_WATCHLIST_MAX`` per person: the ceiling is counted under the account's lock in
the insert's own transaction (``owner_lock``, ADR-319's door), so two concurrent keeps
never pass it. Keeping a film twice answers the row it has; dropping one it has not is
no error. The list is read newest first, every ordering ending on the key, its total
exact beside the page (ADR-185).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Final
from uuid import UUID

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MEDIA_TMDB_POSTER_SIZE, MEDIA_WATCHLIST_MAX
from src.domains.media.cinema import Film
from src.domains.media.models import MediaPreferences, MediaWatchlistItem
from src.domains.media.schemas import WatchlistItemResponse
from src.domains.media.tv_airings import FilmAirings
from src.domains.media.urls import tmdb_image_url
from src.infrastructure.database.owner_lock import hold_owner_lock

#: The lock a keep holds while it counts the list (one per account).
WATCHLIST_LOCK_SCOPE: Final = "media_watchlist"


class WatchlistFull(Exception):
    """The person's list holds its ceiling: nothing was kept."""


@dataclass(frozen=True, slots=True)
class FilmSnapshot:
    """What the list shows of a film without TMDB."""

    tmdb_id: int
    title: str
    original_title: str | None
    release_date: date | None
    poster_path: str | None


def snapshot_of(film: Film) -> FilmSnapshot:
    """The snapshot of a film TMDB answered."""
    return FilmSnapshot(
        tmdb_id=film.tmdb_id,
        title=film.title,
        original_title=film.original_title,
        release_date=film.release_date,
        poster_path=film.poster_path,
    )


def item_response(
    item: MediaWatchlistItem, airings: FilmAirings | None = None
) -> WatchlistItemResponse:
    """A kept film as the list shows it, with its next broadcast when the guide has one.

    ``airings`` is ``None`` when nothing is known of where the film airs (the guide was not
    read, or is still identifying its films): the count is then ``None``, never a 0 that
    would say the film airs nowhere.
    """
    return WatchlistItemResponse(
        tmdb_id=item.tmdb_id,
        title=item.title,
        original_title=item.original_title,
        release_date=item.release_date,
        poster_url=tmdb_image_url(MEDIA_TMDB_POSTER_SIZE, item.poster_path),
        added_at=item.created_at,
        next_airing=airings.airings[0] if airings and airings.airings else None,
        airings_total=airings.total if airings is not None else None,
    )


async def find_kept(db: AsyncSession, user_id: UUID, tmdb_id: int) -> MediaWatchlistItem | None:
    """The person's row for a film, or ``None`` when they do not keep it."""
    found = await db.execute(
        select(MediaWatchlistItem).where(
            MediaWatchlistItem.user_id == user_id, MediaWatchlistItem.tmdb_id == tmdb_id
        )
    )
    return found.scalar_one_or_none()


async def keep_film(db: AsyncSession, user_id: UUID, snapshot: FilmSnapshot) -> MediaWatchlistItem:
    """Keep a film, once, within the ceiling.

    Args:
        db: A session; the caller's request commits it.
        user_id: Whose list.
        snapshot: The film, as TMDB answered it.

    Returns:
        The row: the new one, or the one the film already had.

    Raises:
        WatchlistFull: The list holds its ceiling.
    """
    await hold_owner_lock(db, WATCHLIST_LOCK_SCOPE, user_id)
    existing = await find_kept(db, user_id, snapshot.tmdb_id)
    if existing is not None:
        return existing
    held = await db.scalar(
        select(func.count())
        .select_from(MediaWatchlistItem)
        .where(MediaWatchlistItem.user_id == user_id)
    )
    if (held or 0) >= MEDIA_WATCHLIST_MAX:
        raise WatchlistFull
    item = MediaWatchlistItem(
        user_id=user_id,
        tmdb_id=snapshot.tmdb_id,
        title=snapshot.title,
        original_title=snapshot.original_title,
        release_date=snapshot.release_date,
        poster_path=snapshot.poster_path,
    )
    db.add(item)
    await db.flush()
    return item


async def drop_film(db: AsyncSession, user_id: UUID, tmdb_id: int) -> bool:
    """Take a film out of the person's list.

    Returns:
        Whether the list held it (dropping a film it does not hold is no error).
    """
    result = await db.execute(
        delete(MediaWatchlistItem).where(
            MediaWatchlistItem.user_id == user_id, MediaWatchlistItem.tmdb_id == tmdb_id
        )
    )
    return bool(getattr(result, "rowcount", 0))


async def read_page(
    db: AsyncSession, user_id: UUID, *, offset: int, limit: int
) -> tuple[list[MediaWatchlistItem], int]:
    """A page of the person's list, newest first, and how many films it holds.

    The page and its total come from one statement; a page past the end reads the total
    on its own (no row carries it then).
    """
    rows = (
        await db.execute(
            select(MediaWatchlistItem, func.count().over().label("total"))
            .where(MediaWatchlistItem.user_id == user_id)
            .order_by(MediaWatchlistItem.created_at.desc(), MediaWatchlistItem.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    if rows:
        return [row[0] for row in rows], int(rows[0][1])
    total = await db.scalar(
        select(func.count())
        .select_from(MediaWatchlistItem)
        .where(MediaWatchlistItem.user_id == user_id)
    )
    return [], int(total or 0)


async def kept_ids(db: AsyncSession, user_id: UUID) -> list[int]:
    """Every film the person keeps, newest first: whole, never cut (the insert bounds it)."""
    found = await db.execute(
        select(MediaWatchlistItem.tmdb_id)
        .where(MediaWatchlistItem.user_id == user_id)
        .order_by(MediaWatchlistItem.created_at.desc(), MediaWatchlistItem.id.desc())
    )
    return list(found.scalars().all())


async def kept_for_alerts(db: AsyncSession, user_id: UUID) -> list[MediaWatchlistItem]:
    """Every film the person keeps, with the last airing told of each (the airing alert)."""
    found = await db.execute(
        select(MediaWatchlistItem)
        .where(MediaWatchlistItem.user_id == user_id)
        .order_by(MediaWatchlistItem.created_at.desc(), MediaWatchlistItem.id.desc())
    )
    return list(found.scalars().all())


async def claim_airing(
    db: AsyncSession, *, item_id: UUID, user_id: UUID, start: datetime, day_start: datetime
) -> bool:
    """Claim the telling of one airing: once a TV day for a film, and only forward.

    ONE conditional statement, so two sweeps never both win: the row moves only when the last
    airing told starts before the airing's TV day (none was told that day, nor later), and
    only while the person still wants to be told (an opt-out written meanwhile claims
    nothing). The caller commits before any push.

    Args:
        db: A session the caller commits.
        item_id: The kept film's row.
        user_id: Whose list (the row must be theirs).
        start: When the airing starts (the new last airing told).
        day_start: When the guide's TV day of the airing begins.

    Returns:
        Whether this call won the claim.
    """
    opted_in = exists().where(
        MediaPreferences.user_id == user_id, MediaPreferences.airing_alerts.is_(True)
    )
    claimed = await db.execute(
        update(MediaWatchlistItem)
        .where(
            MediaWatchlistItem.id == item_id,
            MediaWatchlistItem.user_id == user_id,
            or_(
                MediaWatchlistItem.alerted_airing_at.is_(None),
                MediaWatchlistItem.alerted_airing_at < day_start,
            ),
            opted_in,
        )
        .values(alerted_airing_at=start)
        .returning(MediaWatchlistItem.id)
    )
    return claimed.scalar_one_or_none() is not None
