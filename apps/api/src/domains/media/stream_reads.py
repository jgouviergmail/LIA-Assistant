"""Honest API-neutral read states and stable pagination over retained generations."""

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from src.core.config import settings
from src.core.constants import MEDIA_CINEMA_GEMS_MIN_RATING, MEDIA_CINEMA_GEMS_MIN_VOTES
from src.core.i18n_types import Language
from src.domains.media.countries import require_country
from src.domains.media.stream_cache import OriginSnapshot
from src.domains.media.stream_catalogue import (
    CATALOGUE_GENERATION,
    PlatformCatalogue,
    PlatformWindow,
)
from src.domains.media.stream_models import StreamQuery, StreamSnapshot, StreamWork
from src.domains.media.stream_platforms import PlatformOffer, admitted_platforms
from src.domains.media.stream_selection import select_stream


class StreamItem(BaseModel):
    """The server's exact admission predicate supplies every card's merged badges."""

    model_config = ConfigDict(frozen=True)
    work: StreamWork = Field(description="Source facts and regional offers.")
    platforms: tuple[PlatformOffer, ...] = Field(description="Exact brand/provider/mode admission.")


class StreamRules(BaseModel):
    """What each selection applies, published so that a screen states it exactly (ADR-184)."""

    model_config = ConfigDict(frozen=True)
    recent_months: int = Field(gt=0, description="Calendar months the recent selection covers.")
    best_min_votes: int = Field(ge=0, description="Votes a rating needs to rank among the best.")
    gems_min_rating: float = Field(ge=0, le=10, description="Rating a gem reaches at least.")
    gems_min_votes: int = Field(ge=0, description="Votes a gem's rating needs.")


def stream_rules() -> StreamRules:
    """The selections' thresholds as the code enforces them now, never restated by a screen."""
    return StreamRules(
        recent_months=settings.media_stream_recent_months,
        best_min_votes=settings.media_stream_min_votes,
        gems_min_rating=MEDIA_CINEMA_GEMS_MIN_RATING,
        gems_min_votes=MEDIA_CINEMA_GEMS_MIN_VOTES,
    )


class StreamPage(BaseModel):
    """Counts describe this whole filtered selection, not the worldwide source catalogue."""

    model_config = ConfigDict(frozen=True)
    generation: str = Field(description="Frozen catalogue generation.")
    origin_revision: str | None = Field(
        default=None, description="Frozen optional origin revision."
    )
    country: str = Field(description="Source region.")
    language: Language = Field(description="Source language.")
    published_at: AwareDatetime = Field(
        description="Publication instant; not a new source reading."
    )
    fresh_until: AwareDatetime | None = Field(description="Minimum original dependency deadline.")
    freshness: Literal["fresh", "stale"] = Field(description="Evaluated against server_now.")
    items: tuple[StreamItem, ...] = Field(description="One stable page.")
    offset: int = Field(ge=0, description="Offset in this filtered generation.")
    limit: int = Field(gt=0, description="Requested page bound.")
    total: int = Field(ge=0, description="Exact total in this selection.")
    origin_unread: int = Field(ge=0, description="Works whose requested origin was unknown.")
    failed_sources: tuple[str, ...] = Field(
        description="Explicit unavailable or unreadable sources."
    )
    catalogue_exhaustive: bool = Field(
        default=False,
        description=(
            "Whether the page is the source's own listing of one platform, total included; "
            "a selection is always a bounded reading."
        ),
    )
    set_aside: int = Field(
        default=0,
        ge=0,
        description="Listed works left out of this page: their offers did not confirm it.",
    )
    catalogue_cut: bool = Field(
        default=False,
        description="The source lists more of this platform than `total`, which a page can reach.",
    )
    rules: StreamRules = Field(
        default_factory=stream_rules, description="The thresholds each selection applies."
    )


class StreamRead(BaseModel):
    """Admission and freshness are separate, allowing dated content beside a refusal."""

    model_config = ConfigDict(frozen=True)
    status: Literal["ready", "preparing", "deferred", "unavailable"] = Field(
        description="Current read/preparation state."
    )
    reason: str | None = Field(default=None, description="Bounded code translated by the surface.")
    page: StreamPage | None = Field(
        default=None, description="Retained dated or fresh page, if any."
    )
    origin_generation: str | None = Field(
        default=None, description="Generation whose origin lookup needs an explicit retry."
    )
    platform_window: str | None = Field(
        default=None,
        description="Platform catalogue window this read names: what an explicit gesture reads again.",
    )
    server_now: AwareDatetime = Field(description="Server reference for browser monotonic ageing.")
    retry_after_seconds: float | None = Field(
        default=None, ge=0, description="Next allowed poll; no completion promise."
    )
    poll_max_seconds: int = Field(
        default_factory=lambda: settings.media_stream_poll_max_seconds,
        description="Visible polling budget per explicit gesture.",
    )


def catalogue_page(
    catalogue: PlatformCatalogue, window: PlatformWindow, *, now: datetime
) -> StreamPage:
    """A platform's own catalogue window as a page: the same shape, the source's total.

    Args:
        catalogue: What the window held when it was read.
        window: The window asked for.
        now: The instant freshness is judged at.

    Returns:
        The page, under the listing's own name where a selection names its generation.
    """
    return StreamPage(
        generation=CATALOGUE_GENERATION,
        country=window.country,
        language=window.language,
        published_at=catalogue.observed_at,
        fresh_until=catalogue.expires_at,
        freshness="fresh" if catalogue.is_fresh(now) else "stale",
        items=tuple(
            StreamItem(work=work, platforms=admitted_platforms(work.ref, work.availability))
            for work in catalogue.works
            if work.availability is not None
        ),
        offset=window.offset,
        limit=window.limit,
        total=catalogue.total,
        origin_unread=0,
        failed_sources=catalogue.failed_sources,
        catalogue_exhaustive=True,
        set_aside=catalogue.set_aside,
        catalogue_cut=catalogue.cut,
    )


def stream_page(
    snapshot: StreamSnapshot,
    query: StreamQuery,
    *,
    origins: OriginSnapshot | None,
    now: datetime,
    offset: int,
    limit: int,
) -> StreamPage:
    """Filter before paging, with a calendar anchored to the generation across midnight."""
    projected = snapshot
    if origins is not None:
        facts = {fact.ref: fact.countries for fact in origins.facts}
        projected = snapshot.model_copy(
            update={
                "works": tuple(
                    work.model_copy(
                        update={"origin_countries": facts.get(work.ref, work.origin_countries)}
                    )
                    for work in snapshot.works
                )
            }
        )
    today = snapshot.published_at.astimezone(ZoneInfo(require_country(query.country).zone)).date()
    selection = select_stream(query, projected, today=today)
    items = tuple(
        StreamItem(work=work, platforms=admitted_platforms(work.ref, work.availability))
        for work in selection.works[offset : offset + limit]
        if work.availability is not None
    )
    return StreamPage(
        generation=snapshot.generation,
        origin_revision=origins.revision if origins else None,
        country=snapshot.country,
        language=snapshot.language,
        published_at=snapshot.published_at,
        fresh_until=snapshot.fresh_until,
        freshness="fresh" if snapshot.is_fresh(now) else "stale",
        items=items,
        offset=offset,
        limit=limit,
        total=selection.total,
        origin_unread=selection.origin_unread,
        failed_sources=snapshot.failed_sources,
    )
