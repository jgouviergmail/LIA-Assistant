"""Where one person's Media is read: their choices, their country, its zone.

The section's own resolution — the country the person chose, else their language's, and the
declared country's zone (its guide's evenings, its cinema's weeks) — in ONE place: the home
card, the feed and the heartbeat each wrote or would have written it again.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID
from zoneinfo import ZoneInfo

from src.domains.media.countries import country
from src.domains.media.models import MediaPreferences
from src.domains.media.preferences import effective_country, load_preferences
from src.infrastructure.database.session import get_db_context


@dataclass(frozen=True, slots=True)
class MediaPlace:
    """The person's Media country and choices.

    Attributes:
        code: The served country's code.
        zone: Its zone (its guide's evenings, its cinema's weeks).
        preferences: The stored choices; None when never chosen.
    """

    code: str
    zone: ZoneInfo
    preferences: MediaPreferences | None


def place_of(preferences: MediaPreferences | None, language: str | None) -> MediaPlace | None:
    """The place a person's choices name; None when their country is no longer served.

    Args:
        preferences: The stored choices, already read; None when never chosen.
        language: The person's language: its country when they chose none.

    Returns:
        The place, or None for a country withdrawn from the declared list since it was
        chosen — never a guess at another one.
    """
    code = effective_country(preferences, language)
    place = country(code)
    if place is None:
        return None
    return MediaPlace(code=code, zone=ZoneInfo(place.zone), preferences=preferences)


async def read_person_place(user_id: UUID, language: str | None) -> MediaPlace | None:
    """A person's Media place, their choices read on a short session of its own.

    Args:
        user_id: Whose Media.
        language: Their language.

    Returns:
        The place, the choices detached from the session; None when the country is no
        longer served.
    """
    async with get_db_context() as db:
        preferences = await load_preferences(db, user_id)
    return place_of(preferences, language)


__all__ = ["MediaPlace", "place_of", "read_person_place"]
