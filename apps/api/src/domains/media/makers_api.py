"""« Films of the director » on the wire (ADR-401 amendment 2026-12-17): the makers of a work and
their works, posters and portraits through the section's image proxy, dates as dates (the page
writes the year in its own language).

Every closed list here is mirrored by the web's answer door (`lib/media/makers.ts`) and declared
in `tests/unit/test_web_closed_lists_guard.py`.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from src.core.constants import MEDIA_TMDB_POSTER_SIZE, MEDIA_TMDB_PROFILE_SIZE
from src.domains.media.makers import Maker, MakerStatus, MakerWork, WorkMakers
from src.domains.media.people import MakerRole
from src.domains.media.urls import tmdb_image_url
from src.domains.media.works import WorkKind


class MakerWorkResponse(BaseModel):
    """One work of a maker, as the list shows it."""

    kind: WorkKind = Field(description="A film (`movie`) or a series (`tv`): the sheet it opens.")
    tmdb_id: int = Field(description="TMDB's id of the work.")
    title: str = Field(description="Its title, in the reader's language when TMDB holds one.")
    release_date: date | None = Field(description="Its release (a series: its first airing).")
    genres: list[str] = Field(description="Its genres, named in the reader's language.")
    poster_url: str | None = Field(description="Its poster, through the section's image proxy.")
    role: MakerRole = Field(description="What the maker was to it.")
    current: bool = Field(description="Whether it is the work whose makers were asked for.")


class MakerResponse(BaseModel):
    """One maker of a work, and the works they made, the latest first."""

    tmdb_id: int = Field(description="TMDB's id of the person.")
    name: str = Field(description="Their name.")
    role: MakerRole = Field(description="What they were to the work.")
    photo_url: str | None = Field(description="Their portrait, through the section's proxy.")
    status: MakerStatus = Field(
        description="`used` (works listed), `empty` (none to list), `unavailable` (TMDB could "
        "not read them: never « no work »)."
    )
    works: list[MakerWorkResponse] = Field(description="Their works, the latest first.")
    total: int | None = Field(description="Every work they made; null when unread.")
    truncated: bool = Field(description="Whether the list was cut before the total.")


class WorkMakersResponse(BaseModel):
    """The makers of a work TMDB names by id, in its credits' order."""

    makers: list[MakerResponse] = Field(
        description="Its makers: a film's directors, a series' creators."
    )


def _work(work: MakerWork) -> MakerWorkResponse:
    return MakerWorkResponse(
        kind=work.kind,
        tmdb_id=work.tmdb_id,
        title=work.title,
        release_date=work.release,
        genres=list(work.genres),
        poster_url=tmdb_image_url(MEDIA_TMDB_POSTER_SIZE, work.poster_path),
        role=work.role,
        current=work.current,
    )


def _maker(maker: Maker) -> MakerResponse:
    return MakerResponse(
        tmdb_id=maker.tmdb_id,
        name=maker.name,
        role=maker.role,
        photo_url=tmdb_image_url(MEDIA_TMDB_PROFILE_SIZE, maker.profile_path),
        status=maker.status,
        works=[_work(work) for work in maker.works],
        total=maker.total,
        truncated=maker.truncated,
    )


def makers_response(found: WorkMakers) -> WorkMakersResponse:
    """The makers of a work, as the page reads them."""
    return WorkMakersResponse(makers=[_maker(maker) for maker in found.makers])


__all__ = ["MakerResponse", "MakerWorkResponse", "WorkMakersResponse", "makers_response"]
