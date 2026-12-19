"""The careers « Why watch it » tells: a film's directors, a series' creators, read on TMDB.

Owner request 2026-12-05: the director's career, written, and TMDB's own pages of the other
works they made. A person's page is read through Media's one door (`media/people.py`, cached
once per language): their biography (in the reader's language, else in English), when and
where they were born, and every work they directed or created. The model is handed the most
noted of those works, by year; the page lists the same works itself, from these facts, never
from the model's words.

`CareerWork` is the answer's own shape, kept with every brief written (`WhyCareer.works`): it
changes only as the answers already kept can still be read.

Never raises: a person TMDB cannot read leaves no career, and the brief is written without it.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

import structlog
from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import (
    MEDIA_AI_WHY_BIOGRAPHY_CHARS,
    MEDIA_AI_WHY_CAREER_WORKS_MAX,
    MEDIA_AI_WHY_PEOPLE_MAX,
)
from src.core.i18n_types import Language
from src.core.text_clip import clip_on_word
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.cinema import TMDB_FALLBACK_LANGUAGE
from src.domains.media.cinema_service import tmdb_locale
from src.domains.media.people import CareerPerson, PersonPage, PersonWork, read_person_page
from src.domains.media.works import WorkKind

logger = structlog.get_logger(__name__)

#: A work's kind as TMDB names it, and as its page's address does.
type CareerKind = WorkKind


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


def career_work(work: PersonWork) -> CareerWork:
    """A work of a person's page in the answer's shape."""
    return CareerWork(
        kind=work.kind,
        tmdb_id=work.tmdb_id,
        title=work.title,
        year=work.release.year if work.release else None,
        rating=work.rating,
        votes=work.votes,
        role=work.role,
    )


def career_from(
    person: CareerPerson,
    page: PersonPage,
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
    others = [career_work(work) for work in page.works if (work.kind, work.tmdb_id) != exclude]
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
            page = await read_person_page(person.tmdb_id, locale)
            if page is None:
                continue
            biography = page.biography
            if not biography and locale != fallback:
                english = await read_person_page(person.tmdb_id, fallback)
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
    "career_work",
    "read_careers",
]
