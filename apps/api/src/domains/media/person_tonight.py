"""Tonight for ONE person: their place, their kept titles, the section's picks.

``tonight.read_tonight`` picks for a country; this door asks it for a PERSON — their
country, their favourite channels, their Stream choices, the titles they keep — and is the
one both the home card (``briefing/media_card.py``) and the heartbeat read.

Three things hold here so that no reader has to remember them:

- the operator's switch is read AT CALL TIME (ADR-280): off, nothing is read;
- the person's choices and kept titles are read on a session of its own, closed before the
  guide, TMDB or the catalogue are asked — a pooled connection is never held across a wait
  (ADR-304);
- no read of the guide is NOTED. Noting one is what keeps a guide refreshed while someone
  looks at it (``tv_airings.airings_of``): that is the home card's to ask, with the kept
  titles this door hands it. A reader nobody is looking through reads what the instance
  already holds.

Provider calls (ADR-414): the guide and the Stream picks are local reads; the cinema's
best-rated view is TMDB's regional list, cached per country and language for the whole
instance — a read here asks TMDB only when that shared cache has expired, whoever asks.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

import structlog

from src.core.i18n import normalize_language
from src.core.time_utils import now_utc
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.media.person_place import MediaPlace, place_of
from src.domains.media.preferences import load_preferences
from src.domains.media.stream_preferences import StreamPreferenceValues
from src.domains.media.tonight import TonightPicks, read_tonight
from src.domains.media.watchlist import kept_work_refs
from src.domains.media.works import WorkRef
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


class NotServed(StrEnum):
    """Why the door has no evening to give (said, never guessed — ADR-292)."""

    #: The instance switched the Media section off.
    SWITCHED_OFF = "switched_off"
    #: The person's country was withdrawn from the declared list since they chose it.
    COUNTRY = "country_not_served"


@dataclass(frozen=True, slots=True)
class PersonTonight:
    """Tonight's picks for one person.

    Attributes:
        place: Their Media country, its zone, their choices.
        now: The instant the evening was read at.
        kept_refs: The titles they keep, typed (a series is never taken for a film).
        picks: The section's picks, and what each of its sources said.
    """

    place: MediaPlace
    now: datetime
    kept_refs: tuple[WorkRef, ...]
    picks: TonightPicks


async def read_person_tonight(user_id: UUID, language: str | None) -> PersonTonight | NotServed:
    """Tonight's TV, cinema and Stream picks for one person.

    Args:
        user_id: Whose evening.
        language: Their language (the films' words, and the country when they chose none).

    Returns:
        The evening, or why there is none to give.
    """
    if not await is_capability_enabled(PlatformCapability.MEDIA):
        return NotServed.SWITCHED_OFF
    lang = normalize_language(language)
    async with get_db_context() as db:
        preferences = await load_preferences(db, user_id)
        kept_refs = tuple(await kept_work_refs(db, user_id))
    place = place_of(preferences, lang)
    if place is None:
        logger.info("media_person_country_not_served", user_id=str(user_id))
        return NotServed.COUNTRY
    now = now_utc()
    picks = await read_tonight(
        code=place.code,
        zone=place.zone,
        favorites=list(preferences.favorite_channels) if preferences is not None else [],
        language=lang,
        now=now,
        kept_refs=kept_refs,
        stream_preferences=(
            StreamPreferenceValues.model_validate(preferences, from_attributes=True)
            if preferences
            else StreamPreferenceValues()
        ),
    )
    return PersonTonight(place=place, now=now, kept_refs=kept_refs, picks=picks)


__all__ = ["NotServed", "PersonTonight", "read_person_tonight"]
