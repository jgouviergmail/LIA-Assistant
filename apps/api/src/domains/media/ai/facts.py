"""What the Media section's AI hands a model about a programme or a film (lot H).

Facts only, as the page shows them, labelled in technical English for the model (what only
the model reads is never a translation, ADR-323): a title, a channel and its hour in the
guide's own zone, a genre, a synopsis cut on a word, a rating with how many people rated it.
Nothing about the person ever enters a fact block, so an answer written from one may be
shared by everyone who asks about the same work (``digest`` keys it).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from typing import Final
from zoneinfo import ZoneInfo

from src.core.constants import (
    MEDIA_AI_FACTS_CAST_MAX,
    MEDIA_AI_FACTS_SYNOPSIS_CHARS,
    MEDIA_CINEMA_BEST_RATED_MIN_VOTES,
)
from src.core.text_clip import clip_on_word
from src.domains.media.cinema import FilmDetail
from src.domains.media.schemas import CinemaFilmResponse, TvBroadcastResponse, TvFilmMatchResponse
from src.domains.media.stream_detail_models import WorkDetail

#: The credit roles a brief may name, in the order they are told.
_CREDIT_ROLES: Final = ("director", "actor", "presenter")
#: How long a digest a key carries: wide enough that two works never share one.
_DIGEST_CHARS: Final = 32
#: ``date.weekday()`` named for the model, whatever the process locale.
_WEEKDAYS: Final = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def digest(*blocks: str) -> str:
    """A stable, short name for what a model was handed (the key of a kept answer)."""
    return hashlib.sha256("\n\x1f\n".join(blocks).encode("utf-8")).hexdigest()[:_DIGEST_CHARS]


def stream_lines(detail: WorkDetail) -> list[str]:
    """Project bounded source facts; series episode length is never a whole-work duration."""
    work = detail.work
    lines = _present(
        [
            f"Work: {work.ref.key}",
            f"Title: {work.title}",
            _original(work.title, work.original_title),
            _line("First release", work.release_date),
            _line("Genres", ", ".join(detail.genres)),
            _line("Origins", ", ".join(work.origin_countries or ())),
            _synopsis(work.overview),
            (
                rating_line(work.vote_average, work.vote_count)
                if work.vote_count is not None
                else None
            ),
            _line("Movie minutes", detail.runtime_minutes),
            _line("Typical episode minutes", detail.episode_runtime_minutes),
            _line("Last episode minutes", detail.last_episode_runtime_minutes),
            _line("Seasons", detail.seasons),
            _line("Episodes", detail.episodes),
            _line("Regional certification", detail.certification),
            _line("Creators", ", ".join(p.name for p in detail.creators[:MEDIA_AI_FACTS_CAST_MAX])),
            _line(
                "Directors", ", ".join(p.name for p in detail.directors[:MEDIA_AI_FACTS_CAST_MAX])
            ),
            _line("Cast", ", ".join(p.name for p in detail.cast[:MEDIA_AI_FACTS_CAST_MAX])),
        ]
    )
    offers = work.availability
    if offers is not None:
        lines.append(
            f"Offers observed in {offers.country} at {offers.observed_at.isoformat()}; valid until {offers.expires_at.isoformat()}"
        )
        lines.extend(
            f"Offer: {offer.provider_name or offer.provider_id}, {offer.monetization}"
            for offer in offers.offers
        )
    else:
        lines.append("Regional offers unknown")
    return lines


def weekday_name(day: date) -> str:
    """A day's weekday, named for the model whatever the process locale."""
    return _WEEKDAYS[day.weekday()]


def wall_time(instant: datetime, zone: ZoneInfo) -> str:
    """An instant as the guide's country reads it (``Saturday 21:10``)."""
    local = instant.astimezone(zone)
    return f"{weekday_name(local.date())} {local:%H:%M}"


def _line(label: str, value: object) -> str | None:
    """``Label: value``, or nothing when there is no value."""
    return None if value is None or value == "" else f"{label}: {value}"


def _present(lines: Iterable[str | None]) -> list[str]:
    return [line for line in lines if line]


def rating_line(vote_average: float | None, vote_count: int) -> str | None:
    """A TMDB rating with how many people gave it; none when too few did to say anything."""
    if vote_average is None or vote_count < MEDIA_CINEMA_BEST_RATED_MIN_VOTES:
        return None
    return f"Rating: {vote_average:.1f}/10 by {vote_count} TMDB users"


