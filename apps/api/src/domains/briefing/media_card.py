"""The Media card: tonight on the person's screens (Media, lot I).

A read beside the provider cards of ``fetchers.py``, with the same contract: a populated
``MediaData``, or ``ConnectorNotConfiguredError`` when the instance switched the section off —
read at call time (ADR-280). The person's choices (their country, their favourite channels) and
their kept films are read by the section's own door (``media/person_tonight.py``), on a session
closed before the guide and TMDB are asked: the briefing gathers its fetchers in parallel, and
an ``AsyncSession`` is never shared across concurrent tasks nor held across a wait (ADR-304).

The picks are the section's own (``domains/media/tonight.py``), shown as they are; the kept
films' airings come through the ONE airings door, which also notes the person's read of the
guide — so a guide stays refreshed while someone looks at it from their home. That door is
asked HERE, never by the one the picks come through: a reader nobody is looking through (the
heartbeat) reads the same picks without it. Nothing here asks a model, and the briefing's
synthesis never reads the card (``SECTIONS_NOT_SUMMARISED``). The card is cache-eligible: the
cinema's best-rated view is a TMDB read, a slow source the progressive load never waits for.
"""

from __future__ import annotations

from uuid import UUID

from src.domains.briefing.exceptions import ConnectorNotConfiguredError
from src.domains.briefing.schemas import MediaData, MediaTonightPick
from src.domains.media.person_tonight import NotServed, read_person_tonight
from src.domains.media.schemas import GuideState
from src.domains.media.tonight import kept_tonight
from src.domains.media.tv_airings import airings_of


async def fetch_media(*, user_id: UUID, language: str) -> MediaData:
    """Tonight's picks, the cinema's best-rated film and the person's kept films airing tonight.

    Args:
        user_id: Whose home.
        language: Their language (the films' words, and the country when they chose none).

    Returns:
        The card's payload; each source says why it has nothing (ADR-292).

    Raises:
        ConnectorNotConfiguredError: when the instance switched the section off — read AT CALL
            TIME (ADR-280) — or the person's country is no longer one the section serves.
    """
    tonight = await read_person_tonight(user_id, language)
    if isinstance(tonight, NotServed):
        raise ConnectorNotConfiguredError("media")
    picks, place = tonight.picks, tonight.place
    kept = [ref.tmdb_id for ref in tonight.kept_refs if ref.kind == "movie"]
    # Asked even when nothing is kept: the door notes the read that keeps the guide refreshed.
    airings = kept_tonight(
        await airings_of(place.code, kept), kept=bool(kept), zone=place.zone, now=tonight.now
    )
    return MediaData(
        country=place.code,
        zone=place.zone.key,
        day=picks.tv_day if picks.guide_state is GuideState.READY else None,
        guide_state=picks.guide_state,
        pool=picks.pool,
        broadcasts=[
            MediaTonightPick(broadcast=candidate.broadcast, channel=candidate.channel)
            for candidate in picks.broadcasts
        ],
        cinema_state=picks.cinema_state,
        film=picks.film,
        kept_state=airings.state,
        kept=airings.airings,
        kept_found=airings.found,
        kept_exact=airings.exact,
        stream=picks.stream,
    )


__all__ = ["fetch_media"]
