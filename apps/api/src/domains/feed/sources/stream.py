"""The feed's Stream (ADR-422): the works newly on the person's platforms, in their genres.

Read in the regional catalogue Media keeps (``stream_cache.read_snapshot``: retained facts only,
no provider asked) through Media's own selection (``stream_candidates``,
view ``recent``: the person's genres in each type's namespace, an admitted offer on a favourite
platform), kept to the works first released during the window (owner decision 2026-12-14: the
TMDB release date). An update asks Media for the catalogue as the Stream page's first read does
(``prepare_catalogue``: absent or stale, it is scheduled — the first of the two pages visited
prepares it); a catalogue still absent says it is being prepared while its build is queued or
running, and is unavailable otherwise, never read as « nothing new ». A work is keyed by its
type and TMDB id. Offered while the instance offers Media; a card opens Media.
"""

from __future__ import annotations

from typing import ClassVar

from pydantic import JsonValue
from redis.exceptions import RedisError

from src.core.local_day import local_today
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.feed.constants import FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedIllustration, FeedTarget
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.media_place import MediaPlace, media_place
from src.domains.feed.sources.text import clipped, whole
from src.domains.media.stream_api import work_response
from src.domains.media.stream_cache import read_snapshot
from src.domains.media.stream_models import StreamSnapshot, StreamWork
from src.domains.media.stream_preferences import StreamPreferenceValues
from src.domains.media.stream_service import catalogue_preparing, prepare_catalogue
from src.domains.media.stream_tonight import stream_candidates
from src.domains.media.works import WorkKind
from src.infrastructure.cache.redis import get_redis_cache


def stream_card(work: StreamWork) -> FeedCardDraft:
    """A work's card: its title, its release, its synopsis, its poster and its platforms."""
    shown = work_response(work)
    return FeedCardDraft(
        kind=FeedKind.STREAM,
        item_key=f"{work.ref.kind}:{work.ref.tmdb_id}",
        variant=work.ref.kind,
        title=clipped(work.title, FEED_TITLE_MAX_CHARS) or "",
        # Room beside its poster: the whole synopsis (owner, 2026-12-14, as for a film).
        excerpt=whole(work.overview),
        facts=(
            FeedFact(
                label_key="stream",
                values={
                    "kind": work.ref.kind,
                    "released_on": work.release_date.isoformat() if work.release_date else None,
                },
            ),
        ),
        illustration=FeedIllustration(
            type="platforms",
            url=shown.poster_url,
            data={
                "platforms": [offer.platform for offer in shown.platforms],
                "logos": [logo.logo_url for logo in shown.provider_logos if logo.logo_url],
            },
        ),
        target=FeedTarget(
            type="media",
            params={"tab": "stream", "kind": work.ref.kind, "id": str(work.ref.tmdb_id)},
        ),
    )


class StreamSource(LocalSource):
    """The works first released during the window on the person's platforms, in their genres."""

    kind: ClassVar[FeedKind] = FeedKind.STREAM

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance offers Media."""
        return await is_capability_enabled(PlatformCapability.MEDIA)

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        """At an update, the region's catalogue is asked for as the Stream page asks for it."""
        place = await media_place(ctx)
        if place is not None:
            await prepare_catalogue(country=place.code, language=ctx.language)
        return None

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The window's releases, the newest first; a catalogue being prepared says so."""
        place = await media_place(ctx)
        if place is None:
            return SourceResult.unavailable(self.kind)
        try:
            snapshot = await read_snapshot(
                await get_redis_cache(), country=place.code, language=ctx.language
            )
        except RedisError:
            return SourceResult.unavailable(self.kind)
        if snapshot is None:
            preparing = await catalogue_preparing(country=place.code, language=ctx.language)
            if preparing:
                return SourceResult(kind=self.kind, status="empty", total=0, note="preparing")
            return SourceResult.unavailable(self.kind)
        if snapshot.coverage != "supported":
            return SourceResult.unavailable(self.kind)
        works = _window_releases(snapshot, place, ctx)
        return capped(self.kind, [stream_card(work) for work in works], len(works), ctx.cap)


def _window_releases(
    snapshot: StreamSnapshot, place: MediaPlace, ctx: SourceContext
) -> list[StreamWork]:
    """The works first released during the window, in the person's genres and type, newest first.

    Args:
        snapshot: The region's catalogue.
        place: The person's Media place (zone, preferences).
        ctx: The read's window and present.

    Returns:
        The works, newest release first, ties by TMDB id.
    """
    preferences = (
        StreamPreferenceValues.model_validate(place.preferences, from_attributes=True)
        if place.preferences
        else StreamPreferenceValues()
    )
    today = local_today(ctx.now, place.zone)
    first = local_today(ctx.since, place.zone)
    kinds: tuple[WorkKind, ...] = (
        (preferences.stream_kind,) if preferences.stream_kind else ("movie", "tv")
    )
    return sorted(
        (
            work
            for kind in kinds
            for work in stream_candidates(snapshot, kind, preferences, view="recent", today=today)
            if work.release_date is not None and first <= work.release_date <= today
        ),
        key=lambda work: (
            -work.release_date.toordinal() if work.release_date else 0,
            work.ref.tmdb_id,
        ),
    )
