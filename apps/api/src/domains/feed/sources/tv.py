"""The feed's TV (ADR-422): tonight's prime time on the person's favourite channels, in their
favourite genres (owner, 2026-12-14: « chaînes favorites + genres favoris »).

Read in the guide LIA keeps (``read_guide`` on ``guide_snapshot``, no provider asked); an update
reads the guide as Media's page does (``note_read_and_refresh``: the read is recorded, the one
refresh it is owed starts — the first of the two pages visited prepares it). Never the
guide's other channels: measured on the dev stack (2026-12-14), the main channels' prime time
alone made 27 of an account's 43 cards. A broadcast is keyed by its channel and its start — the
guide's own key — and leaves the feed once it ended. Offered while the instance offers Media and
the person named channels; a card opens the guide.
"""

from __future__ import annotations

from datetime import datetime
from typing import ClassVar

from pydantic import JsonValue

from src.core.constants import MEDIA_TV_GUIDE_CHANNELS_PAGE_MAX
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.feed.constants import FEED_EXCERPT_MAX_CHARS, FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedIllustration, FeedTarget
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.media_place import MediaPlace, media_place
from src.domains.feed.sources.text import clipped
from src.domains.media.models import MediaPreferences
from src.domains.media.schemas import GuideState, TvGuideResponse
from src.domains.media.tonight import Candidate, candidates_of
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_guide import GuideQuery, guide_snapshot, read_guide
from src.domains.media.tv_ingestion import note_read_and_refresh
from src.domains.media.views import TvView


def _genres(preferences: MediaPreferences | None) -> frozenset[TvGenre]:
    """The person's favourite TV genres the guide's vocabulary knows."""
    known = {genre.value: genre for genre in TvGenre}
    return frozenset(
        known[value]
        for value in ((preferences.favorite_tv_genres or []) if preferences else [])
        if value in known
    )


async def _prime(
    code: str, channels: frozenset[str], genres: frozenset[TvGenre], now: datetime
) -> TvGuideResponse:
    query = GuideQuery(
        country=code,
        view=TvView.PRIME,
        channels=channels,
        genres=genres,
        limit=MEDIA_TV_GUIDE_CHANNELS_PAGE_MAX,
    )
    async with guide_snapshot() as db:
        return await read_guide(db, query, now=now)


def _favorites(place: MediaPlace) -> frozenset[str]:
    """The channels the person named in Media."""
    return frozenset((place.preferences.favorite_channels or []) if place.preferences else [])


def tv_card(candidate: Candidate) -> FeedCardDraft:
    """A broadcast's card: its title, its channel, when, its picture."""
    broadcast, channel = candidate.broadcast, candidate.channel
    picture = broadcast.image_url or (broadcast.film.poster_url if broadcast.film else None)
    return FeedCardDraft(
        kind=FeedKind.TV,
        item_key=f"{broadcast.channel_id}:{broadcast.start_at.isoformat()}",
        occurred_at=broadcast.start_at,
        title=clipped(broadcast.title, FEED_TITLE_MAX_CHARS) or "",
        excerpt=clipped(broadcast.subtitle or broadcast.synopsis, FEED_EXCERPT_MAX_CHARS),
        facts=(
            FeedFact(
                label_key="tv",
                values={
                    "channel": channel.name,
                    "start": broadcast.start_at.isoformat(),
                    "stop": broadcast.stop_at.isoformat(),
                    "genre": broadcast.genre.value,
                },
            ),
        ),
        illustration=FeedIllustration(type="image", url=picture) if picture else None,
        target=FeedTarget(
            type="media",
            params={
                "tab": "tv",
                "channel": broadcast.channel_id,
                "start": broadcast.start_at.isoformat(),
            },
        ),
    )


class TvSource(LocalSource):
    """Tonight's prime time on the person's favourite channels, in their favourite genres."""

    kind: ClassVar[FeedKind] = FeedKind.TV

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance offers Media and the person named channels.

        A country Media no longer serves leaves the choices unknown: offered, and read as
        unavailable rather than silently absent (ADR-292).
        """
        if not await is_capability_enabled(PlatformCapability.MEDIA):
            return False
        place = await media_place(ctx)
        return place is None or bool(_favorites(place))

    async def prepare(self, ctx: SourceContext) -> JsonValue:
        """At an update, the guide of the person's country is read as Media's page reads it."""
        place = await media_place(ctx)
        if place is not None and _favorites(place):
            await note_read_and_refresh(place.code)
        return None

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """Tonight's broadcasts still to end; a guide being prepared says so."""
        place = await media_place(ctx)
        if place is None:
            return SourceResult.unavailable(self.kind)
        favorites = _favorites(place)
        if not favorites:
            return SourceResult(kind=self.kind, status="empty", total=0)
        guide = await _prime(place.code, favorites, _genres(place.preferences), ctx.now)
        candidates = candidates_of(guide, main_only=False)
        if guide.state is GuideState.PREPARING:
            # The guide's first read runs (a reader of Media asked for it): it is coming.
            return SourceResult(kind=self.kind, status="empty", total=0, note="preparing")
        if guide.state is not GuideState.READY:
            return SourceResult.unavailable(self.kind)
        airing = [candidate for candidate in candidates if candidate.broadcast.stop_at > ctx.now]
        result = capped(
            self.kind, [tv_card(candidate) for candidate in airing], len(airing), ctx.cap
        )
        if guide.total_channels > len(guide.channels):
            return SourceResult(
                kind=self.kind, status=result.status, cards=result.cards, total=None, truncated=True
            )
        return result
