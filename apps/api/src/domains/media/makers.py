"""« Films of the director »: the works of the people who made a work (ADR-401 amendment 2026-12-17).

Owner request 2026-12-17: beside « Why watch it », the filmography of a film's director — a
series' creator —, the latest first: each work's poster opening its own sheet, its title, its
year and its genres. Read on TMDB with no model, every part through Media's own doors:

- who made the work, by the rule « Why watch it » reads (`people.film_makers`, `work_makers`);
- each maker's works, from their page in the section's cache (`people.read_person_page`), read
  side by side;
- the genres named in the reader's language by Cinema's cached references, a series' and a
  film's apart (`cinema_service.read_genre_names`), asked only for the kinds listed.

A maker TMDB could not read is said (`unavailable`), never « no work », and the others are
listed; genres TMDB could not name leave the works listed without them. One answer carries at
most `limit` works per maker, the latest, their exact total beside (a cut said, ADR-185); every
ordering ends on the work's identity. Nothing is recorded: the person reads their own page
(TMDB is the instance's keyless, free connector: no consultation, no spend).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Literal

import structlog
from pydantic import BaseModel, ConfigDict, Field

from src.core.i18n_types import Language
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.cinema_service import (
    CinemaUnavailable,
    read_film_detail,
    read_genre_names,
    tmdb_locale,
)
from src.domains.media.people import (
    CareerPerson,
    MakerRole,
    PersonPage,
    PersonWork,
    film_makers,
    read_person_page,
    work_makers,
)
from src.domains.media.stream_details import read_work_detail
from src.domains.media.works import WorkKind, WorkRef

logger = structlog.get_logger(__name__)

#: What a maker's reading came to: works listed, none to list, or a page TMDB could not read.
type MakerStatus = Literal["used", "empty", "unavailable"]


class MakerWork(BaseModel):
    """One work of a maker, as the list shows it."""

    model_config = ConfigDict(frozen=True)

    kind: WorkKind = Field(description="A film or a series.")
    tmdb_id: int = Field(description="TMDB's id of the work.")
    title: str = Field(description="Its title, in the reader's language when TMDB holds one.")
    release: date | None = Field(description="Its release (a series: its first airing).")
    poster_path: str | None = Field(description="TMDB image path of its poster.")
    genres: tuple[str, ...] = Field(description="Its genres, named in the reader's language.")
    role: MakerRole = Field(description="What the maker was to it.")
    current: bool = Field(description="Whether it is the work whose makers were asked for.")


class Maker(BaseModel):
    """One maker of the work, and the works they made."""

    model_config = ConfigDict(frozen=True)

    tmdb_id: int = Field(description="TMDB's id of the person.")
    name: str = Field(description="Their name.")
    role: MakerRole = Field(description="What they were to the work.")
    profile_path: str | None = Field(description="TMDB image path of their portrait.")
    status: MakerStatus = Field(description="What their reading came to.")
    works: tuple[MakerWork, ...] = Field(description="Their works, the latest first.")
    total: int | None = Field(description="Every work they made; None when unread.")
    truncated: bool = Field(description="Whether the list was cut before the total.")


class WorkMakers(BaseModel):
    """The makers of a work, in its credits' order."""

    model_config = ConfigDict(frozen=True)

    makers: tuple[Maker, ...] = Field(description="Its makers TMDB names by id.")


def release_order(release: date | None, kind: WorkKind, tmdb_id: int) -> tuple[bool, int, str, int]:
    """The order of a maker's works, one rule for every reader (the page's list, the tools').

    Args:
        release: The work's release (a series: its first airing), or None.
        kind: A film or a series.
        tmdb_id: TMDB's id of the work within its kind.

    Returns:
        A sort key: the latest release first, a work with none last, the work's identity last
        of all (equal releases never swap between two readings).
    """
    released = -release.toordinal() if release else 0
    return (release is None, released, kind, tmdb_id)


def _latest_first(work: PersonWork) -> tuple[bool, int, str, int]:
    return release_order(work.release, work.kind, work.tmdb_id)


