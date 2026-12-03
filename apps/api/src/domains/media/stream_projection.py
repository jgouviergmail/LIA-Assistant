"""Bounded movie/series projections; unreadable source pages never mean empty."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.core.constants import MEDIA_TMDB_ID_MAX
from src.core.i18n_types import Language, iso_639_1_code
from src.domains.connectors.clients.tmdb_client import REASON_UNREADABLE, TmdbError
from src.domains.media.cinema import Film
from src.domains.media.cinema_origins import origin_countries_from
from src.domains.media.stream_models import StreamWork
from src.domains.media.tmdb_values import number, whole
from src.domains.media.tmdb_work_values import work_values
from src.domains.media.works import WorkKind, WorkRef


class StreamPageFacts(BaseModel):
    """One provider page; counts describe this reading, never an exhaustive catalogue."""

    model_config = ConfigDict(frozen=True)
    works: tuple[StreamWork, ...] = Field(description="Readable, deduplicated typed works.")
    total: int | None = Field(
        default=None, ge=0, description="Source total only when explicitly supplied."
    )
    rejected: int = Field(
        default=0, ge=0, description="Unreadable entries excluded from this page."
    )


def stream_film(film: Film, *, language: str | None) -> StreamWork:
    """Adapt the existing movie projection while preserving its typed identity."""
    data = film.model_dump(exclude={"tmdb_id"})
    data["genre_ids"] = tuple(i for i in film.genre_ids if 0 < i <= MEDIA_TMDB_ID_MAX)
    # Legacy Cinema used zero for absent facts; an adapter cannot recover that provenance.
    data["vote_count"] = film.vote_count if film.vote_count > 0 else None
    data["popularity"] = film.popularity if film.popularity > 0 else None
    return StreamWork.model_validate(
        {
            **data,
            "ref": WorkRef(kind="movie", tmdb_id=film.tmdb_id),
            "overview_language": language if film.overview else None,
        }
    )


def stream_work_from(
    entry: Mapping[str, object], *, kind: WorkKind, language: Language
) -> StreamWork | None:
    """Read neutral catalogue facts through the parser shared with Cinema."""
    values = work_values(entry, kind=kind)
    if values is None:
        return None
    fields = {key: value for key, value in values.items() if key != "tmdb_id"}
    fields["genre_ids"] = tuple(i for i in values["genre_ids"] if 0 < i <= MEDIA_TMDB_ID_MAX)
    fields["ref"] = WorkRef(kind=kind, tmdb_id=values["tmdb_id"])
    fields["overview_language"] = iso_639_1_code(language) if values["overview"] else None
    votes = whole(entry.get("vote_count"))
    popularity = number(entry.get("popularity"))
    fields["vote_count"] = votes if votes is not None and 0 <= votes <= MEDIA_TMDB_ID_MAX else None
    fields["popularity"] = popularity if popularity is not None and popularity >= 0 else None
    fields["origin_countries"] = (
        origin_countries_from(entry) if kind == "tv" or "origin_country" in entry else None
    )
    try:
        return StreamWork.model_validate(fields)
    except ValidationError:
        return None


def stream_page_from(
    payload: Mapping[str, object], *, kind: WorkKind, language: Language
) -> StreamPageFacts:
    """Read a single page, refusing malformed success and stating every excluded entry.

    Args:
        payload: Provider page, already body-bounded by the client.
        kind: Explicit endpoint namespace.
        language: Requested source language.

    Returns:
        Readable items and exact page rejections; no guessed provider total.

    Raises:
        TmdbError: Missing/wrong results shape, or no readable item in a nonempty page.
    """
    entries = payload.get("results")
    if not isinstance(entries, list):
        raise TmdbError(REASON_UNREADABLE)
    found: dict[WorkRef, StreamWork] = {}
    rejected = 0
    for entry in entries:
        work = (
            stream_work_from(entry, kind=kind, language=language)
            if isinstance(entry, dict)
            else None
        )
        if work is None:
            rejected += 1
        else:
            found.setdefault(work.ref, work)
    if entries and not found:
        raise TmdbError(REASON_UNREADABLE)
    total = whole(payload.get("total_results"))
    return StreamPageFacts(
        works=tuple(found.values()),
        rejected=rejected,
        total=total if total is not None and total >= len(entries) else None,
    )
