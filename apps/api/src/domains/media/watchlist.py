"""Independent Cinema and Stream lists through one bounded persistence door.

A work is kept with a snapshot read from TMDB (never from the client), at most
``MEDIA_WATCHLIST_MAX`` per list: the ceiling is counted under the account's lock in
the insert's own transaction (``owner_lock``, ADR-319's door), so two concurrent keeps
never pass it. Keeping a typed work twice answers its row; dropping one it has not is
no error. The list is read newest first, every ordering ending on the key, its total
exact beside the page (ADR-185).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Final
from uuid import UUID

from sqlalchemy import delete, exists, func, or_, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.core.constants import MEDIA_TMDB_POSTER_SIZE, MEDIA_WATCHLIST_MAX
from src.domains.media.cinema import Film
from src.domains.media.models import MediaPreferences, MediaWatchlistItem
from src.domains.media.schemas import WatchlistItemResponse
from src.domains.media.urls import tmdb_image_url
from src.domains.media.works import WatchlistScope, WorkKind, WorkRef, WorkSnapshot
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


def item_response(item: MediaWatchlistItem) -> WatchlistItemResponse:
    """Render the saved film snapshot without reading or projecting TV broadcasts."""
    return WatchlistItemResponse(
        tmdb_id=item.tmdb_id,
        title=item.title,
        original_title=item.original_title,
        release_date=item.release_date,
        poster_url=tmdb_image_url(MEDIA_TMDB_POSTER_SIZE, item.poster_path),
        added_at=item.created_at,
    )


async def find_kept(
    db: AsyncSession, user_id: UUID, tmdb_id: int, *, scope: WatchlistScope = "cinema"
) -> MediaWatchlistItem | None:
    """The person's row for a film, or ``None`` when they do not keep it."""
    return await find_kept_work(db, user_id, WorkRef(kind="movie", tmdb_id=tmdb_id), scope=scope)


async def find_kept_work(
    db: AsyncSession, user_id: UUID, ref: WorkRef, *, scope: WatchlistScope = "stream"
) -> MediaWatchlistItem | None:
    """Find one typed identity in its owner's list, without crossing account boundaries."""
    found = await db.execute(
        select(MediaWatchlistItem).where(
            MediaWatchlistItem.user_id == user_id,
            MediaWatchlistItem.scope == scope,
            MediaWatchlistItem.kind == ref.kind,
            MediaWatchlistItem.tmdb_id == ref.tmdb_id,
        )
    )
    return found.scalar_one_or_none()


async def keep_film(
    db: AsyncSession, user_id: UUID, snapshot: FilmSnapshot, *, scope: WatchlistScope = "cinema"
) -> MediaWatchlistItem:
    """Keep a film in the chosen list without changing the other list's membership."""
    return await keep_work(
        db,
        user_id,
        WorkSnapshot(
            ref=WorkRef(kind="movie", tmdb_id=snapshot.tmdb_id),
            title=snapshot.title,
            original_title=snapshot.original_title,
            release_date=snapshot.release_date,
            poster_path=snapshot.poster_path,
        ),
        scope=scope,
    )


async def keep_work(
    db: AsyncSession, user_id: UUID, snapshot: WorkSnapshot, *, scope: WatchlistScope = "stream"
) -> MediaWatchlistItem:
    """Keep a typed work once within the chosen list's ceiling.

    Args:
        db: A session; the caller's request commits it.
        user_id: Whose list.
        snapshot: Server-read facts, obtained before this transaction.
        scope: The list whose membership changes.

    Returns:
        The new row, or the row this typed identity already had.

    Raises:
        WatchlistFull: The list holds its ceiling.
    """
    await hold_owner_lock(db, WATCHLIST_LOCK_SCOPE, user_id)
    existing = await find_kept_work(db, user_id, snapshot.ref, scope=scope)
    if existing is not None:
        return existing
    held = await db.scalar(
        select(func.count())
        .select_from(MediaWatchlistItem)
        .where(MediaWatchlistItem.user_id == user_id, MediaWatchlistItem.scope == scope)
    )
    if (held or 0) >= MEDIA_WATCHLIST_MAX:
        raise WatchlistFull
    item = MediaWatchlistItem(
        user_id=user_id,
        tmdb_id=snapshot.ref.tmdb_id,
        kind=snapshot.ref.kind,
        scope=scope,
        title=snapshot.title,
        original_title=snapshot.original_title,
        release_date=snapshot.release_date,
        poster_path=snapshot.poster_path,
    )
    db.add(item)
    await db.flush()
    return item


