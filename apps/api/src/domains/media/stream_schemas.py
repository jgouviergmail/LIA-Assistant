"""Additive Stream HTTP models, sharing the immutable facts and their source deadlines."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from src.core.config import settings
from src.core.constants import (
    MEDIA_CINEMA_OFFSET_MAX,
    MEDIA_CINEMA_PAGE_DEFAULT,
    MEDIA_CINEMA_PAGE_MAX,
    MEDIA_FAVORITE_CINEMA_GENRES_MAX,
    MEDIA_FILM_SEARCH_MAX_CHARS,
    MEDIA_STREAM_SEARCH_MAX,
    MEDIA_TMDB_ID_MAX,
    MEDIA_WATCHLIST_MAX,
    MEDIA_WATCHLIST_PAGE_MAX,
)
from src.domains.media.cinema import Person
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.countries import require_country
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_jobs import BuildState
from src.domains.media.stream_models import StreamView, StreamWork
from src.domains.media.stream_platforms import PlatformKey, PlatformOffer
from src.domains.media.stream_reads import StreamItem, StreamPage, StreamRead
from src.domains.media.stream_search import StreamSearchResult
from src.domains.media.works import WatchlistScope, WorkKind, WorkRef, WorkSnapshot


class NoQuery(BaseModel):
    """No query parameter is accepted by a parameterless new route."""

    model_config = ConfigDict(extra="forbid")


class RegionQuery(NoQuery):
    """Unknown parameters and regions are refused rather than silently ignored."""

    country: str | None = Field(
        default=None, description="Declared region; absent follows preferences."
    )

    @field_validator("country")
    @classmethod
    def _country(cls, value: str | None, info: ValidationInfo) -> str | None:
        return require_country(value).code if value is not None else None


class StreamPageQuery(RegionQuery):
    """Explicit all overrides a saved type; an omitted type follows the saved choice."""

    view: StreamView | None = Field(default=None, description="View; absent follows preferences.")
    kind: Literal["all", "movie", "tv"] | None = Field(default=None, description="Requested type.")
    platform: PlatformKey | None = Field(default=None, description="One declared brand.")
    genres: list[str] = Field(
        default_factory=list,
        max_length=2 * MEDIA_FAVORITE_CINEMA_GENRES_MAX,
        description="Repeated typed genre references, e.g. movie:28 or tv:10765.",
    )
    origin: CinemaOrigin | None = Field(default=None, description="Actual origin filter.")
    generation: str | None = Field(
        default=None, min_length=1, max_length=128, description="Frozen generation."
    )
    origin_revision: str | None = Field(
        default=None, min_length=1, max_length=128, description="Frozen origin revision."
    )
    offset: int = Field(
        default=0, ge=0, le=MEDIA_CINEMA_OFFSET_MAX, description="Offset within the selection."
    )
    limit: int = Field(
        default=MEDIA_CINEMA_PAGE_DEFAULT, ge=1, le=MEDIA_CINEMA_PAGE_MAX, description="Page bound."
    )

    @field_validator("genres")
    @classmethod
    def _genres(cls, values: list[str], info: ValidationInfo) -> list[str]:
        for value in values:
            kind, _, identifier = value.partition(":")
            if (
                kind not in ("movie", "tv")
                or not identifier.isascii()
                or not identifier.isdecimal()
                or len(identifier) > len(str(MEDIA_TMDB_ID_MAX))
                or not 1 <= int(identifier) <= MEDIA_TMDB_ID_MAX
            ):
                raise ValueError("Invalid typed genre reference")
        return list(dict.fromkeys(values))


class StreamRefreshRequest(RegionQuery):
    """An explicit new gesture, optionally for a retained generation's origin evidence."""

    generation: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description="Origin generation, or catalogue when absent.",
    )
    window: str | None = Field(
        default=None,
        pattern=r"^[0-9a-f]{64}$",
        description="Platform catalogue window to read again, as its read named it.",
    )

    @model_validator(mode="after")
    def _one_target(self) -> Self:
        """A gesture reads ONE thing again: an origin generation or a platform window."""
        if self.generation is not None and self.window is not None:
            raise ValueError("A refresh names a generation or a window, never both")
        return self


class StreamSearchQuery(RegionQuery):
    """The same title gesture and frozen inputs must be retained for every poll."""

    request_id: UUID = Field(description="Caller-generated UUID for one explicit search.")
    q: str = Field(
        min_length=1, max_length=MEDIA_FILM_SEARCH_MAX_CHARS, description="Title to look up."
    )
    kind: WorkKind | None = Field(default=None, description="Namespace, or both.")
    limit: int = Field(
        default=MEDIA_STREAM_SEARCH_MAX,
        ge=1,
        le=MEDIA_STREAM_SEARCH_MAX,
        description="Offer verification bound.",
    )

    @field_validator("q")
    @classmethod
    def _text(cls, value: str, info: ValidationInfo) -> str:
        if not value.strip():
            raise ValueError("A title is required")
        return value.strip()


class WorklistScopeQuery(NoQuery):
    """The retained list to read; Cinema and Stream never infer membership from kind."""

    scope: WatchlistScope = Field(default="stream", description="Independent retained list.")


class WorklistQuery(WorklistScopeQuery):
    """A stable page of the account's own records."""

    model_config = ConfigDict(extra="forbid")
    kind: WorkKind | None = Field(default=None, description="Optional namespace filter.")
    offset: int = Field(
        default=0, ge=0, le=MEDIA_WATCHLIST_MAX, description="Offset in the filtered record."
    )
    limit: int = Field(
        default=MEDIA_WATCHLIST_PAGE_MAX,
        ge=1,
        le=MEDIA_WATCHLIST_PAGE_MAX,
        description="Page bound.",
    )


