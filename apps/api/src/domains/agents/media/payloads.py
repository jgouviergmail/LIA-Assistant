"""What the assistant's Media tools hand the model and the cards: pure projections.

A broadcast is told on its GUIDE's clock (``start_local``), never the server's or
the person's: a French evening read from Montréal still starts at 21:10. A channel
or a genre the person names is recognized by its folded name (``fold_name``, the one
folding of the codebase), spaces and dashes aside (« France2 » is « France 2 »,
« science fiction » is « Science-Fiction »); a name that matches none is said, never
guessed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from src.domains.agents.constants import CONTEXT_DOMAIN_BROADCASTS, CONTEXT_DOMAIN_FILMS
from src.domains.agents.data_registry.models import (
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
)
from src.domains.media.schemas import (
    CinemaFilmDetailResponse,
    CinemaFilmResponse,
    SourceAttribution,
    TvAiringResponse,
    TvBroadcastBriefResponse,
    TvBroadcastResponse,
    TvChannelResponse,
    WatchlistItemResponse,
)
from src.domains.media.tv_airings import GuideAirings
from src.domains.shared.text_normalization import fold_name

#: The source a Media registry item names (the guide's feeds, TMDB).
BROADCAST_SOURCE = "media_guide"
FILM_SOURCE = "tmdb"
_TMDB_FILM_PAGE = "https://www.themoviedb.org/movie/"
#: What a name is compared without: its spaces, its hyphens and its typographic dashes.
_NAME_GLUE = re.compile(r"[\s\-‐-―]+")


def name_key(name: str) -> str:
    """What a channel's or a genre's name is compared by: folded, spaces and dashes out."""
    return _NAME_GLUE.sub("", fold_name(name))


def resolve_channels(
    asked: Iterable[str], channels: Sequence[TvChannelResponse]
) -> tuple[list[str], list[str]]:
    """The source ids of the channels a person named, and the names that match none.

    Args:
        asked: The names, as said.
        channels: The guide's channels.

    Returns:
        ``(source_ids, unknown)``: the ids in the order asked (once each), the
        names no channel carries.
    """
    by_key: dict[str, str] = {}
    for channel in channels:
        by_key.setdefault(name_key(channel.name), channel.source_id)
    found: list[str] = []
    unknown: list[str] = []
    for name in asked:
        source_id = by_key.get(name_key(name))
        if source_id is None:
            unknown.append(name)
        elif source_id not in found:
            found.append(source_id)
    return found, unknown


def _clock(instant: datetime, zone: ZoneInfo | None) -> str:
    return (instant.astimezone(zone) if zone else instant).strftime("%H:%M")


def broadcast_payload(
    broadcast: TvBroadcastResponse,
    *,
    channel: str,
    zone: ZoneInfo | None,
    now: datetime,
    source: SourceAttribution | None = None,
    country: str | None = None,
) -> dict[str, Any]:
    """One broadcast, as the model reads it and its card draws it.

    ``source`` is who publishes the guide: their terms ask to be named beside their
    data, so each card carries the name (and the site) it was read from. ``country``
    and the guide's ``zone`` travel with it: the broadcast is found again in ITS guide
    (``get_tv_broadcast_tool``), and its hours are drawn on that guide's clock.
    """
    film = broadcast.film
    minutes = round((broadcast.stop_at - broadcast.start_at).total_seconds() / 60)
    return {
        "id": f"broadcast_{broadcast.channel_id}_{broadcast.start_at.isoformat()}",
        "channel": channel,
        "channel_id": broadcast.channel_id,
        "title": broadcast.title,
        "subtitle": broadcast.subtitle,
        "start_at": broadcast.start_at.isoformat(),
        "stop_at": broadcast.stop_at.isoformat(),
        "start_local": _clock(broadcast.start_at, zone),
        "stop_local": _clock(broadcast.stop_at, zone),
        "day_local": (broadcast.start_at.astimezone(zone) if zone else broadcast.start_at)
        .date()
        .isoformat(),
        "duration_minutes": max(minutes, 0),
        "genre": broadcast.genre.value,
        "synopsis": broadcast.synopsis,
        "season": broadcast.season,
        "episode": broadcast.episode,
        "year": broadcast.year,
        "is_new": broadcast.is_new,
        "is_rerun": broadcast.is_rerun,
        "has_subtitles": broadcast.has_subtitles,
        "audio_described": broadcast.audio_described,
        "age_rating": broadcast.age_rating,
        "on_air": broadcast.start_at <= now < broadcast.stop_at,
        "image_url": broadcast.image_url,
        "country": country,
        "zone": zone.key if zone else None,
        "source_name": source.name if source else None,
        "source_url": source.url if source else None,
        "film": (
            {
                "tmdb_id": film.tmdb_id,
                "title": film.title,
                "year": film.year,
                "vote_average": film.vote_average,
                "vote_count": film.vote_count,
                "poster_url": film.poster_url,
            }
            if film
            else None
        ),
    }


def following_payload(brief: TvBroadcastBriefResponse, zone: ZoneInfo | None) -> dict[str, Any]:
    """What airs next on a channel (the live view), on the guide's clock."""
    return {
        "title": brief.title,
        "start_at": brief.start_at.isoformat(),
        "start_local": _clock(brief.start_at, zone),
        "genre": brief.genre.value,
    }


