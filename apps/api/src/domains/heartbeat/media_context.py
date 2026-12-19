"""Tonight on the person's screens, as the heartbeat reads it.

The Media section's own picks for the evening — TV, the cinema, the Stream selection —
read through the section's door for ONE person (``media/person_tonight``), the one the home
card reads. Titles only: never a synopsis, a third party's long text.

What this reader deliberately does not tell: that a film the person keeps airs tonight.
That fact is the airing alert's (ADR-401) — switched on, the alert says it; switched off,
the person asked not to hear it. So the airings door is never asked, which is also why this
read notes nothing on the guide: a tick nobody looks through keeps no guide refreshed.

Provider calls (ADR-414): none of its own. The guide and the Stream picks are local reads;
the cinema's best-rated list is the instance's cache, asked of TMDB only when that shared
cache has expired, whoever reads.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from src.domains.heartbeat.context_sources import format_utc_datetime, resolve_user_tz
from src.domains.media.person_tonight import NotServed, read_person_tonight
from src.domains.media.schemas import GuideState
from src.domains.media.tonight import TonightPicks
from src.domains.shared.consultation_surfaces import SourceNotOpened

#: What a source answers when it looked: it found something, or it found nothing.
_ANSWERED: frozenset[str] = frozenset({"used", "empty"})
#: What a source answers when it could not look.
_BLIND: str = "unavailable"


def _could_look_at_nothing(picks: TonightPicks) -> bool:
    """Whether no screen answered while at least one could not be read (ADR-292).

    A guide still preparing, a cinema the instance does not serve and a Stream selection
    nobody prepared are not failures: there was nothing to read yet. Only « could not look »
    with no answer beside it makes the evening unreadable.
    """
    answered = (
        picks.guide_state is GuideState.READY
        or picks.cinema_state in _ANSWERED
        or picks.stream.state in _ANSWERED
    )
    blind = (
        picks.guide_state is GuideState.UNAVAILABLE
        or picks.cinema_state == _BLIND
        or picks.stream.state == _BLIND
    )
    return blind and not answered


async def fetch_media_context(
    user_id: UUID, user: Any, settings: Any
) -> list[dict[str, Any]] | None:
    """Tonight's picks for the person: what is on TV, at the cinema and in the Stream selection.

    Args:
        user_id: Whose evening.
        user: User model: their language (the titles' words) and the clock hours are told on.
        settings: Application settings (unused: the section's door asks the switch).

    Returns:
        One entry per pick — ``screen`` (``tv``, ``cinema`` or ``stream``) and ``title``,
        plus the channel and the start on the person's clock for a broadcast, and what a
        Stream pick is and whether the person keeps it — or None with nothing to tell.

    Raises:
        SourceNotOpened: The instance does not serve the section to this person (switched
            off, or their country withdrawn): nothing was read, no consultation is filed.
        RuntimeError: No screen could be read — a blind source is a failed one, never an
            evening with nothing on.
    """
    evening = await read_person_tonight(user_id, getattr(user, "language", None))
    if isinstance(evening, NotServed):
        raise SourceNotOpened(evening.value)
    picks = evening.picks
    if _could_look_at_nothing(picks):
        raise RuntimeError("media_tonight_unavailable")

    zone = resolve_user_tz(user)
    told: list[dict[str, Any]] = [
        {
            "screen": "tv",
            "title": pick.broadcast.title,
            "channel": pick.channel.name,
            "start": format_utc_datetime(pick.broadcast.start_at, zone),
        }
        for pick in picks.broadcasts
    ]
    if picks.film is not None:
        told.append({"screen": "cinema", "title": picks.film.title})
    told.extend(
        {
            "screen": "stream",
            "title": pick.work.title,
            "what": "series" if pick.work.ref.kind == "tv" else "film",
            "kept": pick.source == "kept",
        }
        for pick in picks.stream.picks
    )
    return told or None


__all__ = ["fetch_media_context"]
