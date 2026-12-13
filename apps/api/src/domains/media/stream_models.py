"""Immutable Stream facts, source deadlines and query vocabulary.

Cache retention is not observation freshness. Successful empty observations carry
the same deadlines as populated ones; a provider failure cannot construct one.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final, Literal, get_args

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from src.core.constants import (
    MEDIA_CINEMA_OVERVIEW_MAX_CHARS,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TMDB_LIST_TTL_SECONDS,
)
from src.core.i18n_types import Language
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.countries import country as media_country
from src.domains.media.stream_platforms import Monetization, PlatformKey
from src.domains.media.works import TMDBId, WorkKind, WorkRef, WorkSnapshot

type StreamView = Literal["all", "recent", "best_rated", "gems"]

#: What each view selects, as `stream_selection._ranked` applies it — told to every
#: model choosing a view (the tools' schemas, the plain-words search): a code a
#: model cannot read the meaning of is chosen blind (ADR-184 amendment 2026-12-13).
STREAM_VIEW_MEANINGS: Final[dict[StreamView, str]] = {
    "all": "every title, the most popular first",
    "recent": "recent releases only, the most popular first",
    "best_rated": "the best rated among titles with enough votes",
    "gems": "well rated but less seen",
}


def stream_views_line() -> str:
    """Each Stream view and its meaning, in declared order (``code: meaning; …``).

    Walks the type, never the table: a view added without its meaning fails the
    import of every manifest reading this line.
    """
    return "; ".join(
        f"{view}: {STREAM_VIEW_MEANINGS[view]}" for view in get_args(StreamView.__value__)
    )


class Observation(BaseModel):
    """An immutable successful reading; copying it never extends its expiry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    observed_at: AwareDatetime = Field(description="Start of the successful HTTP attempt, in UTC.")
    expires_at: AwareDatetime = Field(description="Exclusive deadline of this observation.")

    @field_validator("observed_at", "expires_at")
    @classmethod
    def _utc(cls, value: datetime, info: ValidationInfo) -> datetime:
        """Keep every observed instant in UTC while preserving its absolute value."""
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def _bounded_deadline(self) -> Observation:
        """Reject inverted or extended cache envelopes at their read boundary."""
        lifetime = (self.expires_at - self.observed_at).total_seconds()
        if not 0 < lifetime <= MEDIA_TMDB_LIST_TTL_SECONDS:
            raise ValueError("Observation deadline is outside its permitted freshness window")
        return self

    def is_fresh(self, now: datetime) -> bool:
        """Return freshness at an aware instant; a future observation is never fresh."""
        return self.observed_at <= now < self.expires_at


class _Regional(BaseModel):
    """One validated regional boundary shared by queries and cached facts."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    country: str = Field(min_length=2, max_length=2, description="Declared Media country code.")

    @field_validator("country")
    @classmethod
    def _declared_country(cls, value: str, info: ValidationInfo) -> str:
        """Normalize a declared region, never silently replace an unknown one."""
        declared = media_country(value)
        if declared is None:
            raise ValueError("Unsupported Media country")
        return declared.code


class WatchOffer(BaseModel):
    """The provider's exact offer, independent of LIA's selected brands."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: TMDBId = Field(description="Provider ID within the observed region.")
    monetization: Monetization = Field(description="Source-declared access mode.")
    provider_name: str | None = Field(
        default=None, description="Provider display name, if supplied."
    )
    logo_path: str | None = Field(
        default=None, description="Validated provider logo path, if supplied."
    )


class Availability(Observation, _Regional):
    """All successful regional offers, including a verified empty tuple."""

    ref: WorkRef = Field(description="Typed work for which the source was read.")
    offers: tuple[WatchOffer, ...] = Field(default=(), description="Exact regional offers.")
    url: str | None = Field(
        default=None, description="Validated regional TMDB watch page, not a play link."
    )


class GenreRef(WorkRef):
    """A genre number belongs to its movie/tv namespace too."""