def film_payload(film: CinemaFilmResponse) -> dict[str, Any]:
    """A film of a list or a search, as the model reads it and its card draws it."""
    return {
        "id": f"film_{film.tmdb_id}",
        "tmdb_id": film.tmdb_id,
        "title": film.title,
        "original_title": film.original_title,
        "year": int(film.release_date.year) if film.release_date else None,
        "release_date": film.release_date.isoformat() if film.release_date else None,
        "overview": film.overview,
        "vote_average": film.vote_average,
        "vote_count": film.vote_count,
        "poster_url": film.poster_url,
        "backdrop_url": film.backdrop_url,
        "tmdb_url": f"{_TMDB_FILM_PAGE}{film.tmdb_id}",
    }


def film_detail_payload(detail: CinemaFilmDetailResponse) -> dict[str, Any]:
    """One film whole: the list's fields, with what only the detail knows."""
    return {
        **film_payload(detail.film),
        "overview_language": detail.overview_language,
        "runtime_minutes": detail.runtime_minutes,
        "genres": list(detail.genres),
        "tagline": detail.tagline,
        "regional_release": (
            detail.regional_release.isoformat() if detail.regional_release else None
        ),
        "regional_release_kind": detail.regional_release_kind,
        "certification": detail.certification,
        "directors": [person.name for person in detail.directors],
        "producers": [person.name for person in detail.producers],
        "origin_countries": list(detail.origin_countries),
        "cast": [{"name": person.name, "role": person.role} for person in detail.cast],
        "trailer_url": detail.trailer.url if detail.trailer else None,
        "trailer_kind": detail.trailer.kind if detail.trailer else None,
    }


def broadcast_item(payload: dict[str, Any], tool_name: str) -> RegistryItem:
    """The registry item a broadcast's card is drawn from."""
    return RegistryItem(
        id=str(payload["id"]),
        type=RegistryItemType.BROADCAST,
        payload=payload,
        meta=RegistryItemMeta(
            source=BROADCAST_SOURCE, domain=CONTEXT_DOMAIN_BROADCASTS, tool_name=tool_name
        ),
    )


def film_item(payload: dict[str, Any], tool_name: str) -> RegistryItem:
    """The registry item a film's card is drawn from."""
    return RegistryItem(
        id=str(payload["id"]),
        type=RegistryItemType.FILM,
        payload=payload,
        meta=RegistryItemMeta(source=FILM_SOURCE, domain=CONTEXT_DOMAIN_FILMS, tool_name=tool_name),
    )


def airing_payload(
    airing: TvAiringResponse, *, zone: ZoneInfo | None, country: str | None
) -> dict[str, Any]:
    """One upcoming broadcast of a film: its channel and when, on its guide's clock."""
    broadcast = airing.broadcast
    return {
        "channel": airing.channel.name,
        "channel_id": broadcast.channel_id,
        "title": broadcast.title,
        "start_at": broadcast.start_at.isoformat(),
        "stop_at": broadcast.stop_at.isoformat(),
        "start_local": _clock(broadcast.start_at, zone),
        "day_local": (broadcast.start_at.astimezone(zone) if zone else broadcast.start_at)
        .date()
        .isoformat(),
        "country": country,
        "zone": zone.key if zone else None,
    }


def guide_until(read: GuideAirings | None, zone: ZoneInfo | None) -> str | None:
    """Where the guide's days end, on its clock; ``None`` when it was not read."""
    if read is None:
        return None
    return (read.covered_until.astimezone(zone) if zone else read.covered_until).isoformat()


def airings_note(total: object, film: dict[str, Any]) -> str:
    """What a film's TV count means, for the model: « not known » is never « nowhere »."""
    if total is not None:
        return ""
    if film.get("airings"):
        return " The guide is still identifying some films: other broadcasts may follow."
    return " Where it airs on TV is not known (the guide could not be read, or is identifying it)."


def watchlist_film_payload(
    item: WatchlistItemResponse, *, zone: ZoneInfo | None = None, country: str | None = None
) -> dict[str, Any]:
    """A film the person keeps, as the model reads it and its card draws it.

    ``airings_total`` is ``None`` when the guide was not read: « not known », never 0.
    """
    return {
        "id": f"film_{item.tmdb_id}",
        "tmdb_id": item.tmdb_id,
        "title": item.title,
        "original_title": item.original_title,
        "year": int(item.release_date.year) if item.release_date else None,
        "release_date": item.release_date.isoformat() if item.release_date else None,
        "poster_url": item.poster_url,
        "tmdb_url": f"{_TMDB_FILM_PAGE}{item.tmdb_id}",
        "kept": True,
        "added_at": item.added_at.isoformat(),
        "next_airing": (
            airing_payload(item.next_airing, zone=zone, country=country)
            if item.next_airing
            else None
        ),
        "airings_total": item.airings_total,
    }
