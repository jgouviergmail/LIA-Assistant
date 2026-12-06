"""The work a click names, read through the section's own doors (lot H).

« Why watch it » and « translate » read the same thing the page shows: a film's page from TMDB
(its cached door) or one broadcast of the country's active guide. What is read becomes the
model's facts and, for a translation, the text itself: a text is read HERE, never sent by the
page, so a click can only translate what the section holds. Each refusal is the page's route's
own: an unserved country, a film TMDB does not know, a broadcast the guide no longer holds.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, NoReturn
from zoneinfo import ZoneInfo

import structlog

from src.core.exceptions import (
    raise_external_service_fetch_error,
    raise_not_found_or_unauthorized,
    raise_service_not_set_up,
    raise_unprocessable_entity,
)
from src.core.i18n_types import Language, iso_639_1_code
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.ai.door import MediaAISection
from src.domains.media.ai.facts import broadcast_lines, detail_lines, stream_lines
from src.domains.media.ai.schemas import WorkRequest
from src.domains.media.ai.why_people import CareerKind, CareerPerson
from src.domains.media.ai.why_research import WhySubject
from src.domains.media.cinema import FilmDetail, Person
from src.domains.media.cinema_service import CinemaUnavailable, read_film_detail
from src.domains.media.countries import country
from src.domains.media.stream_details import read_work_detail
from src.domains.media.tv_guide import guide_snapshot, read_broadcast
from src.domains.media.tv_sources import tv_source
from src.domains.media.tv_windows import within_reach

logger = structlog.get_logger(__name__)

#: What became of a broadcast's film on TMDB, as the register files it: read, could not be
#: read, or never opened because the instance's TMDB is off (nothing filed, ADR-280).
type MatchedFilmRead = Literal["read", "failed", "off"]


@dataclass(frozen=True, slots=True)
class WorkRead:
    """What a click learned of the work it names.

    Attributes:
        lines: The facts a model is handed about it.
        text: Its synopsis (a film) or its whole description (a broadcast), if any.
        text_language: ISO 639-1 code of the language that text is written in.
        ends_at: When a broadcast ends: nothing about it is worth keeping past that.
        subject: What « Why watch it » searches the specialised sites for.
        people: Whose careers « Why watch it » reads on TMDB (its directors, a series' creators).
        tmdb_work: The work on TMDB, left out of its makers' « other works ».
        matched_film: A broadcast's film on TMDB: its directors are read by « Why watch it »
            alone (``matched_film_people``), never for a translation.
    """

    lines: list[str]
    text: str | None
    text_language: str | None
    ends_at: datetime | None = None
    subject: WhySubject = field(kw_only=True)
    people: tuple[CareerPerson, ...] = ()
    tmdb_work: tuple[CareerKind, int] | None = None
    matched_film: int | None = None


def careers_of(
    people: tuple[Person, ...], role: Literal["director", "creator"]
) -> tuple[CareerPerson, ...]:
    """The people of a credit whose careers TMDB can read: those it names by id."""
    return tuple(
        CareerPerson(tmdb_id=person.tmdb_id, name=person.name, role=role)
        for person in people
        if person.tmdb_id is not None
    )


async def matched_film_people(
    tmdb_id: int, *, code: str, language: Language
) -> tuple[tuple[CareerPerson, ...], MatchedFilmRead]:
    """A broadcast's film's directors, as TMDB names them. Never raises.

    Args:
        tmdb_id: The film the broadcast was matched to.
        code: The country the work is read for.
        language: The reader's language, canonical.

    Returns:
        Its directors TMDB names by id (none when it names none, or no longer holds the film),
        and what became of the read: a failure is said as one, never as « no director », and
        a TMDB the instance switched off was never opened.
    """
    try:
        detail = await read_film_detail(tmdb_id, country_code=code, language=language)
    except CinemaUnavailable:
        return (), "off"
    except Exception as error:
        logger.info("media_why_matched_film_unread", error_type=type(error).__name__)
        return (), "failed"
    return (careers_of(detail.directors, "director") if detail is not None else ()), "read"


def tmdb_failed(error: TmdbError) -> NoReturn:
    """A TMDB failure is an error, never « nothing »; its status is TMDB's own."""
    raise_external_service_fetch_error("tmdb", error.reason, error.status)


def served_country(code: str) -> ZoneInfo:
    """The zone of a served country, or the 404 of a country the section does not serve."""
    place = country(code)
    if place is None:
        raise_not_found_or_unauthorized("media_country")
    return ZoneInfo(place.zone)


async def _film(tmdb_id: int, code: str, language: Language) -> FilmDetail:
    try:
        detail = await read_film_detail(tmdb_id, country_code=code, language=language)
    except CinemaUnavailable as unavailable:
        raise_service_not_set_up("tmdb", unavailable.reason)
    except TmdbError as error:
        tmdb_failed(error)
    if detail is None:
        raise_not_found_or_unauthorized("film")
    return detail


def work_section(reference: WorkRequest) -> MediaAISection:
    """The catalogue a click's work is read from, as the consultation register names it.

    Args:
        reference: A film or a typed Stream work on TMDB, or a broadcast in the guide.

    Returns:
        ``series`` for TMDB's series, ``film`` for its films, ``guide`` for a broadcast.
    """
    if reference.work is not None:
        return "series" if reference.work.kind == "tv" else "film"
    return "film" if reference.film is not None else "guide"


async def read_work(
    reference: WorkRequest, *, code: str, language: Language, now: datetime
) -> WorkRead:
    """Read the work a click names.

    Args:
        reference: A film by its TMDB id, or a broadcast by its channel and start.
        code: The country it is read for.
        language: The reader's language (a film's page is read in it).
        now: The present (a broadcast's start must be within the guide's reach).

    Returns:
        Its facts and its text.

    Raises:
        NotFoundError: An unserved country, an unknown film, a broadcast the guide lacks.
        UnprocessableEntityError: A start out of the guide's reach.
        ExternalServiceError: The cinema is not set up here, or TMDB did not answer.
    """
    zone = served_country(code)
    if reference.work is not None:
        try:
            typed = await read_work_detail(reference.work, country=code, language=language)
        except CinemaUnavailable as unavailable:
            raise_service_not_set_up("tmdb", unavailable.reason)
        except TmdbError as error:
            tmdb_failed(error)
        if typed is None:
            raise_not_found_or_unauthorized("media_work")
        series = typed.work.ref.kind == "tv"
        release = typed.work.release_date
        return WorkRead(
            stream_lines(typed),
            typed.work.overview,
            typed.work.overview_language,
            subject=WhySubject(
                typed.work.title,
                release.year if release else None,
                tuple(person.name for person in (typed.creators if series else typed.directors)),
            ),
            people=(
                careers_of(typed.creators, "creator")
                if series
                else careers_of(typed.directors, "director")
            ),
            tmdb_work=("tv" if series else "movie", typed.work.ref.tmdb_id),
        )
    if reference.film is not None:
        detail = await _film(reference.film, code, language)
        release = detail.film.release_date
        return WorkRead(
            detail_lines(detail),
            detail.film.overview,
            detail.overview_language,
            subject=WhySubject(
                detail.film.title,
                release.year if release else None,
                tuple(person.name for person in detail.directors),
            ),
            people=careers_of(detail.directors, "director"),
            tmdb_work=("movie", detail.film.tmdb_id),
        )
    channel, start = reference.channel, reference.start
    if channel is None or start is None:  # the request's own validator refuses this shape
        raise_unprocessable_entity("name a broadcast by its channel and its start", field="start")
    if not within_reach(start, now):
        raise_unprocessable_entity("start is out of reach", field="start")
    async with guide_snapshot() as db:
        found = await read_broadcast(db, code, channel, start)
    source = tv_source(code)
    if found is None or source is None:
        raise_not_found_or_unauthorized("tv_broadcast")
    lines = broadcast_lines(
        found.broadcast,
        channel=found.channel.name,
        zone=zone,
        description=found.description,
        credits=found.credits,
    )
    # The list's synopsis is a cut of the description: the description is the text, whole.
    matched = found.broadcast.film
    return WorkRead(
        lines,
        found.description,
        iso_639_1_code(source.language),
        ends_at=found.broadcast.stop_at,
        subject=WhySubject(
            (matched.title if matched and matched.title else None) or found.broadcast.title,
            (matched.year if matched else None) or found.broadcast.year,
            tuple(found.credits.get("director", ())),
        ),
        tmdb_work=("movie", matched.tmdb_id) if matched else None,
        matched_film=matched.tmdb_id if matched else None,
    )


__all__ = ["WorkRead", "read_work", "served_country", "tmdb_failed", "work_section"]
