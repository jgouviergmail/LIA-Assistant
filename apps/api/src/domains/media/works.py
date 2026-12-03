"""Typed catalogue identities shared by Stream, lists and the assistant.

A provider number is unique within its media kind only. Legacy cinema APIs keep
their film-only shapes; their adapters construct this identity explicitly.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import MEDIA_CINEMA_TEXT_MAX_CHARS, MEDIA_TMDB_ID_MAX

type WorkKind = Literal["movie", "tv"]
type WatchlistScope = Literal["cinema", "stream"]
type TMDBId = Annotated[int, Field(strict=True, gt=0, le=MEDIA_TMDB_ID_MAX)]


class WorkRef(BaseModel):
    """The provider namespace and positive database-safe identifier of one work."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: WorkKind = Field(description="TMDB namespace: movie or tv.")
    tmdb_id: TMDBId = Field(description="Positive TMDB identifier within this namespace.")

    @property
    def key(self) -> str:
        """Return the stable cross-surface key without merging distinct namespaces."""
        return f"{self.kind}:{self.tmdb_id}"


class WorkSnapshot(BaseModel):
    """Small server-authored record kept when a person saves a film or series."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ref: WorkRef = Field(description="Typed identity of the work.")
    title: str = Field(
        min_length=1,
        max_length=MEDIA_CINEMA_TEXT_MAX_CHARS,
        description="Title supplied by the catalogue, never translated by a model.",
    )
    original_title: str | None = Field(
        default=None,
        max_length=MEDIA_CINEMA_TEXT_MAX_CHARS,
        description="Original title when supplied.",
    )
    release_date: date | None = Field(default=None, description="First release or first air date.")
    poster_path: str | None = Field(
        default=None, description="Validated TMDB poster path, if known."
    )
