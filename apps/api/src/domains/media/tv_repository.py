"""TV guide persistence operations (design 2026-11-26).

Every function runs on the caller's session and commits nothing: the refresh
opens one short session per step (ADR-304), so no transaction is ever open
across the download. A refresh holds its source by a CLAIM (owner token and
lease, CLAUDE.md Persistence): taking it, renewing it, releasing it and
switching the generation are each one statement or one transaction conditioned
on the token, so a refresh whose lease another one took over can neither
renew, nor switch, nor release.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NamedTuple
from uuid import UUID, uuid4

from sqlalchemy import delete, exists, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.media.models import (
    GenerationState,
    MediaTvBroadcast,
    MediaTvChannel,
    MediaTvGeneration,
    MediaTvSource,
)
from src.domains.media.tv_genres import TvGenre
from src.domains.media.xmltv_parser import TvBroadcastRecord, TvChannelRecord


@dataclass(frozen=True, slots=True)
class SourceClaim:
    """What a refresh holding its source knows before downloading."""

    etag: str | None
    last_modified: str | None
    has_active_generation: bool


async def _ensure_source(db: AsyncSession, key: str, now: datetime) -> None:
    await db.execute(
        pg_insert(MediaTvSource)
        .values(key=key, created_at=now, updated_at=now)
        .on_conflict_do_nothing(index_elements=[MediaTvSource.key])
    )


async def claim_source(
    db: AsyncSession, key: str, token: UUID, *, now: datetime, lease: timedelta
) -> SourceClaim | None:
    """Take a source for one refresh, unless a live claim holds it.

    A ``building`` generation of the source belongs to nobody once the claim is
    ours (its refresh died with its lease): it is removed here.

    Args:
        db: The caller's session.
        key: The country.
        token: This refresh's owner token.
        now: The current instant.
        lease: How long the claim lasts without renewal.

    Returns:
        The conditional headers to send, or ``None`` when another refresh holds it.
    """
    await _ensure_source(db, key, now)
    taken = await db.execute(
        update(MediaTvSource)
        .where(
            MediaTvSource.key == key,
            or_(MediaTvSource.claim_token.is_(None), MediaTvSource.claim_expires_at < now),
        )
        .values(claim_token=token, claim_expires_at=now + lease, updated_at=now)
        .returning(MediaTvSource.etag, MediaTvSource.last_modified)
    )
    row = taken.one_or_none()
    if row is None:
        return None
    await db.execute(
        delete(MediaTvGeneration).where(
            MediaTvGeneration.source_key == key,
            MediaTvGeneration.state == GenerationState.BUILDING,
        )
    )
    active = await db.scalar(
        select(
            exists().where(
                MediaTvGeneration.source_key == key,
                MediaTvGeneration.state == GenerationState.ACTIVE,
            )
        )
    )
    return SourceClaim(
        etag=row.etag, last_modified=row.last_modified, has_active_generation=bool(active)
    )


async def renew_claim(
    db: AsyncSession, key: str, token: UUID, *, now: datetime, lease: timedelta
) -> bool:
    """Extend this refresh's claim; ``False`` when it was taken over."""
    renewed = await db.execute(
        update(MediaTvSource)
        .where(MediaTvSource.key == key, MediaTvSource.claim_token == token)
        .values(claim_expires_at=now + lease, updated_at=now)
        .returning(MediaTvSource.key)
    )
    return renewed.one_or_none() is not None


async def release_claim(
    db: AsyncSession, key: str, token: UUID, *, outcome: str, now: datetime
) -> bool:
    """Release this refresh's claim with its outcome; ``False`` when it was taken over."""
    released = await db.execute(
        update(MediaTvSource)
        .where(MediaTvSource.key == key, MediaTvSource.claim_token == token)
        .values(
            claim_token=None,
            claim_expires_at=None,
            checked_at=now,
            last_outcome=outcome,
            updated_at=now,
        )
        .returning(MediaTvSource.key)
    )
    return released.one_or_none() is not None


