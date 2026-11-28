"""Where to see a film: its upcoming broadcasts in a country's guide (Media, lot G).

A broadcast airs a film when its title's match key resolves to the film's TMDB id in the
guide's language (``media_title_matches``, the one matching of the section). Every
upcoming broadcast of the guide's coverage is counted; a film's list is cut at
``MEDIA_AIRINGS_MAX`` with its exact total beside it (ADR-185), in ONE statement per
read whatever the number of films asked.

What a read may claim, and what it may not (ADR-292):
- « airs nowhere » holds until the guide's coverage ends (``covered_until``), and only
  when every upcoming film-like broadcast of the guide was identified: while the
  matching pass has titles left (a fresh generation, TMDB failing), no count is exact,
  and a film the read did not find is « not known », never « nowhere »;
- a country with no guide, or a guide whose coverage has ended, was not read (``None``).

Every reader (the page's list and film dialog, the assistant's tools) goes through
``airings_of``: a read of the guide like any other — recorded, and starting the refresh
it is owed, as the guide's own reads do — whose failure is « not known », never
« nowhere ».
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy import Integer, any_, exists, func, literal, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MEDIA_AIRINGS_MAX
from src.domains.media.countries import country
from src.domains.media.models import MediaTitleMatch, MediaTvBroadcast, MediaTvChannel
from src.domains.media.schemas import TvAiringResponse
from src.domains.media.tv_guide import (
    active_guide,
    broadcast_response,
    channel_response,
    guide_snapshot,
    match_join,
)
from src.domains.media.tv_ingestion import note_guide_read, refresh_tv_source
from src.infrastructure.async_utils import safe_fire_and_forget

logger = structlog.get_logger(__name__)

_TMDB_IDS: Final = ARRAY(Integer)


@dataclass(frozen=True, slots=True)
class FilmAirings:
    """A film's upcoming broadcasts: the first ones, and how many — ``None`` when not exact."""

    airings: list[TvAiringResponse] = field(default_factory=list)
    total: int | None = 0


@dataclass(frozen=True, slots=True)
class GuideAirings:
    """What one read of a guide says of the films asked.

    Attributes:
        films: Each film found airing, by its TMDB id.
        covered_until: Where the guide's coverage ends: « nowhere » means « not before ».
        undecided_from: Where the identification stops: the start of the earliest upcoming
            film-like broadcast the matching pass has not decided; ``None`` when it decided
            every one.
    """

    films: dict[int, FilmAirings]
    covered_until: datetime
    undecided_from: datetime | None = None

    @property
    def exact(self) -> bool:
        """Whether every upcoming film-like broadcast was identified.

        A film not found then airs nowhere until ``covered_until``, and each total is exact.
        """
        return self.undecided_from is None

    def identified_before(self, instant: datetime) -> bool:
        """Whether every film-like broadcast starting before ``instant`` was identified.

        What a reader of a window needs: a broadcast still undecided further on cannot be an
        airing of the window, so a guide a refresh just lengthened answers for the hours
        ahead while its last days are being identified.
        """
        return self.undecided_from is None or self.undecided_from >= instant


async def _undecided_from(
    db: AsyncSession, generation_id: UUID, language: str, now: datetime
) -> datetime | None:
    """The start of the earliest upcoming film-like broadcast with no matching decision yet."""
    decided = exists().where(
        MediaTitleMatch.language == language,
        MediaTitleMatch.match_key == MediaTvBroadcast.match_key,
    )
    undecided: datetime | None = await db.scalar(
        select(MediaTvBroadcast.start_at)
        .where(
            MediaTvBroadcast.generation_id == generation_id,
            MediaTvBroadcast.stop_at > now,
            MediaTvBroadcast.match_key.is_not(None),
            ~decided,
        )
        .order_by(MediaTvBroadcast.start_at)
        .limit(1)
    )
    return undecided


