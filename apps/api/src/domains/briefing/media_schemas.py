"""The Media card's payload (Media, lot I): tonight on the person's screens.

A module of its own, as the weather page's, so the briefing's shared schemas stay under their
size: ``schemas.py`` re-exports both models and carries ``MediaData`` in the section union.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import MEDIA_TONIGHT_BROADCASTS, MEDIA_TONIGHT_KEPT_SHOWN
from src.domains.media.schemas import (
    CinemaFilmResponse,
    CinemaPickState,
    GuideState,
    KeptState,
    TonightPool,
    TvAiringResponse,
    TvBroadcastResponse,
    TvChannelResponse,
)
from src.domains.media.stream_tonight import StreamTonight


class MediaTonightPick(BaseModel):
    """One of tonight's broadcasts, as the Media card shows it (the section's own pick)."""

    model_config = ConfigDict(frozen=True)

    broadcast: TvBroadcastResponse = Field(..., description="The broadcast, as the guide shows it.")
    channel: TvChannelResponse = Field(..., description="The channel airing it.")


class MediaData(BaseModel):
    """Tonight on the person's screens (Media, lot I).

    The section's picks (``domains/media/tonight.py``) shown as they are, the cinema's
    best-rated film, and the films of the person's list airing in the guide's evening; each
    source says why it has nothing (ADR-292). Hours are on the guide's clock (``zone``).
    """

    model_config = ConfigDict(frozen=True)
    stream: StreamTonight = Field(
        default_factory=StreamTonight, description="Cached Stream picks; never starts preparation."
    )

    country: str = Field(
        ..., description="The guide's country: the person's choice, else their language's."
    )
    zone: str = Field(..., description="The guide's IANA zone: its hours are on this clock.")
    day: date | None = Field(
        default=None, description="Tonight's TV day; None until the guide is read."
    )
    guide_state: GuideState = Field(..., description="Why the guide shows what it shows.")
    pool: TonightPool | None = Field(
        default=None,
        description="Where the broadcasts come from: the person's channels, or the main ones.",
    )
    broadcasts: list[MediaTonightPick] = Field(
        default_factory=list,
        max_length=MEDIA_TONIGHT_BROADCASTS,
        description="Tonight's prime-time picks, best first.",
    )
    cinema_state: CinemaPickState = Field(
        ..., description="Whether the cinema was read and had a film to offer."
    )
    film: CinemaFilmResponse | None = Field(
        default=None, description="The best-rated film showing, when the cinema said one."
    )
    kept_state: KeptState = Field(..., description="Why the kept films show what they show.")
    kept: list[TvAiringResponse] = Field(
        default_factory=list,
        max_length=MEDIA_TONIGHT_KEPT_SHOWN,
        description="The first airings tonight of the films the person keeps, in start order.",
    )
    kept_found: int = Field(
        default=0,
        ge=0,
        description="How many airings of kept films tonight the read found (the cut is stated).",
    )
    kept_exact: bool = Field(
        default=True,
        description="Whether kept_found is all of them; else it is « at least » (ADR-185).",
    )


__all__ = ["MediaData", "MediaTonightPick"]
