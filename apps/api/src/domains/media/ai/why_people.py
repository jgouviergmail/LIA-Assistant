"""The careers « Why watch it » tells: a film's directors, a series' creators, read on TMDB.

Owner request 2026-12-05: the director's career, written, and TMDB's own pages of the other
works they made. A person's TMDB page is read once per language through the section's cached
door (family ``media:tmdb``): their biography (in the reader's language, else in English), when
and where they were born, and every work they directed or created. The model is handed the
most noted of those works, by year; the page lists the same works itself, from these facts,
never from the model's words.

Never raises: a person TMDB cannot read leaves no career, and the brief is written without it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal

import structlog
from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import (
    MEDIA_AI_WHY_BIOGRAPHY_CHARS,
    MEDIA_AI_WHY_CAREER_WORKS_MAX,
    MEDIA_AI_WHY_PEOPLE_MAX,
    MEDIA_TMDB_CACHE_PREFIX,
    MEDIA_TMDB_DETAIL_TTL_SECONDS,
    MEDIA_TMDB_NOT_FOUND_TTL_SECONDS,
)
from src.core.i18n_types import Language
from src.core.text_clip import clip_on_word
from src.domains.connectors.clients.tmdb_client import REASON_NOT_FOUND, TmdbClient, TmdbError
from src.domains.media.cinema import TMDB_FALLBACK_LANGUAGE
from src.domains.media.cinema_service import tmdb_locale
from src.domains.media.tmdb_cache import cached

logger = structlog.get_logger(__name__)

#: The credits that make a career told here: directing a work, or creating a series.
_JOBS: Mapping[str, Literal["director", "creator"]] = {
    "Director": "director",
    "Creator": "creator",
}

#: A work's kind as TMDB names it, and as its page's address does.
type CareerKind = Literal["movie", "tv"]


class CareerPerson(BaseModel):
    """Whose career a work names: TMDB's id, their name, what they were to the work."""

    model_config = ConfigDict(frozen=True)

    tmdb_id: int = Field(description="TMDB's id of the person.")
    name: str = Field(description="Their name, as the work's credits give it.")
    role: Literal["director", "creator"] = Field(description="What they were to the work.")


class CareerWork(BaseModel):
    """One work of a career, as TMDB lists it."""

    model_config = ConfigDict(frozen=True)

    kind: CareerKind = Field(description="A film or a series.")
    tmdb_id: int = Field(description="TMDB's id of the work: its page's address.")
    title: str = Field(description="Its title, in the reader's language when TMDB holds one.")
    year: int | None = Field(default=None, description="Its release (or first airing) year.")
    rating: float | None = Field(default=None, description="TMDB's average rating, out of 10.")
    votes: int | None = Field(default=None, description="How many people rated it.")
    role: Literal["director", "creator"] = Field(description="What the person was to it.")


class Career(BaseModel):
    """A person's career, as « Why watch it » reads and shows it."""

    model_config = ConfigDict(frozen=True)

    tmdb_id: int = Field(description="TMDB's id of the person: their page's address.")
    name: str = Field(description="Their name.")
    role: Literal["director", "creator"] = Field(description="What they were to the work.")
    biography: str | None = Field(default=None, description="TMDB's biography, cut on a word.")
    born: str | None = Field(default=None, description="Their birth date, as TMDB gives it.")
    birthplace: str | None = Field(default=None, description="Where they were born.")
    works: tuple[CareerWork, ...] = Field(
        default=(), description="Their most noted other works, the latest first."
    )
    works_total: int = Field(default=0, description="Every other work they directed or created.")


class _PersonPage(BaseModel):
    """What a person's page holds that a career reads, in one language."""

    name: str = Field(description="Their name.")
    biography: str = Field(default="", description="Their biography, whole.")
    born: str | None = Field(default=None, description="Their birth date.")
    birthplace: str | None = Field(default=None, description="Where they were born.")
    works: tuple[CareerWork, ...] = Field(default=(), description="Every work they made.")


class _CachedPerson(BaseModel):
    """A person's TMDB page as kept: the projection, or None for a person TMDB does not know."""

    person: _PersonPage | None = Field(default=None, description="The page, or none.")


def _text(value: object) -> str | None:
    """A non-empty string, or None."""
    return value.strip() or None if isinstance(value, str) else None


def _year(value: object) -> int | None:
    """The year of a TMDB date (``YYYY-MM-DD``), or None."""
    text = _text(value)
    if text is None or len(text) < 4 or not text[:4].isdigit():
        return None
    return int(text[:4])


def _number(value: object) -> float | None:
    """A rating, or None (TMDB sends 0 for « nobody rated it »)."""
    return float(value) if isinstance(value, int | float) and value > 0 else None


def _count(value: object) -> int | None:
    """A vote count, or None."""
    return value if type(value) is int and value >= 0 else None


