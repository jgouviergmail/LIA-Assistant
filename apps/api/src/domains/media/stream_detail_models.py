"""Compact detail facts shared by Stream's API, cards and model projections."""

from pydantic import BaseModel, ConfigDict, Field

from src.domains.media.cinema import Person, Trailer
from src.domains.media.stream_models import StreamWork


class WorkDetail(BaseModel):
    """Only source-backed facts; whole-work and episode durations remain distinct."""

    model_config = ConfigDict(frozen=True)
    work: StreamWork = Field(description="Typed work and source-language synopsis.")
    genres: tuple[str, ...] = Field(default=(), description="Localized genre names.")
    tagline: str | None = Field(default=None, description="Source tagline.")
    certification: str | None = Field(
        default=None, description="Requested region's classification only."
    )
    cast: tuple[Person, ...] = Field(default=(), description="Bounded principal cast.")
    directors: tuple[Person, ...] = Field(default=(), description="Movie directors, when known.")
    producers: tuple[Person, ...] = Field(default=(), description="Source producers, when known.")
    creators: tuple[Person, ...] = Field(default=(), description="Series creators, when known.")
    trailer: Trailer | None = Field(default=None, description="Official YouTube trailer or teaser.")
    runtime_minutes: int | None = Field(
        default=None, description="Movie duration, never a series estimate."
    )
    episode_runtime_minutes: int | None = Field(
        default=None, description="Series' declared typical episode duration."
    )
    last_episode_runtime_minutes: int | None = Field(
        default=None, description="Last episode's own duration, separate from a typical one."
    )
    seasons: int | None = Field(default=None, description="Source season count.")
    episodes: int | None = Field(default=None, description="Source episode count.")
    availability_unavailable: bool = Field(
        default=False, description="Regional offers could not be verified on this reading."
    )
