"""What the Media section's AI routes take and answer (lot H).

Every answer comes with what it cost NOW (``usage``: tokens and euros, the account's own
price) or says it was served from what was kept (``held``), so the page shows one or the
other under it. A reference names a work as the page does: a film by its TMDB id, a broadcast
by its channel and its start (stable across refreshes).
"""

from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from src.core.constants import (
    MEDIA_AI_SEARCH_MAX_CHARS,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TV_NAME_MAX_CHARS,
)
from src.core.llm_usage import LLMUsage
from src.domains.media.ai.why_people import CareerWork
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.schemas import (
    CinemaFilmResponse,
    CinemaPickState,
    GuideState,
    TonightPool,
    TvBroadcastResponse,
    TvChannelResponse,
)
from src.domains.media.stream_models import GenreRef, StreamView
from src.domains.media.stream_platforms import PlatformKey
from src.domains.media.stream_tonight import StreamTonight
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_windows import TimeSlice
from src.domains.media.views import CinemaView, TvView
from src.domains.media.works import WorkKind, WorkRef

#: A served country; the person's own when absent.
_COUNTRY_PATTERN = r"^[A-Za-z]{2}$"
_COUNTRY_DESCRIPTION = "A served country; the person's own when absent."
#: The tabs a search may fill, and the cinema tab's views (the API's, and the person's list).
SearchTab = Literal["tv", "cinema", "stream"]
CinemaTabView = CinemaView | Literal["watchlist"]


class _Costed(BaseModel):
    usage: LLMUsage | None = Field(
        default=None, description="What it cost now; none when nothing was spent on it now."
    )
    held: bool = Field(
        default=False, description="Served from what was kept: no model was asked for it now."
    )


# --- tonight ---------------------------------------------------------------------------


class AIRequest(BaseModel):
    """One explicit gesture; no server-generated identity may bypass replay protection."""

    model_config = ConfigDict(extra="forbid")
    request_id: UUID = Field(description="Client gesture UUID, reused on delivery retries.")


class TonightRequest(AIRequest):
    """Tonight for me."""

    country: str | None = Field(
        default=None, pattern=_COUNTRY_PATTERN, description=_COUNTRY_DESCRIPTION
    )


class TonightBroadcastPick(BaseModel):
    """A broadcast of tonight's prime time, and why it is worth the evening."""

    broadcast: TvBroadcastResponse = Field(description="The broadcast, as the guide shows it.")
    channel: TvChannelResponse = Field(description="Its channel.")
    reason: str | None = Field(default=None, description="Why it is worth it; none when unsaid.")


class TonightFilmPick(BaseModel):
    """The best-rated film showing at the cinema, and why."""

    film: CinemaFilmResponse = Field(description="The film, as the cinema shows it.")
    reason: str | None = Field(default=None, description="Why it is worth it; none when unsaid.")


class TonightAnswer(BaseModel):
    """Tonight's picks, chosen by rule; only their reasons are written by a model."""

    country: str = Field(description="The country the picks are for.")
    zone: str | None = Field(default=None, description="Its zone, the picks' hours read there.")
    day: date | None = Field(default=None, description="The TV day the picks are of.")
    guide_state: GuideState = Field(description="Whether the guide could be read.")
    pool: TonightPool | None = Field(
        default=None,
        description="Where the broadcasts come from: the person's channels, or the main ones.",
    )
    broadcasts: list[TonightBroadcastPick] = Field(
        default_factory=list, description="Tonight's broadcasts, best first."
    )
    cinema_state: CinemaPickState = Field(
        description="Whether the cinema was read and had a film to offer."
    )
    film: TonightFilmPick | None = Field(default=None, description="The cinema's pick.")
    stream: StreamTonight = Field(
        default_factory=StreamTonight, description="Cached Stream picks and their source deadline."
    )


class TonightResponse(_Costed):
    """Tonight for me, and what it cost."""

    answer: TonightAnswer = Field(description="The picks and their reasons.")


# --- a search in plain words -----------------------------------------------------------


class SearchRequest(AIRequest):
    """A search typed in the person's own words."""

    text: str = Field(
        min_length=1, max_length=MEDIA_AI_SEARCH_MAX_CHARS, description="What the person typed."
    )
    tab: SearchTab = Field(description="The tab whose filters are asked.")
    country: str | None = Field(
        default=None, pattern=_COUNTRY_PATTERN, description=_COUNTRY_DESCRIPTION
    )


class SearchChannel(BaseModel):
    """A channel a search named."""

    source_id: str = Field(description="The guide's channel id.")
    name: str = Field(description="Its name.")


class TvSearchFilters(BaseModel):
    """The TV guide's own filters."""

    view: TvView | None = Field(default=None, description="The view; unchanged when none.")
    day: date | None = Field(default=None, description="A covered day; unchanged when none.")
    genres: list[TvGenre] = Field(default_factory=list, description="Genres to keep.")
    slices: list[TimeSlice] = Field(default_factory=list, description="Moments to keep.")
    channels: list[SearchChannel] = Field(default_factory=list, description="Channels to keep.")
    search: str | None = Field(default=None, description="Words to look for.")


class CinemaSearchFilters(BaseModel):
    """The cinema's own filters."""

    view: CinemaTabView | None = Field(default=None, description="The view; unchanged when none.")
    genres: list[int] = Field(default_factory=list, description="TMDB genre ids to keep.")
    origin: CinemaOrigin | None = Field(
        default=None, description="Where the films come from; unchanged when none."
    )


