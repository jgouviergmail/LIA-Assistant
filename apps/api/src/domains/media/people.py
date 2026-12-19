"""Who made a work, and what else they made, read on TMDB (Media).

ONE door for « who made this work » — a film's directors, a series' creators — and for a
person's TMDB page: their name, biography and portrait, and every work they directed or
created. « Why watch it » tells their careers (ADR-401 amendment 2026-12-05 (b)); « Films of
the director » lists their works (owner request 2026-12-17, ADR-401 amendment 2026-12-17).

A person's page is read once per language through the section's cached door (family
``media:tmdb``, shared by every account): its works keep what a list shows — the title in the
reader's language, the release, the poster and the genres — never an adult work (the section's
rule, as its searches ask TMDB). An entry kept in an older shape is a miss: the door reads it
again (`tmdb_cache.read_cached`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import (
    MEDIA_TMDB_CACHE_PREFIX,
    MEDIA_TMDB_DETAIL_TTL_SECONDS,
    MEDIA_TMDB_NOT_FOUND_TTL_SECONDS,
)
from src.domains.connectors.clients.tmdb_client import REASON_NOT_FOUND, TmdbClient, TmdbError
from src.domains.media.cinema import FilmDetail, Person
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.tmdb_cache import cached
from src.domains.media.works import WorkKind

#: What a person was to a work: they directed it, or created it (a series).
type MakerRole = Literal["director", "creator"]

#: The credits that make a work theirs: directing it, or creating a series.
_JOBS: Mapping[str, MakerRole] = {"Director": "director", "Creator": "creator"}


class CareerPerson(BaseModel):
    """Who made a work: TMDB's id, their name, what they were to the work."""

    model_config = ConfigDict(frozen=True)

    tmdb_id: int = Field(description="TMDB's id of the person.")
    name: str = Field(description="Their name, as the work's credits give it.")
    role: MakerRole = Field(description="What they were to the work.")


def makers_of(people: Sequence[Person], role: MakerRole) -> tuple[CareerPerson, ...]:
    """The people of a credit whose pages TMDB can read: those it names by id."""
    return tuple(
        CareerPerson(tmdb_id=person.tmdb_id, name=person.name, role=role)
        for person in people
        if person.tmdb_id is not None
    )


def film_makers(detail: FilmDetail) -> tuple[CareerPerson, ...]:
    """A film's makers: its directors."""
    return makers_of(detail.directors, "director")


def work_makers(detail: WorkDetail) -> tuple[CareerPerson, ...]:
    """A typed work's makers: a series' creators, a film's directors."""
    if detail.work.ref.kind == "tv":
        return makers_of(detail.creators, "creator")
    return makers_of(detail.directors, "director")


class PersonWork(BaseModel):
    """One work a person directed or created, as TMDB lists it on their page.

    Every field is required: an entry kept before a field existed is a cache miss, read again.
    """

    model_config = ConfigDict(frozen=True)

    kind: WorkKind = Field(description="A film or a series.")
    tmdb_id: int = Field(description="TMDB's id of the work.")
    title: str = Field(description="Its title, in the reader's language when TMDB holds one.")
    release: date | None = Field(description="Its release (a series: its first airing).")
    poster_path: str | None = Field(description="TMDB image path of its poster.")
    genre_ids: tuple[int, ...] = Field(description="TMDB's genre ids, in its namespace.")
    rating: float | None = Field(description="TMDB's average rating, out of 10.")
    votes: int | None = Field(description="How many people rated it.")
    role: MakerRole = Field(description="What the person was to it.")


class PersonPage(BaseModel):
    """What a person's page holds, in one language."""

    name: str = Field(description="Their name.")
    biography: str = Field(description="Their biography, whole.")
    born: str | None = Field(description="Their birth date.")
    birthplace: str | None = Field(description="Where they were born.")
    profile_path: str | None = Field(description="TMDB image path of their portrait.")
    works: tuple[PersonWork, ...] = Field(description="Every work they directed or created.")


class _CachedPerson(BaseModel):
    """A person's TMDB page as kept: the projection, or None for a person TMDB does not know."""

    person: PersonPage | None = Field(default=None, description="The page, or none.")


def _text(value: object) -> str | None:
    """A non-empty string, or None."""
    return value.strip() or None if isinstance(value, str) else None


def _date(value: object) -> date | None:
    """A TMDB date (``YYYY-MM-DD``), or None when absent or unreadable."""
    text = _text(value)
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None


