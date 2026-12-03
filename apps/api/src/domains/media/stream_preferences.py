"""Typed Stream choices; provider genre membership is checked from a detached reference."""

from collections.abc import Mapping

from pydantic import BaseModel, Field, ValidationInfo, field_validator

from src.core.constants import MEDIA_FAVORITE_CINEMA_GENRES_MAX
from src.core.exceptions import raise_invalid_input
from src.domains.media.stream_models import StreamView
from src.domains.media.stream_platforms import PlatformKey
from src.domains.media.works import TMDBId, WorkKind


class StreamPreferenceValues(BaseModel):
    """Published defaults and limits shared by the settings page and Media surfaces."""

    stream_view: StreamView = Field(default="all", description="Default Stream selection.")
    stream_kind: WorkKind | None = Field(default=None, description="Default type; null means both.")
    favorite_stream_platforms: list[PlatformKey] = Field(
        default_factory=list, description="Preferred brands, never inferred subscriptions."
    )
    favorite_stream_movie_genres: list[int] = Field(
        default_factory=list, description="Preferred genres in TMDB's movie namespace."
    )
    favorite_stream_tv_genres: list[int] = Field(
        default_factory=list, description="Preferred genres in TMDB's TV namespace."
    )
    favorite_stream_genres_max: int = Field(
        default=MEDIA_FAVORITE_CINEMA_GENRES_MAX, description="Enforced bound per genre list."
    )
    favorite_stream_platforms_max: int = Field(
        default=len(PlatformKey), description="Enforced preferred-brand bound."
    )


class StreamPreferenceChanges(BaseModel):
    """Absent means retained; a null kind explicitly returns to both types."""

    stream_view: StreamView | None = Field(default=None, description="Default view; null keeps it.")
    stream_kind: WorkKind | None = Field(
        default=None, description="Default type; explicit null selects both."
    )
    favorite_stream_platforms: list[PlatformKey] | None = Field(
        default=None,
        max_length=len(PlatformKey),
        description="Preferred brands in order; null keeps them.",
    )
    favorite_stream_movie_genres: list[TMDBId] | None = Field(
        default=None,
        max_length=MEDIA_FAVORITE_CINEMA_GENRES_MAX,
        description="Movie genre IDs; null keeps them.",
    )
    favorite_stream_tv_genres: list[TMDBId] | None = Field(
        default=None,
        max_length=MEDIA_FAVORITE_CINEMA_GENRES_MAX,
        description="TV genre IDs; null keeps them.",
    )

    @field_validator("favorite_stream_movie_genres", "favorite_stream_tv_genres")
    @classmethod
    def _genres_once(cls, values: list[int] | None, info: ValidationInfo) -> list[int] | None:
        """Retain the person's ordering while dropping duplicate identifiers."""
        return None if values is None else list(dict.fromkeys(values))

    @field_validator("favorite_stream_platforms")
    @classmethod
    def _platforms_once(
        cls, values: list[PlatformKey] | None, info: ValidationInfo
    ) -> list[PlatformKey] | None:
        """A platform is a declared brand, once in the person's order."""
        return None if values is None else list(dict.fromkeys(values))


def stream_genre_choices(change: StreamPreferenceChanges) -> dict[WorkKind, list[int] | None]:
    """Associate each stored preference with the provider namespace that validates it."""
    return {"movie": change.favorite_stream_movie_genres, "tv": change.favorite_stream_tv_genres}


def validate_stream_genres(
    change: StreamPreferenceChanges,
    known: Mapping[WorkKind, frozenset[int]],
) -> None:
    """Refuse unverified or wrong-namespace choices before the atomic preference write.

    References are fetched before opening the write session. Empty lists need no provider.
    """
    for kind, requested in stream_genre_choices(change).items():
        if requested and not set(requested).issubset(known.get(kind, frozenset())):
            raise_invalid_input(
                "Stream genres must belong to their provider namespace",
                field=f"favorite_stream_{kind}_genres",
            )