async def drop_film(
    db: AsyncSession, user_id: UUID, tmdb_id: int, *, scope: WatchlistScope = "cinema"
) -> bool:
    """Remove a legacy film without ever matching a series with the same number."""
    return await drop_work(db, user_id, WorkRef(kind="movie", tmdb_id=tmdb_id), scope=scope)


async def drop_work(
    db: AsyncSession, user_id: UUID, ref: WorkRef, *, scope: WatchlistScope = "stream"
) -> bool:
    """Remove a typed work, independently of provider availability.

    Returns:
        Whether the list held it; an absent work is already removed.
    """
    await hold_owner_lock(db, WATCHLIST_LOCK_SCOPE, user_id)
    result = await db.execute(
        delete(MediaWatchlistItem).where(
            MediaWatchlistItem.user_id == user_id,
            MediaWatchlistItem.scope == scope,
            MediaWatchlistItem.kind == ref.kind,
            MediaWatchlistItem.tmdb_id == ref.tmdb_id,
        )
    )
    return bool(getattr(result, "rowcount", 0))


async def read_page(
    db: AsyncSession, user_id: UUID, *, offset: int, limit: int, scope: WatchlistScope = "cinema"
) -> tuple[list[MediaWatchlistItem], int]:
    """Read only the films, with exactly the legacy response vocabulary."""
    return await read_work_page(db, user_id, scope=scope, kind="movie", offset=offset, limit=limit)


async def read_work_page(
    db: AsyncSession,
    user_id: UUID,
    *,
    kind: WorkKind | None,
    offset: int,
    limit: int,
    scope: WatchlistScope = "stream",
) -> tuple[list[MediaWatchlistItem], int]:
    """Read a stable page and its exact total in ONE statement, including an empty page.

    The aggregate is the left side of the join, so pagination cannot discard its count.
    Both sides read the same filtered CTE and MVCC snapshot. Ordering ends on the UUID.
    """
    query = select(MediaWatchlistItem).where(
        MediaWatchlistItem.user_id == user_id, MediaWatchlistItem.scope == scope
    )
    if kind is not None:
        query = query.where(MediaWatchlistItem.kind == kind)
    filtered = query.cte("kept_works")
    page = (
        select(filtered)
        .order_by(filtered.c.created_at.desc(), filtered.c.id.desc())
        .offset(offset)
        .limit(limit)
        .subquery()
    )
    item = aliased(MediaWatchlistItem, page)
    total = select(func.count().label("total")).select_from(filtered).subquery()
    rows = (
        await db.execute(
            select(item, total.c.total)
            .select_from(total.outerjoin(page, true()))
            .order_by(item.created_at.desc(), item.id.desc())
        )
    ).all()
    return [row[0] for row in rows if row[0] is not None], int(rows[0][1])


async def kept_work_refs(
    db: AsyncSession, user_id: UUID, *, scope: WatchlistScope = "stream"
) -> list[WorkRef]:
    """Read the entire bounded personal list as typed identities, newest first."""
    rows = await db.execute(
        select(MediaWatchlistItem.kind, MediaWatchlistItem.tmdb_id)
        .where(MediaWatchlistItem.user_id == user_id, MediaWatchlistItem.scope == scope)
        .order_by(MediaWatchlistItem.created_at.desc(), MediaWatchlistItem.id.desc())
    )
    return [WorkRef(kind=kind, tmdb_id=identifier) for kind, identifier in rows]


async def kept_ids(db: AsyncSession, user_id: UUID) -> list[int]:
    """Every film the person keeps, newest first: whole, never cut (the insert bounds it)."""
    found = await db.execute(
        select(MediaWatchlistItem.tmdb_id)
        .where(MediaWatchlistItem.user_id == user_id, MediaWatchlistItem.scope == "cinema")
        .order_by(MediaWatchlistItem.created_at.desc(), MediaWatchlistItem.id.desc())
    )
    return list(found.scalars().all())


async def kept_for_alerts(db: AsyncSession, user_id: UUID) -> list[MediaWatchlistItem]:
    """Every film the person keeps, with the last airing told of each (the airing alert)."""
    found = await db.execute(
        select(MediaWatchlistItem)
        .where(MediaWatchlistItem.user_id == user_id, MediaWatchlistItem.scope == "cinema")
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
            MediaWatchlistItem.kind == "movie",
            MediaWatchlistItem.scope == "cinema",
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