async def create_generation(db: AsyncSession, key: str, token: UUID, *, now: datetime) -> UUID:
    """Open a ``building`` generation for this refresh."""
    generation_id = uuid4()
    await db.execute(
        insert(MediaTvGeneration).values(
            id=generation_id,
            source_key=key,
            state=GenerationState.BUILDING,
            claim_token=token,
            channel_count=0,
            broadcast_count=0,
            created_at=now,
            updated_at=now,
        )
    )
    return generation_id


async def insert_channels(
    db: AsyncSession, generation_id: UUID, records: Sequence[TvChannelRecord]
) -> dict[str, UUID]:
    """Write a batch's channels; their ids, by source id."""
    if not records:
        return {}
    ids = {record.source_id: uuid4() for record in records}
    await db.execute(
        insert(MediaTvChannel),
        [
            {
                "id": ids[record.source_id],
                "generation_id": generation_id,
                "source_id": record.source_id,
                "name": record.name,
                "logo_url": record.logo_url,
                "rank": record.rank,
            }
            for record in records
        ],
    )
    return ids


class BroadcastCounts(NamedTuple):
    """What one batch wrote."""

    written: int
    categorized: int


async def insert_broadcasts(
    db: AsyncSession,
    generation_id: UUID,
    channel_ids: Mapping[str, UUID],
    records: Sequence[TvBroadcastRecord],
) -> BroadcastCounts:
    """Write a batch's broadcasts; how many were written, and how many carry a genre."""
    rows = [
        {
            "id": uuid4(),
            "generation_id": generation_id,
            "channel_id": channel_ids[record.channel_source_id],
            "start_at": record.start_at,
            "stop_at": record.stop_at,
            "title": record.title,
            "subtitle": record.subtitle,
            "description": record.description,
            "categories": list(record.categories),
            "genre": record.genre,
            "image_url": record.image_url,
            "rating_system": record.rating_system,
            "rating_value": record.rating_value,
            "age_rating": record.age_rating,
            "star_rating": record.star_rating,
            "season": record.season,
            "episode": record.episode,
            "year": record.year,
            "countries": list(record.countries),
            "credits": {role: list(names) for role, names in record.credits.items()},
            "is_new": record.is_new,
            "is_rerun": record.is_rerun,
            "has_subtitles": record.has_subtitles,
            "audio_described": record.audio_described,
            "title_folded": record.title_folded,
            "search_folded": record.search_folded,
            "match_key": record.match_key,
        }
        for record in records
        if record.channel_source_id in channel_ids
    ]
    if rows:
        await db.execute(insert(MediaTvBroadcast), rows)
    categorized = sum(1 for row in rows if row["genre"] is not TvGenre.OTHER)
    return BroadcastCounts(written=len(rows), categorized=categorized)


@dataclass(frozen=True, slots=True)
class GenerationSummary:
    """What a built generation holds, recorded when it is switched on."""

    channel_count: int
    broadcast_count: int
    categorized_count: int
    coverage_start: datetime | None
    coverage_end: datetime | None
    etag: str | None
    last_modified: str | None


async def activate_generation(
    db: AsyncSession,
    key: str,
    generation_id: UUID,
    token: UUID,
    summary: GenerationSummary,
    *,
    outcome: str,
    now: datetime,
) -> bool:
    """Switch the built generation on and the previous one off, in the caller's transaction.

    The source row is locked first and the switch happens only while this
    refresh still holds the claim; the previous active generation is deleted
    with its channels and broadcasts.

    Returns:
        ``False`` (nothing changed) when the claim was taken over.
    """
    holder = await db.scalar(
        select(MediaTvSource.claim_token).where(MediaTvSource.key == key).with_for_update()
    )
    if holder != token:
        return False
    await db.execute(
        delete(MediaTvGeneration).where(
            MediaTvGeneration.source_key == key,
            MediaTvGeneration.state == GenerationState.ACTIVE,
        )
    )
    await db.execute(
        update(MediaTvGeneration)
        .where(
            MediaTvGeneration.id == generation_id,
            MediaTvGeneration.state == GenerationState.BUILDING,
        )
        .values(
            state=GenerationState.ACTIVE,
            channel_count=summary.channel_count,
            broadcast_count=summary.broadcast_count,
            categorized_count=summary.categorized_count,
            coverage_start=summary.coverage_start,
            coverage_end=summary.coverage_end,
            completed_at=now,
            updated_at=now,
        )
    )
    await db.execute(
        update(MediaTvSource)
        .where(MediaTvSource.key == key)
        .values(
            etag=summary.etag,
            last_modified=summary.last_modified,
            succeeded_at=now,
            checked_at=now,
            last_outcome=outcome,
            claim_token=None,
            claim_expires_at=None,
            updated_at=now,
        )
    )
    return True