def works_of(credits: Mapping[str, Any]) -> tuple[CareerWork, ...]:
    """Every work a person directed or created, once each, from their combined credits.

    Args:
        credits: TMDB's ``combined_credits`` of the person.

    Returns:
        Their works, in TMDB's order; a work credited twice (directed and created) once, as
        its first credit says.
    """
    crew = credits.get("crew")
    seen: set[tuple[str, int]] = set()
    works: list[CareerWork] = []
    for entry in crew if isinstance(crew, list) else []:
        if not isinstance(entry, Mapping):
            continue
        role = _JOBS.get(str(entry.get("job")))
        kind = entry.get("media_type")
        work_id = entry.get("id")
        if role is None or kind not in ("movie", "tv") or type(work_id) is not int:
            continue
        title = _text(entry.get("title") if kind == "movie" else entry.get("name"))
        if title is None or (kind, work_id) in seen:
            continue
        seen.add((kind, work_id))
        works.append(
            CareerWork(
                kind=kind,
                tmdb_id=work_id,
                title=title,
                year=_year(
                    entry.get("release_date") if kind == "movie" else entry.get("first_air_date")
                ),
                rating=_number(entry.get("vote_average")),
                votes=_count(entry.get("vote_count")),
                role=role,
            )
        )
    return tuple(works)


def page_from(payload: Mapping[str, Any]) -> _PersonPage | None:
    """A person's page, read from TMDB's answer; None when it names nobody."""
    name = _text(payload.get("name"))
    if name is None:
        return None
    credits = payload.get("combined_credits")
    return _PersonPage(
        name=name,
        biography=_text(payload.get("biography")) or "",
        born=_text(payload.get("birthday")),
        birthplace=_text(payload.get("place_of_birth")),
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


async def _page(person_id: int, locale: str) -> _PersonPage | None:
    """A person's page in a locale, through the section's cached door."""
    kept = await cached(
        f"{MEDIA_TMDB_CACHE_PREFIX}:person:{person_id}:{locale}",
        _CachedPerson,
        _ttl,
        lambda: _read_page(person_id, locale),
    )
    return kept.person


def career_from(
    person: CareerPerson,
    page: _PersonPage,
    *,
    biography: str,
    exclude: tuple[CareerKind, int] | None,
) -> Career:
    """A career as told: the most noted other works, the latest first, and their exact total.

    Args:
        person: Whose career it is, as the work names them.
        page: Their TMDB page.
        biography: Their biography, in the reader's language or in English.
        exclude: The work being read about: not one of its own « other works ».

    Returns:
        The career.
    """
    others = [work for work in page.works if (work.kind, work.tmdb_id) != exclude]
    noted = sorted(others, key=lambda work: (work.votes or 0), reverse=True)
    shown = sorted(
        noted[:MEDIA_AI_WHY_CAREER_WORKS_MAX],
        key=lambda work: (work.year or 0),
        reverse=True,
    )
    return Career(
        tmdb_id=person.tmdb_id,
        name=page.name or person.name,
        role=person.role,
        biography=clip_on_word(biography, MEDIA_AI_WHY_BIOGRAPHY_CHARS) if biography else None,
        born=page.born,
        birthplace=page.birthplace,
        works=tuple(shown),
        works_total=len(others),
    )


async def read_careers(
    people: Sequence[CareerPerson],
    *,
    language: Language,
    exclude: tuple[CareerKind, int] | None,
) -> tuple[Career, ...]:
    """The careers of a work's directors (or creators), read on TMDB. Never raises.

    Args:
        people: Whose careers the work names, in its credits' order.
        language: The reader's language: a biography is read in it, else in English.
        exclude: The work itself, left out of each list of other works.

    Returns:
        One career per person TMDB could read, at most ``MEDIA_AI_WHY_PEOPLE_MAX``.
    """
    locale = tmdb_locale(language)
    # The catalogue's one fallback (the cinema's own): a biography TMDB holds in no other.
    fallback = tmdb_locale(TMDB_FALLBACK_LANGUAGE)
    careers: list[Career] = []
    for person in people[:MEDIA_AI_WHY_PEOPLE_MAX]:
        try:
            page = await _page(person.tmdb_id, locale)
            if page is None:
                continue
            biography = page.biography
            if not biography and locale != fallback:
                english = await _page(person.tmdb_id, fallback)
                biography = english.biography if english else ""
        except TmdbError as error:
            # The type and TMDB's reason, never its words: a career unread is no career.
            logger.info("media_why_career_unread", reason=error.reason)
            continue
        careers.append(career_from(person, page, biography=biography, exclude=exclude))
    return tuple(careers)


__all__ = [
    "Career",
    "CareerKind",
    "CareerPerson",
    "CareerWork",
    "career_from",
    "page_from",
    "read_careers",
    "works_of",
]