class StreamWork(WorkSnapshot):
    """Facts used for deterministic selection and display; absent is never fabricated zero."""

    original_language: str | None = Field(default=None, description="Source's ISO language code.")
    overview: str | None = Field(
        default=None,
        max_length=MEDIA_CINEMA_OVERVIEW_MAX_CHARS,
        description="Source synopsis, if supplied.",
    )
    overview_language: str | None = Field(
        default=None, description="Language of the supplied synopsis."
    )
    backdrop_path: str | None = Field(default=None, description="Validated TMDB backdrop path.")
    genre_ids: tuple[TMDBId, ...] = Field(
        default=(), description="Genres in this work's namespace."
    )
    origin_countries: tuple[str, ...] | None = Field(
        default=None,
        description="Actual origin countries; None means unread, empty means no fact supplied.",
    )
    vote_average: float | None = Field(
        default=None,
        strict=True,
        ge=0,
        le=10,
        allow_inf_nan=False,
        description="Source rating, absent before a first vote.",
    )
    vote_count: int | None = Field(
        default=None,
        strict=True,
        ge=0,
        le=MEDIA_TMDB_ID_MAX,
        description="Number of source votes, absent when unknown.",
    )
    popularity: float | None = Field(
        default=None,
        strict=True,
        ge=0,
        allow_inf_nan=False,
        description="Source popularity, compared within its kind only.",
    )
    availability: Availability | None = Field(
        default=None, description="Verified regional offers, if read."
    )
    supplemental: bool = Field(
        default=False, description="Discovered in the sparse-platform supplement."
    )

    @model_validator(mode="after")
    def _same_identity(self) -> StreamWork:
        """Never attach one namespace's observation to another work."""
        if self.availability is not None and self.availability.ref != self.ref:
            raise ValueError("Availability identity does not match the work")
        return self


class StreamQuery(_Regional):
    """Explicit selection parameters, independent of the interface's language."""

    language: Language = Field(description="Resolved interface language.")
    view: StreamView = Field(default="all", description="Deterministic selection view.")
    kind: WorkKind | None = Field(default=None, description="One type, or both when omitted.")
    platform: PlatformKey | None = Field(
        default=None, description="Selected brand, or every brand."
    )
    genres: tuple[GenreRef, ...] = Field(
        default=(), description="Selected typed genres, matched by union."
    )
    origin: CinemaOrigin | None = Field(
        default=None, description="Declared origin filter, if requested."
    )


class StreamSnapshot(_Regional):
    """One immutable generation, with negative and discovery dependencies retained."""

    generation: str = Field(
        min_length=1, max_length=128, description="Epoch and monotonic generation."
    )
    language: Language = Field(description="Language of this generation's facts.")
    coverage: Literal["supported", "unsupported", "unavailable"] = Field(
        default="supported", description="Whether the source declares this region covered."
    )
    published_at: AwareDatetime = Field(
        description="Publication time; never renews observation expiry."
    )
    works: tuple[StreamWork, ...] = Field(
        default=(), description="Typed and verified selected works."
    )
    dependencies: tuple[Observation, ...] = Field(
        default=(), description="Discovery and negative offer observations."
    )
    failed_sources: tuple[str, ...] = Field(
        default=(), description="Bounded source codes whose readings failed."
    )

    @model_validator(mode="after")
    def _consistent_works(self) -> StreamSnapshot:
        """Reject corrupt cache generations instead of mixing identities or regions."""
        identities = {work.ref for work in self.works}
        if len(identities) != len(self.works):
            raise ValueError("Duplicate work in generation")
        if any(
            work.availability is not None and work.availability.country != self.country
            for work in self.works
        ):
            raise ValueError("Work availability belongs to another region")
        return self

    def observations(self) -> tuple[Observation, ...]:
        """Read every freshness dependency, including successful negative lookups."""
        return self.dependencies + tuple(
            work.availability for work in self.works if work.availability is not None
        )

    @property
    def fresh_until(self) -> datetime | None:
        """Return the oldest dependency's deadline, never the publication time."""
        return min((item.expires_at for item in self.observations()), default=None)

    def is_fresh(self, now: datetime) -> bool:
        """An unobserved, future or expired generation makes no freshness claim."""
        observed = self.observations()
        return bool(observed) and all(item.is_fresh(now) for item in observed)


class StreamSelection(BaseModel):
    """An exact filtered subset; an unread origin is explicitly counted."""

    model_config = ConfigDict(frozen=True)

    works: tuple[StreamWork, ...] = Field(description="Filtered works in deterministic order.")
    origin_unread: int = Field(
        default=0, ge=0, description="Items excluded because their origin is unknown."
    )

    @property
    def total(self) -> int:
        """Count this complete subset, not the provider's worldwide catalogue."""
        return len(self.works)
