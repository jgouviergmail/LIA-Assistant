"""Shared catalogue fact parser; a series never passes through a movie model."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import TypedDict

from src.core.constants import (
    MEDIA_CINEMA_OVERVIEW_MAX_CHARS,
    MEDIA_CINEMA_TEXT_MAX_CHARS,
    MEDIA_TMDB_ID_MAX,
)
from src.domains.media.tmdb_values import day, image_path, items, language, number, text, whole
from src.domains.media.works import WorkKind


class WorkValues(TypedDict):
    """Precisely typed common facts before a surface adds its identity contract."""

    tmdb_id: int
    title: str
    original_title: str | None
    original_language: str | None
    release_date: date | None
    overview: str | None
    poster_path: str | None
    backdrop_path: str | None
    genre_ids: tuple[int, ...]
    vote_average: float | None
    vote_count: int
    popularity: float


def work_values(entry: Mapping[str, object], *, kind: WorkKind) -> WorkValues | None:
    """Read movie or TV fields into neutral facts, retaining Cinema's parser policy."""
    title_key, original_key, date_key = (
        ("name", "original_name", "first_air_date")
        if kind == "tv"
        else ("title", "original_title", "release_date")
    )
    identifier = whole(entry.get("id"))
    title = text(entry.get(title_key), MEDIA_CINEMA_TEXT_MAX_CHARS)
    if identifier is None or not 0 < identifier <= MEDIA_TMDB_ID_MAX or title is None:
        return None
    votes = min(max(whole(entry.get("vote_count")) or 0, 0), MEDIA_TMDB_ID_MAX)
    return WorkValues(
        tmdb_id=identifier,
        title=title,
        original_title=text(entry.get(original_key), MEDIA_CINEMA_TEXT_MAX_CHARS),
        original_language=language(entry.get("original_language")),
        release_date=day(entry.get(date_key)),
        overview=text(entry.get("overview"), MEDIA_CINEMA_OVERVIEW_MAX_CHARS),
        poster_path=image_path(entry.get("poster_path")),
        backdrop_path=image_path(entry.get("backdrop_path")),
        genre_ids=tuple(
            value for raw in items(entry.get("genre_ids")) if (value := whole(raw)) is not None
        ),
        vote_average=number(entry.get("vote_average")) if votes else None,
        vote_count=votes,
        popularity=number(entry.get("popularity")) or 0.0,
    )
