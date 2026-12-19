"""The feed's cinema (ADR-422): the films released in the coming days, in the person's genres.

An update reads the person's country's cinema through Media's own door (``read_cinema_view``,
its lists cached for every account of the country): the upcoming view, and the films released
today (the upcoming view starts tomorrow), within ``feed_cinema_days``; a display shows those not
released yet or released today.
A film is keyed by its TMDB id: it is news once. Offered while the instance offers Media and its
film catalogue serves; a card opens the film in Media.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import ClassVar, Final

import structlog
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

from src.core.config import settings
from src.core.local_day import local_today
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.feed.constants import FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedIllustration, FeedTarget
from src.domains.feed.sources.base import RemoteSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.media_place import media_place
from src.domains.feed.sources.text import clipped, whole
from src.domains.media.cinema_api import film_response
from src.domains.media.cinema_service import (
    CinemaUnavailable,
    read_cinema_view,
    read_genres,
    tmdb_unavailable_reason,
)
from src.domains.media.views import CinemaView

logger = structlog.get_logger(__name__)


#: The genres a film's card names: its first ones, in TMDB's order.
_GENRES_SHOWN: Final = 3


class CinemaUnserved(Exception):
    """The person's Media country is no longer served."""


async def _genre_names(ctx: SourceContext) -> dict[int, str]:
    """TMDB's film genres in the person's language, from Media's cached reference; none when it
    cannot be read — a garnish never takes the films down."""
    try:
        return {genre.id: genre.name for genre in await read_genres(ctx.language)}
    except (CinemaUnavailable, TmdbError) as exc:
        logger.info("feed_cinema_genres_unread", error_type=type(exc).__name__)
        return {}


def _other_title(original: str | None, shown: str) -> str | None:
    """The original title, when it is not the one shown."""
    if not original or original.casefold() == shown.casefold():
        return None
    return original


class KeptFilm(BaseModel):
    """What an update keeps of one film until the next."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tmdb_id: int = Field(description="TMDB's id of the film.")
    title: str = Field(description="Its title in the person's language, else the original.")
    released_on: date = Field(description="Its release date in the person's country.")
    overview: str | None = Field(description="Its synopsis.")
    poster_url: str | None = Field(description="Its poster, through the proxy.")
    vote_average: float | None = Field(description="TMDB users' mean rating out of 10.")
    vote_count: int = Field(default=0, description="How many TMDB users rated it.")
    genres: list[str] = Field(
        default_factory=list, description="Its genres, named in the person's language by TMDB."
    )
    original_title: str | None = Field(
        default=None, description="Its original title, when it differs from the one shown."
    )


class KeptFilms(BaseModel):
    """An update's films, and whether the cinema's lists were read whole."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    films: list[KeptFilm] = Field(description="The films released within the coming days.")
    complete: bool = Field(description="Every list of the view was read whole.")


def film_card(film: KeptFilm) -> FeedCardDraft:
    """A film's card: its title, its release, its rating, its genres, its original title, its
    whole synopsis — room beside its poster (owner, 2026-12-14) —, its poster."""
    return FeedCardDraft(
        kind=FeedKind.CINEMA,
        item_key=f"film:{film.tmdb_id}",
        title=clipped(film.title, FEED_TITLE_MAX_CHARS) or "",
        excerpt=whole(film.overview),
        facts=(
            FeedFact(
                label_key="cinema",
                values={
                    "released_on": film.released_on.isoformat(),
                    "rating": film.vote_average,
                    "votes": film.vote_count or None,
                    "genres": film.genres,
                    "original_title": film.original_title,
                },
            ),
        ),
        illustration=(
            FeedIllustration(type="image", url=film.poster_url) if film.poster_url else None
        ),
        target=FeedTarget(type="media", params={"tab": "cinema", "film": str(film.tmdb_id)}),
    )


class CinemaSource(RemoteSource):
    """The films released in the coming days, in the person's favourite genres."""

    kind: ClassVar[FeedKind] = FeedKind.CINEMA

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance offers Media and its film catalogue serves."""
        if not await is_capability_enabled(PlatformCapability.MEDIA):
            return False
        return await tmdb_unavailable_reason() is None

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        """The upcoming films of the person's country, read at an update: kept until the next.

        Raises:
            CinemaUnserved: The country is no longer served.
            CinemaUnavailable: The film catalogue does not serve.
            TmdbError: The catalogue did not answer.
        """
        place = await media_place(ctx)
        if place is None:
            raise CinemaUnserved
        genres = frozenset(place.preferences.favorite_cinema_genres if place.preferences else [])
        names = await _genre_names(ctx)
        listings = [
            await read_cinema_view(
                view, country_code=place.code, language=ctx.language, genre_ids=genres, now=ctx.now
            )
            for view in (CinemaView.THIS_WEEK, CinemaView.UPCOMING)
        ]
        today = listings[0].today
        last = today + timedelta(days=settings.feed_cinema_days)
        films: dict[int, KeptFilm] = {}
        for answer in (film_response(film) for listing in listings for film in listing.films):
            if answer.release_date is not None and today <= answer.release_date <= last:
                films.setdefault(
                    answer.tmdb_id,
                    KeptFilm(
                        tmdb_id=answer.tmdb_id,
                        title=answer.title,
                        released_on=answer.release_date,
                        overview=answer.overview,
                        poster_url=answer.poster_url,
                        vote_average=answer.vote_average,
                        vote_count=answer.vote_count,
                        genres=[names[g] for g in answer.genre_ids if g in names][:_GENRES_SHOWN],
                        original_title=_other_title(answer.original_title, answer.title),
                    ),
                )
        return KeptFilms(
            films=list(films.values()), complete=all(listing.complete for listing in listings)
        ).model_dump(mode="json")

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The kept films not released before today, the soonest first."""
        try:
            answer = KeptFilms.model_validate(kept)
        except ValidationError:
            return SourceResult.unavailable(self.kind)
        today = local_today(ctx.now, ctx.zone)
        coming = sorted(
            (film for film in answer.films if film.released_on >= today),
            key=lambda film: (film.released_on, film.tmdb_id),
        )
        result = capped(self.kind, [film_card(film) for film in coming], len(coming), ctx.cap)
        if not answer.complete:
            return SourceResult(
                kind=self.kind, status=result.status, cards=result.cards, total=None, truncated=True
            )
        return result