class ProviderLogo(BaseModel):
    """A source-declared provider image through the existing image proxy."""

    provider_id: int = Field(description="Source provider identity.")
    logo_url: str | None = Field(description="Relative API image path, if known.")


class StreamWorkResponse(StreamWork):
    """Source facts with safe image paths and the server's admission decision."""

    poster_url: str | None = Field(description="Relative poster image path.")
    backdrop_url: str | None = Field(description="Relative backdrop image path.")
    provider_logos: tuple[ProviderLogo, ...] = Field(description="Logos for observed providers.")
    platforms: tuple[PlatformOffer, ...] = Field(
        description="Exact brand membership, never inferred in the client."
    )


class StreamItemResponse(StreamItem):
    """One card's public projection."""

    work: StreamWorkResponse = Field(description="Source-backed card facts and safe images.")


class StreamPageResponse(StreamPage):
    """A frozen selection's exact counts and image projections."""

    items: tuple[StreamItemResponse, ...] = Field(description="Bounded stable page of cards.")


class StreamReadResponse(StreamRead):
    """Preparation and freshness remain separate on the wire."""

    page: StreamPageResponse | None = Field(
        default=None, description="Dated or fresh page, if retained."
    )


class StreamPersonResponse(Person):
    """Credits keep their source facts beside a proxied portrait."""

    photo_url: str | None = Field(description="Relative API portrait image path.")


class StreamDetailResponse(WorkDetail):
    """Metadata and availability keep independent source semantics."""

    work: StreamWorkResponse = Field(
        description="Work with original offer deadline and image paths."
    )
    cast: tuple[StreamPersonResponse, ...] = Field(description="Principal cast.")
    directors: tuple[StreamPersonResponse, ...] = Field(description="Directors.")
    producers: tuple[StreamPersonResponse, ...] = Field(description="Producers.")
    creators: tuple[StreamPersonResponse, ...] = Field(description="Creators.")
    server_now: AwareDatetime = Field(description="Reference for monotonic browser ageing.")


class StreamSearchResultResponse(StreamSearchResult):
    """Matches may have no verified offers; source failures remain in their own fields."""

    works: tuple[StreamWorkResponse, ...] = Field(description="Bounded source matches.")


class StreamSearchResponse(BaseModel):
    """One owner-scoped title gesture and its bounded browser waiting policy."""

    state: BuildState | None = Field(
        default=None, description="Job state, absent if the authority could not be read."
    )
    reason: Literal["authority_unavailable"] | None = Field(
        default=None, description="A failed state read, never an empty result."
    )
    result: StreamSearchResultResponse | None = Field(
        default=None, description="Completed or partial reading."
    )
    server_now: AwareDatetime = Field(description="Reference for ageing, never a new observation.")
    retry_after_seconds: float | None = Field(default=None, description="Next allowed poll.")
    poll_max_seconds: int = Field(
        default_factory=lambda: settings.media_stream_poll_max_seconds,
        description="Visible polling budget.",
    )


class StreamRefreshResponse(BaseModel):
    """Queue admission, without promising when a provider will answer."""

    state: BuildState | None = Field(
        default=None, description="Global authority's explicit admission outcome, if known."
    )
    reason: Literal["authority_unavailable"] | None = Field(
        default=None, description="Admission was unavailable; no work is claimed."
    )
    server_now: AwareDatetime = Field(description="Server reference instant.")


class WorklistItemResponse(WorkSnapshot):
    """A retained server snapshot, readable without a provider."""

    poster_url: str | None = Field(description="Proxied poster path.")
    added_at: datetime = Field(description="Original saving instant.")


class WorklistResponse(BaseModel):
    """One filtered page and its exact total within the requested list."""

    items: list[WorklistItemResponse] = Field(description="Saved works in stable order.")
    total: int = Field(description="Exact total matching the filter, not quota consumption.")
    offset: int = Field(description="Page offset.")
    limit: int = Field(description="Page bound.")


class WorklistOfferResponse(BaseModel):
    """Where one kept work can be watched in the region, or why that is not said."""

    ref: WorkRef = Field(description="The kept work.")
    state: Literal["known", "pending", "unknown"] = Field(
        description="known: read; pending: ask again; unknown: the source refused."
    )
    platforms: tuple[PlatformOffer, ...] = Field(
        description="The declared brands offering it, exact; empty when none or not known."
    )
    provider_logos: tuple[ProviderLogo, ...] = Field(
        description="Logos of the admitted providers, through the image proxy."
    )
    observed_at: AwareDatetime | None = Field(
        default=None, description="When the offers were observed, when known."
    )


class WorklistOffersResponse(BaseModel):
    """The regional offers of the whole list, read within one request's bound."""

    country: str = Field(description="The region read, never substituted.")
    items: list[WorklistOfferResponse] = Field(description="One entry per kept work.")
    pending: int = Field(ge=0, description="Works not read by this request: ask again.")


class WorklistOffersQuery(RegionQuery):
    """The list whose offers are read, in a declared region."""

    scope: WatchlistScope = Field(default="stream", description="Independent retained list.")


class WorklistIdsResponse(BaseModel):
    """Whole-list membership and quota consumption for that list's browser writer."""

    refs: list[WorkRef] = Field(description="Every saved typed identity, newest first.")
    total: int = Field(description="Exact quota consumption of the requested list.")
    maximum: int = Field(default=MEDIA_WATCHLIST_MAX, description="Maximum works in this list.")