def _number(value: object) -> float | None:
    """A rating, or None (TMDB sends 0 for « nobody rated it »)."""
    return float(value) if isinstance(value, int | float) and value > 0 else None


def _count(value: object) -> int | None:
    """A vote count, or None."""
    return value if type(value) is int and value >= 0 else None


def _genres(value: object) -> tuple[int, ...]:
    """TMDB's genre ids, the unreadable ones left out."""
    return tuple(item for item in value if type(item) is int) if isinstance(value, list) else ()


def _work(
    entry: Mapping[str, Any], role: MakerRole, kind: WorkKind, work_id: int
) -> PersonWork | None:
    """One credit as a work, or None when it names no title."""
    title = _text(entry.get("title") if kind == "movie" else entry.get("name"))
    if title is None:
        return None
    return PersonWork(
        kind=kind,
        tmdb_id=work_id,
        title=title,
        release=_date(
            entry.get("release_date") if kind == "movie" else entry.get("first_air_date")
        ),
        poster_path=_text(entry.get("poster_path")),
        genre_ids=_genres(entry.get("genre_ids")),
        rating=_number(entry.get("vote_average")),
        votes=_count(entry.get("vote_count")),
        role=role,
    )


def works_of(credits: Mapping[str, Any]) -> tuple[PersonWork, ...]:
    """Every work a person directed or created, once each, from their combined credits.

    Args:
        credits: TMDB's ``combined_credits`` of the person.

    Returns:
        Their works, in TMDB's order; a work credited twice (directed and created) once, as its
        first credit says; an adult work never.
    """
    crew = credits.get("crew")
    seen: set[tuple[str, int]] = set()
    works: list[PersonWork] = []
    for entry in crew if isinstance(crew, list) else []:
        if not isinstance(entry, Mapping) or entry.get("adult") is True:
            continue
        role = _JOBS.get(str(entry.get("job")))
        kind = entry.get("media_type")
        work_id = entry.get("id")
        if role is None or kind not in ("movie", "tv") or type(work_id) is not int:
            continue
        if (kind, work_id) in seen:
            continue
        work = _work(entry, role, kind, work_id)
        if work is not None:
            seen.add((kind, work_id))
            works.append(work)
    return tuple(works)


def page_from(payload: Mapping[str, Any]) -> PersonPage | None:
    """A person's page, read from TMDB's answer; None when it names nobody."""
    name = _text(payload.get("name"))
    if name is None:
        return None
    credits = payload.get("combined_credits")
    return PersonPage(
        name=name,
        biography=_text(payload.get("biography")) or "",
        born=_text(payload.get("birthday")),
        birthplace=_text(payload.get("place_of_birth")),
        profile_path=_text(payload.get("profile_path")),
        works=works_of(credits) if isinstance(credits, Mapping) else (),
    )


async def _read_page(person_id: int, locale: str) -> _CachedPerson:
    """One person's page in one locale, from TMDB (cached by the caller)."""
    try:
        async with TmdbClient() as tmdb:
            payload = await tmdb.get(
                f"/person/{person_id}",
                {"language": locale, "append_to_response": "combined_credits"},
            )
    except TmdbError as error:
        if error.reason == REASON_NOT_FOUND:
            return _CachedPerson(person=None)
        raise
    return _CachedPerson(person=page_from(payload))


def _ttl(page: _CachedPerson) -> int:
    return MEDIA_TMDB_DETAIL_TTL_SECONDS if page.person else MEDIA_TMDB_NOT_FOUND_TTL_SECONDS


async def read_person_page(person_id: int, locale: str) -> PersonPage | None:
    """A person's page in a TMDB locale, through the section's cached door.

    Args:
        person_id: TMDB's id of the person.
        locale: The TMDB locale it is read in (``tmdb_locale``).

    Returns:
        The page, or None for a person TMDB does not know.

    Raises:
        TmdbError: TMDB did not answer (never read as « nobody »).
    """
    kept = await cached(
        f"{MEDIA_TMDB_CACHE_PREFIX}:person:{person_id}:{locale}",
        _CachedPerson,
        _ttl,
        lambda: _read_page(person_id, locale),
    )
    return kept.person


__all__ = [
    "CareerPerson",
    "MakerRole",
    "PersonPage",
    "PersonWork",
    "film_makers",
    "makers_of",
    "page_from",
    "read_person_page",
    "work_makers",
    "works_of",
]