class StreamSearchFilters(BaseModel):
    """Only values admitted by Stream's own controls."""

    view: StreamView | None = Field(
        default=None, description="Selection view, when explicitly named."
    )
    kind: WorkKind | None = Field(
        default=None, description="Movie or series, when explicitly named."
    )
    platform: PlatformKey | None = Field(
        default=None, description="Followed brand, never a subscription claim."
    )
    genres: list[GenreRef] = Field(
        default_factory=list, description="Genre identities scoped to their work kind."
    )
    origin: CinemaOrigin | None = Field(
        default=None, description="Actual country or region of origin."
    )
    title_words: str | None = Field(
        default=None, description="Words for explicit title search beyond the selection."
    )


class SearchAnswer(BaseModel):
    """The filters read from the person's words, for the page to apply and show."""

    tab: SearchTab = Field(description="The tab they are for.")
    tv: TvSearchFilters | None = Field(default=None, description="The guide's filters.")
    cinema: CinemaSearchFilters | None = Field(default=None, description="The cinema's.")
    stream: StreamSearchFilters | None = Field(default=None, description="Stream's typed filters.")
    unmatched: int = Field(
        default=0, ge=0, description="How many values the model named that nothing matched."
    )


class SearchResponse(_Costed):
    """A search in plain words, and what it cost."""

    answer: SearchAnswer = Field(description="The filters.")


# --- why watch it, a translation -------------------------------------------------------


class WorkRequest(AIRequest):
    """A film by its TMDB id, or a broadcast by its channel and its start."""

    film: int | None = Field(
        default=None, ge=1, le=MEDIA_TMDB_ID_MAX, description="TMDB's id of the film."
    )
    work: WorkRef | None = Field(default=None, description="Typed Stream film or series identity.")
    channel: str | None = Field(
        default=None, max_length=MEDIA_TV_NAME_MAX_CHARS, description="The channel's source id."
    )
    start: AwareDatetime | None = Field(
        default=None, description="When the broadcast starts, with its offset."
    )
    country: str | None = Field(
        default=None, pattern=_COUNTRY_PATTERN, description=_COUNTRY_DESCRIPTION
    )

    @model_validator(mode="after")
    def _one_work(self) -> WorkRequest:
        broadcast = self.channel is not None or self.start is not None
        if sum((self.film is not None, self.work is not None, broadcast)) != 1 or (
            broadcast and (self.channel is None or self.start is None)
        ):
            raise ValueError("name one typed work, a film, or a complete broadcast reference")
        return self


class WhyCited(BaseModel):
    """One thing a specialised page says of the work, held to its own words."""

    text: str = Field(description="What the page says, in the reader's language.")
    page: int = Field(description="The number of its page among ``sources``.")
    quote: str = Field(description="The page's own words it rests on, as the page spells them.")


class WhySource(BaseModel):
    """A page of a specialised site the brief cites."""

    number: int = Field(description="What the brief cites it by.")
    site: str = Field(description="The site's name, as a reader knows it.")
    kind: Literal["critic", "aggregator", "reference"] = Field(description="What its pages are.")
    url: str = Field(description="The page's address, opened outside LIA.")
    title: str = Field(description="The page's title.")
    read: Literal["page", "excerpt"] = Field(
        description="Whether the page itself was read, or only what a search showed of it."
    )


class WhyCareer(BaseModel):
    """A director's (or a series creator's) other works, as TMDB lists them."""

    tmdb_id: int = Field(description="TMDB's id of the person: their page's address.")
    name: str = Field(description="Their name.")
    role: Literal["director", "creator"] = Field(description="What they were to the work.")
    works: list[CareerWork] = Field(
        default_factory=list, description="Their most noted other works, the latest first."
    )
    works_total: int = Field(default=0, description="Every other work they directed or created.")


class WhyAnswer(BaseModel):
    """Why a work may be worth the person's time (owner request 2026-12-05: compiled, never a
    paraphrase of the synopsis)."""

    brief: str = Field(description="Why it is worth watching, beyond its synopsis.")
    reception: list[WhyCited] = Field(
        default_factory=list, description="What critics and viewers say of it, cited."
    )
    anecdotes: list[WhyCited] = Field(
        default_factory=list, description="Anecdotes of its making, cited."
    )
    career: str = Field(default="", description="Its director's career, written from the facts.")
    careers: list[WhyCareer] = Field(
        default_factory=list, description="Its directors' other works, from TMDB."
    )
    tips: list[str] = Field(default_factory=list, description="How to make the most of it.")
    sources: list[WhySource] = Field(
        default_factory=list, description="The pages the brief cites, by number."
    )
    research: Literal["used", "empty", "unavailable", "disabled"] | None = Field(
        default=None, description="What became of the research of the specialised sites."
    )


class WhyResponse(_Costed):
    """Why watch it, and what it cost."""

    answer: WhyAnswer = Field(description="The brief.")


class TranslationAnswer(BaseModel):
    """A synopsis or a description in the reader's language."""

    text: str = Field(description="The translation.")
    source_language: str = Field(description="ISO 639-1 code of the language it was written in.")


class TranslationResponse(_Costed):
    """A translation, and what it cost."""

    answer: TranslationAnswer = Field(description="The translation.")


__all__ = [
    "CinemaSearchFilters",
    "SearchAnswer",
    "SearchChannel",
    "SearchRequest",
    "SearchResponse",
    "TonightAnswer",
    "TonightBroadcastPick",
    "TonightFilmPick",
    "TonightRequest",
    "TonightResponse",
    "TranslationAnswer",
    "TranslationResponse",
    "TvSearchFilters",
    "WhyAnswer",
    "WhyResponse",
    "WorkRequest",
]