async def _makers_of(
    ref: WorkRef, country: str, language: Language
) -> tuple[CareerPerson, ...] | None:
    """The work's makers through its own door, or None when TMDB knows no such work."""
    if ref.kind == "movie":
        film = await read_film_detail(ref.tmdb_id, country_code=country, language=language)
        return film_makers(film) if film is not None else None
    series = await read_work_detail(ref, country=country, language=language)
    return work_makers(series) if series is not None else None


async def _page(person: CareerPerson, locale: str) -> PersonPage | None:
    """A maker's page, or None when TMDB could not read it (said by the maker's status)."""
    try:
        return await read_person_page(person.tmdb_id, locale)
    except TmdbError as error:
        # The type and TMDB's reason, never its words.
        logger.info("media_maker_unread", reason=error.reason)
        return None


async def _genre_names(
    kinds: set[WorkKind], language: Language
) -> Mapping[WorkKind, Mapping[int, str]]:
    """Each listed kind's genre names; a reference TMDB could not give names nothing."""
    names: dict[WorkKind, Mapping[int, str]] = {}
    for kind in sorted(kinds):
        try:
            names[kind] = await read_genre_names(kind, language)
        except (TmdbError, CinemaUnavailable) as error:
            logger.info("media_maker_genres_unread", kind=kind, error_type=type(error).__name__)
            names[kind] = {}
    return names


def _unread(person: CareerPerson) -> Maker:
    """A maker TMDB could not read: said, with no work and no total."""
    return Maker(
        tmdb_id=person.tmdb_id,
        name=person.name,
        role=person.role,
        profile_path=None,
        status="unavailable",
        works=(),
        total=None,
        truncated=False,
    )


def _maker(
    person: CareerPerson,
    page: PersonPage,
    shown: Sequence[PersonWork],
    *,
    ref: WorkRef,
    genres: Mapping[WorkKind, Mapping[int, str]],
) -> Maker:
    """A maker read, the works shown named in the reader's language."""
    return Maker(
        tmdb_id=person.tmdb_id,
        name=page.name or person.name,
        role=person.role,
        profile_path=page.profile_path,
        status="used" if page.works else "empty",
        works=tuple(
            MakerWork(
                kind=work.kind,
                tmdb_id=work.tmdb_id,
                title=work.title,
                release=work.release,
                poster_path=work.poster_path,
                genres=tuple(
                    name
                    for genre in work.genre_ids
                    if (name := genres.get(work.kind, {}).get(genre)) is not None
                ),
                role=work.role,
                current=(work.kind, work.tmdb_id) == (ref.kind, ref.tmdb_id),
            )
            for work in shown
        ),
        total=len(page.works),
        truncated=len(page.works) > len(shown),
    )


async def read_work_makers(
    ref: WorkRef, *, country: str, language: Language, limit: int
) -> WorkMakers | None:
    """Who made a work, and every work each of them made, the latest first.

    Args:
        ref: The work: a film or a series on TMDB.
        country: The served country its sheet is read for.
        language: The reader's language: titles and genres are named in it.
        limit: How many of each maker's works the answer carries.

    Returns:
        Its makers and their works, or None when TMDB knows no such work.

    Raises:
        CinemaUnavailable: The instance's TMDB connector does not serve.
        TmdbError: TMDB could not read the work itself (never read as « no maker »).
    """
    people = await _makers_of(ref, country, language)
    if people is None:
        return None
    locale = tmdb_locale(language)
    pages: Sequence[PersonPage | None] = await asyncio.gather(
        *(_page(person, locale) for person in people)
    )
    # The latest works of each, the ones shown: their kinds alone are named.
    shown = [sorted(page.works, key=_latest_first)[:limit] if page else [] for page in pages]
    kinds = {work.kind for works in shown for work in works}
    genres = await _genre_names(kinds, language) if kinds else {}
    return WorkMakers(
        makers=tuple(
            _maker(person, page, works, ref=ref, genres=genres) if page else _unread(person)
            for person, page, works in zip(people, pages, shown, strict=True)
        )
    )


__all__ = [
    "Maker",
    "MakerStatus",
    "MakerWork",
    "WorkMakers",
    "read_work_makers",
    "release_order",
]
