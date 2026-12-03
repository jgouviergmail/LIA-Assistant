"""The Media card: tonight on the person's screens (Media, lot I).

A read beside the provider cards of ``fetchers.py``, with the same contract: a populated
``MediaData``, or ``ConnectorNotConfiguredError`` when the instance switched the section off —
read at call time (ADR-280). The person's choices (their country, their favourite channels) and
their kept films are read on a session of its own, closed before the guide and TMDB are asked:
the briefing gathers its fetchers in parallel, and an ``AsyncSession`` is never shared across
concurrent tasks nor held across a wait (ADR-304).

The picks are the section's own (``domains/media/tonight.py``), shown as they are; the kept
films' airings come through the ONE airings door, which also notes the person's read of the
guide — so a guide stays refreshed while someone looks at it from their home. Nothing here asks
a model, and the briefing's synthesis never reads the card (``SECTIONS_NOT_SUMMARISED``). The
card is cache-eligible: the cinema's best-rated view is a TMDB read, a slow source the
progressive load never waits for.
"""

from __future__ import annotations

from uuid import UUID
from zoneinfo import ZoneInfo

import structlog

from src.core.i18n import normalize_language
from src.core.time_utils import now_utc
from src.domains.briefing.exceptions import ConnectorNotConfiguredError
from src.domains.briefing.schemas import MediaData, MediaTonightPick
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.media.countries import country
from src.domains.media.preferences import effective_country, load_preferences
from src.domains.media.schemas import GuideState
from src.domains.media.stream_preferences import StreamPreferenceValues
from src.domains.media.tonight import kept_tonight, read_tonight
from src.domains.media.tv_airings import airings_of
from src.domains.media.watchlist import kept_work_refs
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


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
    if not await is_capability_enabled(PlatformCapability.MEDIA):
        raise ConnectorNotConfiguredError("media")
    lang = normalize_language(language)
    async with get_db_context() as db:
        preferences = await load_preferences(db, user_id)
        kept_refs = await kept_work_refs(db, user_id)
    kept = [ref.tmdb_id for ref in kept_refs if ref.kind == "movie"]
    code = effective_country(preferences, lang)
    place = country(code)
    if place is None:
        # Only a country withdrawn from the declared list since it was chosen: no guess.
        logger.info("media_card_country_not_served", user_id=str(user_id))
        raise ConnectorNotConfiguredError("media")
    zone = ZoneInfo(place.zone)
    now = now_utc()
    favorites = list(preferences.favorite_channels) if preferences is not None else []
    picks = await read_tonight(
        code=code,
        zone=zone,
        favorites=favorites,
        language=lang,
        now=now,
        kept_refs=kept_refs,
        stream_preferences=(
            StreamPreferenceValues.model_validate(preferences, from_attributes=True)
            if preferences
            else StreamPreferenceValues()
        ),
    )
    # Asked even when nothing is kept: the door notes the read that keeps the guide refreshed.
    airings = kept_tonight(await airings_of(code, kept), kept=bool(kept), zone=zone, now=now)
    return MediaData(
        country=code,
        zone=zone.key,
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