async def discard_generation(db: AsyncSession, generation_id: UUID) -> None:
    """Remove a generation that will never be switched on (its content goes with it)."""
    await db.execute(
        delete(MediaTvGeneration).where(
            MediaTvGeneration.id == generation_id,
            MediaTvGeneration.state == GenerationState.BUILDING,
        )
    )


async def note_requested(
    db: AsyncSession, key: str, *, now: datetime, resolution: timedelta
) -> None:
    """Record that someone read the guide (it keeps being refreshed while read).

    A read within ``resolution`` of the recorded one writes nothing: the sweep only
    asks whether the guide was read in the last days, and a page read is not a write.
    """
    statement = pg_insert(MediaTvSource).values(
        key=key, last_requested_at=now, created_at=now, updated_at=now
    )
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=[MediaTvSource.key],
            set_={"last_requested_at": now, "updated_at": now},
            where=or_(
                MediaTvSource.last_requested_at.is_(None),
                MediaTvSource.last_requested_at < now - resolution,
            ),
        )
    )


async def active_generation(db: AsyncSession, key: str) -> MediaTvGeneration | None:
    """The generation readers read, if any."""
    found = await db.execute(
        select(MediaTvGeneration).where(
            MediaTvGeneration.source_key == key,
            MediaTvGeneration.state == GenerationState.ACTIVE,
        )
    )
    return found.scalar_one_or_none()


async def refresh_wanted(
    db: AsyncSession, key: str, *, now: datetime, retry_after: timedelta
) -> bool:
    """Whether a READ may start the source's refresh now.

    Only when nothing serves, no live claim holds the source and no refresh was
    attempted within ``retry_after``: a source that fails is never downloaded again per
    read (the leader's sweep keeps retrying it at its own cadence). The claim still
    refuses two refreshes at once; this refuses one right after another.

    Args:
        db: A session.
        key: The country.
        now: The present.
        retry_after: How long an attempt holds the next one back.

    Returns:
        True when the read may start a refresh.
    """
    if await active_generation(db, key) is not None:
        return False
    found = await db.execute(
        select(
            MediaTvSource.claim_token, MediaTvSource.claim_expires_at, MediaTvSource.checked_at
        ).where(MediaTvSource.key == key)
    )
    row = found.one_or_none()
    if row is None:
        return True
    held = row.claim_token is not None and (
        row.claim_expires_at is None or row.claim_expires_at > now
    )
    attempted = row.checked_at is not None and row.checked_at > now - retry_after
    return not held and not attempted


async def due_source_keys(
    db: AsyncSession, *, now: datetime, refresh_after: timedelta, requested_within: timedelta
) -> list[str]:
    """The guides to refresh: read recently, and never built or not checked lately."""
    has_active = exists().where(
        MediaTvGeneration.source_key == MediaTvSource.key,
        MediaTvGeneration.state == GenerationState.ACTIVE,
    )
    rows = await db.scalars(
        select(MediaTvSource.key)
        .where(
            MediaTvSource.last_requested_at >= now - requested_within,
            or_(
                ~has_active,
                MediaTvSource.checked_at.is_(None),
                MediaTvSource.checked_at < now - refresh_after,
            ),
        )
        .order_by(MediaTvSource.key)
    )
    return list(rows)