async def read_airings(
    db: AsyncSession,
    country_code: str,
    tmdb_ids: Sequence[int],
    *,
    now: datetime,
    limit: int = MEDIA_AIRINGS_MAX,
) -> GuideAirings | None:
    """The upcoming broadcasts of each film asked, in the country's active guide.

    Args:
        db: A session (reads only).
        country_code: A declared country.
        tmdb_ids: The films (an empty list reads none, the guide's state still said).
        now: The present: a broadcast still airing is upcoming, one ended is not.
        limit: How many broadcasts of one film to keep, in start order.

    Returns:
        What the guide says of the films; ``None`` when the country has no guide to
        read, or the guide's coverage has ended.
    """
    guide = await active_guide(db, country_code)
    if guide is None or guide.generation is None:
        return None
    covered_until = guide.generation.coverage_end
    if covered_until is None or covered_until <= now:
        return None
    undecided_from = await _undecided_from(db, guide.generation.id, guide.source.language, now)
    exact = undecided_from is None
    films: dict[int, FilmAirings] = {}
    if not tmdb_ids:
        return GuideAirings(films, covered_until, undecided_from)
    joined = match_join(guide.source.language)
    ranked = (
        select(
            MediaTvBroadcast.id.label("broadcast_id"),
            func.row_number()
            .over(
                partition_by=MediaTitleMatch.tmdb_id,
                order_by=(MediaTvBroadcast.start_at, MediaTvBroadcast.id),
            )
            .label("place"),
            func.count().over(partition_by=MediaTitleMatch.tmdb_id).label("total"),
        )
        .join(MediaTitleMatch, joined)
        .where(
            MediaTvBroadcast.generation_id == guide.generation.id,
            MediaTvBroadcast.stop_at > now,
            MediaTitleMatch.tmdb_id == any_(literal(list(tmdb_ids), _TMDB_IDS)),
        )
        .subquery()
    )
    rows = (
        await db.execute(
            select(MediaTvBroadcast, MediaTvChannel, MediaTitleMatch, ranked.c.total)
            .join(ranked, ranked.c.broadcast_id == MediaTvBroadcast.id)
            .join(MediaTvChannel, MediaTvChannel.id == MediaTvBroadcast.channel_id)
            .join(MediaTitleMatch, joined)
            .where(ranked.c.place <= limit)
            .order_by(MediaTitleMatch.tmdb_id, MediaTvBroadcast.start_at, MediaTvBroadcast.id)
        )
    ).all()
    for broadcast, channel, match, total in rows:
        if match.tmdb_id is None:
            continue
        held = films.setdefault(match.tmdb_id, FilmAirings(total=int(total) if exact else None))
        held.airings.append(
            TvAiringResponse(
                channel=channel_response(channel, guide.place.code),
                broadcast=broadcast_response(broadcast, channel.source_id, guide.place.code, match),
            )
        )
    return GuideAirings(films, covered_until, undecided_from)


async def _note_read(code: str) -> None:
    """Record a read of the guide and start the ONE refresh it is owed (the guide's rule)."""
    if country(code) is None:
        return
    try:
        if await note_guide_read(code):
            safe_fire_and_forget(refresh_tv_source(code))
    except (SQLAlchemyError, OSError) as exc:
        # The read itself still runs: what the guide holds is what it says.
        logger.warning("media_guide_read_unrecorded", country=code, error_type=type(exc).__name__)


async def airings_of(
    country_code: str, tmdb_ids: Sequence[int], *, limit: int = MEDIA_AIRINGS_MAX
) -> GuideAirings | None:
    """Where each film airs, read on ONE snapshot of the country's guide.

    Args:
        country_code: A declared country.
        tmdb_ids: The films.
        limit: How many broadcasts of one film to keep, in start order.

    Returns:
        ``read_airings``'s answer; ``None`` also when the read failed (logged by its kind),
        so that a reader says « not known », never « nowhere ».
    """
    await _note_read(country_code)
    try:
        async with guide_snapshot() as db:
            return await read_airings(
                db, country_code, tmdb_ids, now=datetime.now(UTC), limit=limit
            )
    except (SQLAlchemyError, OSError) as exc:
        logger.warning(
            "media_airings_unreadable", country=country_code, error_type=type(exc).__name__
        )
        return None


def film_airings(read: GuideAirings | None, tmdb_id: int) -> FilmAirings | None:
    """One film's airings from a read; ``None`` when nothing is known of it.

    What the read found is said (its total ``None`` while some broadcasts await their
    identification); a film it did not find airs nowhere until ``covered_until`` only
    when the read was exact.
    """
    if read is None:
        return None
    found = read.films.get(tmdb_id)
    if found is not None:
        return found
    return FilmAirings() if read.exact else None