def _synopsis(text: str | None) -> str | None:
    cleaned = " ".join((text or "").split())
    return _line(
        "Synopsis", clip_on_word(cleaned, MEDIA_AI_FACTS_SYNOPSIS_CHARS) if cleaned else None
    )


def _credits(credits: Mapping[str, Sequence[str]]) -> list[str | None]:
    return [
        _line(
            role.capitalize(),
            ", ".join([n for n in credits.get(role, ()) if n][:MEDIA_AI_FACTS_CAST_MAX]),
        )
        for role in _CREDIT_ROLES
    ]


def _episode(broadcast: TvBroadcastResponse) -> str | None:
    parts = [
        None if broadcast.season is None else f"season {broadcast.season}",
        None if broadcast.episode is None else f"episode {broadcast.episode}",
    ]
    return _line("Episode", ", ".join(part for part in parts if part))


def _matched(film: TvFilmMatchResponse | None) -> list[str | None]:
    """The TMDB film a broadcast is, where the matching found one."""
    if film is None:
        return []
    year = f" ({film.year})" if film.year else ""
    return [
        _line("The film it is", f"{film.title}{year}" if film.title else None),
        rating_line(film.vote_average, film.vote_count),
    ]


def _broadcast_extras(broadcast: TvBroadcastResponse) -> list[str | None]:
    return [
        _line("Episode title", broadcast.subtitle),
        _episode(broadcast),
        _line("Year", broadcast.year),
        _line("Countries", ", ".join(broadcast.countries)),
        _line("Minimum age", broadcast.age_rating or None),
        "First broadcast" if broadcast.is_new else None,
    ]


def broadcast_lines(
    broadcast: TvBroadcastResponse,
    *,
    channel: str,
    zone: ZoneInfo,
    description: str | None = None,
    credits: Mapping[str, Sequence[str]] | None = None,
) -> list[str]:
    """What a model is told about one broadcast.

    Args:
        broadcast: The broadcast as a list shows it.
        channel: Its channel's name.
        zone: The guide's country zone (its hours are read there).
        description: Its whole description, where the read has it (else the list's synopsis).
        credits: Its credits by role, where the read has them.

    Returns:
        The fact lines, in a fixed order.
    """
    ends = f"{broadcast.stop_at.astimezone(zone):%H:%M}"
    return _present(
        [
            f"Title: {broadcast.title}",
            f"Channel: {channel}",
            f"Airs: {wall_time(broadcast.start_at, zone)} to {ends}",
            f"Genre: {broadcast.genre.value}",
            *_broadcast_extras(broadcast),
            _synopsis(description or broadcast.synopsis),
            *_credits(credits or {}),
            *_matched(broadcast.film),
        ]
    )


def _original(title: str, original: str | None) -> str | None:
    return _line("Original title", original if original and original != title else None)


def film_lines(film: CinemaFilmResponse, *, genres: Sequence[str] = ()) -> list[str]:
    """What a model is told about a film as a list shows it.

    Args:
        film: The film.
        genres: Its genres' names, where the read has them.

    Returns:
        The fact lines, in a fixed order.
    """
    return _present(
        [
            f"Title: {film.title}",
            _original(film.title, film.original_title),
            _line("Released", film.release_date.isoformat() if film.release_date else None),
            _line("Genres", ", ".join(genres)),
            rating_line(film.vote_average, film.vote_count),
            _synopsis(film.overview),
        ]
    )


def detail_lines(detail: FilmDetail) -> list[str]:
    """What a model is told about one film, whole.

    Args:
        detail: The film's page as TMDB gives it.

    Returns:
        The fact lines, in a fixed order.
    """
    film = detail.film
    people = {
        "director": [person.name for person in detail.directors],
        "actor": [person.name for person in detail.cast],
    }
    return _present(
        [
            f"Title: {film.title}",
            _original(film.title, film.original_title),
            _line("Year", film.release_date.year if film.release_date else None),
            _line("Genres", ", ".join(detail.genres)),
            _line(
                "Runtime", f"{detail.runtime_minutes} minutes" if detail.runtime_minutes else None
            ),
            _line("Age certification", detail.certification),
            _line("Tagline", detail.tagline),
            *_credits(people),
            rating_line(film.vote_average, film.vote_count),
            _synopsis(film.overview),
        ]
    )


__all__ = [
    "broadcast_lines",
    "detail_lines",
    "digest",
    "film_lines",
    "rating_line",
    "wall_time",
    "weekday_name",
]
