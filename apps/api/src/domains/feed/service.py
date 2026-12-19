"""The feed's service (ADR-422): an update registers, a display reads again.

An UPDATE runs when nothing is kept, when the kept update is older than the person's interval,
or when the person forces it: the remote sources reach their providers (in parallel, each
bounded), every offered source is read, the new cards' keys are registered with the update's
instant, the provider answers are kept until the next update, and what was read is filed in the
consultation register (once per update, never per display). Two updates of one account are one
act across workers (``run_shared_flight``); a forced one never waits on another.

A DISPLAY reads LIA's own records again — one source after the other, each on its own short
session, never a session held while a provider answers (ADR-304) — takes the kept provider
answers, and shows only the cards an update registered and the person did not remove, in the
order of ``mixing.order_cards``. A card born since the last update waits for the next one; a
card whose item is gone, done or past leaves at once.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Mapping
from datetime import datetime, timedelta
from typing import Final

import structlog
from pydantic import JsonValue

from src.core.config import settings
from src.core.exceptions import raise_not_found_or_unauthorized, raise_rate_limit_exceeded
from src.core.time_utils import now_utc
from src.domains.feed.constants import (
    FEED_CONSULTATION_SURFACE,
    SELF_RECORDING_KINDS,
    FeedKind,
)
from src.domains.feed.kept import (
    KeptFeed,
    KeptStoreUnavailable,
    forced_too_soon,
    read_kept,
    write_kept,
)
from src.domains.feed.mixing import order_cards
from src.domains.feed.preferences import FeedPreferences, advance_seen, load_feed_preferences
from src.domains.feed.repository import EntryKey, EntryState, FeedEntryRepository
from src.domains.feed.schemas import (
    FeedCard,
    FeedDismissedResponse,
    FeedEntryRef,
    FeedKindTotal,
    FeedResponse,
)
from src.domains.feed.sources.base import FeedSource, SourceContext, SourceResult, source_context
from src.domains.feed.sources.registry import FEED_SOURCES
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_feed import (
    feed_dismissals_total,
    feed_source_status_total,
    feed_update_duration_seconds,
)
from src.infrastructure.utils.shared_flight import CLAIM_PREFIX, run_shared_flight

logger = structlog.get_logger(__name__)

_FEED_ENTRY: Final = "feed_entry"


class _Missing:
    """A remote source's provider read that failed: absent from what the update keeps."""


_MISSING: Final = _Missing()

Answers = dict[FeedKind, JsonValue]


class FeedService:
    """One account's feed."""

    def __init__(self, user: User, *, sources: Mapping[FeedKind, FeedSource] | None = None) -> None:
        """Bind the service to the authenticated account.

        Args:
            user: The account.
            sources: The sources to read (the registry; a test passes its own).
        """
        self.user = user
        self._sources = FEED_SOURCES if sources is None else sources

    async def read(self) -> FeedResponse:
        """The feed, updated first when nothing is kept or the kept update is too old."""
        return await self._feed(forced=False)

    async def refresh(self) -> FeedResponse:
        """The feed after an update the person forced.

        Raises:
            RateLimitError: The person forced one less than the floor ago (429).
        """
        floor = settings.feed_forced_refresh_min_interval_seconds
        if await forced_too_soon(self.user.id, floor):
            raise_rate_limit_exceeded(limit=1, window_seconds=floor, retry_after=floor)
        return await self._feed(forced=True)

    async def dismissed(self) -> FeedDismissedResponse:
        """The cards the person removed that their sources still hold."""
        ctx, offered, unknown = await self._prepared()
        kept = await self._kept_or_none()
        results = await self._read(ctx, offered, kept.answers if kept else {}, unknown)
        async with get_db_context() as db:
            states = await FeedEntryRepository(db).states(self.user.id, _keys(results))
        removed = [
            card
            for card in _cards(results, states, keep_dismissed=True)
            if states[(card.kind, card.item_key)].dismissed_at is not None
        ]
        return FeedDismissedResponse(cards=order_cards(removed))

    async def dismiss(self, ref: FeedEntryRef) -> None:
        """Remove a card from the person's feed (a second removal changes nothing).

        Raises:
            ResourceNotFoundError: The account's feed never met this card (404).
        """
        async with get_db_context() as db:
            found = await FeedEntryRepository(db).dismiss(self.user.id, ref, now_utc())
        if not found:
            raise_not_found_or_unauthorized(_FEED_ENTRY)
        feed_dismissals_total.labels(act="dismiss").inc()

    async def restore(self, ref: FeedEntryRef) -> None:
        """Bring a removed card back into the person's feed.

        Raises:
            ResourceNotFoundError: The account's feed never met this card (404).
        """
        async with get_db_context() as db:
            found = await FeedEntryRepository(db).restore(self.user.id, ref)
        if not found:
            raise_not_found_or_unauthorized(_FEED_ENTRY)
        feed_dismissals_total.labels(act="restore").inc()

    async def mark_seen(self, up_to: datetime) -> None:
        """Move « the last card seen » forward (never back, never past now)."""
        async with get_db_context() as db:
            await advance_seen(db, self.user.id, up_to)

    # ------------------------------------------------------------------ the feed

    async def _feed(self, *, forced: bool) -> FeedResponse:
        ctx, offered, unknown = await self._prepared()
        try:
            kept = await read_kept(self.user.id)
            store_ok = True
        except KeptStoreUnavailable:
            kept, store_ok = None, False
            logger.warning("feed_kept_store_unavailable", user_id=str(self.user.id))
        results: list[SourceResult] | None = None
        if store_ok and (forced or _stale(kept, ctx)):
            kept, results = await self._update(ctx, offered, unknown, forced=forced)
        if results is None:
            results = await self._read(ctx, offered, kept.answers if kept else {}, unknown)
        async with get_db_context() as db:
            states = await FeedEntryRepository(db).states(self.user.id, _keys(results))
        ordered = order_cards(_cards(results, states, keep_dismissed=False))
        limit = settings.feed_response_cards_max
        built_at = kept.built_at if kept else None
        return FeedResponse(
            cards=ordered[:limit],
            totals=[_total(result) for result in results],
            built_at=built_at,
            next_refresh_at=(built_at or ctx.now)
            + timedelta(minutes=ctx.preferences.refresh_minutes),
            seen_at=ctx.preferences.seen_at,
            refresh_minutes=ctx.preferences.refresh_minutes,
            depth_days=ctx.preferences.depth_days,
            cut=len(ordered) > limit,
            grounds=ctx.preferences.grounds,
        )

    async def _prepared(
        self,
    ) -> tuple[SourceContext, dict[FeedKind, FeedSource], frozenset[FeedKind]]:
        """The read's context, the sources this person is offered now (in kind order), and the
        kinds whose offer could not be read."""
        async with get_db_context() as db:
            preferences = await load_feed_preferences(db, self.user.id)
        ctx = source_context(self.user, preferences, now_utc())
        offered, unknown = await self._offered(ctx, preferences)
        return ctx, offered, unknown

    async def _offered(
        self, ctx: SourceContext, preferences: FeedPreferences
    ) -> tuple[dict[FeedKind, FeedSource], frozenset[FeedKind]]:
        """The offered sources, and the kinds whose offer could not be read.

        A source that cannot say whether it is offered is not « not offered »: it reads as
        unavailable, never silently absent (ADR-292).
        """
        offered: dict[FeedKind, FeedSource] = {}
        unknown: set[FeedKind] = set()
        for kind in FeedKind:
            source = self._sources.get(kind)
            if source is None or kind in preferences.hidden_kinds:
                continue
            answer = await _bounded_or(source.available(ctx), kind, default=None, step="available")
            if answer is None:
                unknown.add(kind)
            elif answer:
                offered[kind] = source
        return offered, frozenset(unknown)

    async def _kept_or_none(self) -> KeptFeed | None:
        try:
            return await read_kept(self.user.id)
        except KeptStoreUnavailable:
            return None

    # ---------------------------------------------------------------- the update

    async def _update(
        self,
        ctx: SourceContext,
        offered: dict[FeedKind, FeedSource],
        unknown: frozenset[FeedKind],
        *,
        forced: bool,
    ) -> tuple[KeptFeed | None, list[SourceResult] | None]:
        """Run an update, or take the one another worker is running.

        Returns:
            The kept update and, when this caller ran it, what its sources answered.
        """
        ran: list[list[SourceResult]] = []

        async def build() -> KeptFeed:
            kept, results = await self._run_update(ctx, offered, unknown, forced=forced)
            ran.append(results)
            return kept

        if forced:
            # The person asked to bypass what is kept: never hand them another's update.
            return await build(), ran[0]

        async def published() -> KeptFeed | None:
            # The holder's update is dated by ITS start, a moment before this caller's: what
            # a waiter accepts is any update the interval still covers.
            kept = await self._kept_or_none()
            return kept if kept is not None and not _stale(kept, ctx) else None

        flight = await run_shared_flight(
            f"{CLAIM_PREFIX}:feed_update:{self.user.id}",
            build=build,
            read_shared=published,
            wait_budget_s=settings.feed_source_timeout_seconds * 2,
        )
        return flight.value, (ran[0] if ran else None)

    async def _run_update(
        self,
        ctx: SourceContext,
        offered: dict[FeedKind, FeedSource],
        unknown: frozenset[FeedKind],
        *,
        forced: bool,
    ) -> tuple[KeptFeed, list[SourceResult]]:
        run_id = f"feed_update_{uuid.uuid4().hex[:12]}"
        started = time.perf_counter()
        async with consultation_collector(run_id):
            answers = await self._prepare(ctx, offered)
            results = await self._read(ctx, offered, answers, unknown)
            await self._register(ctx, results)
            # What was never opened files nothing: a kind whose offer could not be read.
            self._record(
                run_id, [result for result in results if result.kind not in unknown], started
            )
        kept = KeptFeed(built_at=ctx.now, answers=answers)
        ttl = ctx.preferences.refresh_minutes * 60 + settings.feed_kept_grace_seconds
        await write_kept(self.user.id, kept, ttl)
        feed_update_duration_seconds.labels(forced=str(forced).lower()).observe(
            time.perf_counter() - started
        )
        for result in results:
            feed_source_status_total.labels(kind=result.kind.value, status=result.status).inc()
        return kept, results

    async def _prepare(self, ctx: SourceContext, offered: dict[FeedKind, FeedSource]) -> Answers:
        """Every offered source's act at an update, in parallel, each bounded.

        A remote source's provider read is kept (a failure is absent); a local source's request
        that Media prepare what it reads keeps nothing, and its failure changes no display.
        """
        sources = list(offered.items())
        read = await asyncio.gather(
            *(
                _bounded_or(source.prepare(ctx), kind, default=_MISSING, step="prepare")
                for kind, source in sources
            )
        )
        return {
            kind: answer
            for (kind, source), answer in zip(sources, read, strict=True)
            if source.remote and not isinstance(answer, _Missing)
        }

    async def _register(self, ctx: SourceContext, results: list[SourceResult]) -> None:
        async with get_db_context() as db:
            repository = FeedEntryRepository(db)
            await repository.register(self.user.id, _keys(results), ctx.now)
            await repository.purge_before(
                self.user.id, ctx.now - timedelta(days=settings.feed_entries_retention_days)
            )

    def _record(self, run_id: str, results: list[SourceResult], started: float) -> None:
        """File what the update read in the consultation register. Never raises."""
        filed = [result for result in results if result.kind not in SELF_RECORDING_KINDS]
        try:
            record_surface_consultations(
                surface=FEED_CONSULTATION_SURFACE,
                user_id=self.user.id,
                run_id=run_id,
                opened=[result.kind.value for result in filed],
                failed=[result.kind.value for result in filed if result.status == "unavailable"],
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001 - observing never breaks the observed
            logger.debug("feed_consultation_not_recorded", error_type=type(exc).__name__)

    # ----------------------------------------------------------------- the reads

    async def _read(
        self,
        ctx: SourceContext,
        offered: dict[FeedKind, FeedSource],
        answers: Answers,
        unknown: frozenset[FeedKind],
    ) -> list[SourceResult]:
        """Every offered source's cards — local ones one after the other, remote ones from the
        kept answers — and an unavailable answer for each kind whose offer could not be read."""
        results: list[SourceResult] = [
            SourceResult.unavailable(kind) for kind in FeedKind if kind in unknown
        ]
        for kind, source in offered.items():
            if source.remote and kind not in answers:
                results.append(SourceResult.unavailable(kind))
                continue
            kept = answers.get(kind) if source.remote else None
            unavailable = SourceResult.unavailable(kind)
            results.append(
                await _bounded_or(source.read(ctx, kept), kind, default=unavailable, step="read")
            )
        return results


async def _bounded_or[T, D](work: Awaitable[T], kind: FeedKind, *, default: D, step: str) -> T | D:
    """The work's answer within the source timeout, or ``default`` when it fails or is too slow.

    A failing source never takes the feed down: its failure is logged by its facts (ADR-317)
    and the source reads as unavailable.
    """
    try:
        async with asyncio.timeout(settings.feed_source_timeout_seconds):
            return await work
    except TimeoutError:
        logger.warning("feed_source_timed_out", kind=kind.value, step=step)
    except Exception as exc:  # noqa: BLE001 - one source never takes the feed down
        logger.warning(
            "feed_source_failed", kind=kind.value, step=step, error_type=type(exc).__name__
        )
    return default


def _stale(kept: KeptFeed | None, ctx: SourceContext) -> bool:
    """Whether an update is due: nothing kept, or kept longer than the person's interval."""
    if kept is None:
        return True
    return ctx.now - kept.built_at >= timedelta(minutes=ctx.preferences.refresh_minutes)


def _keys(results: list[SourceResult]) -> list[EntryKey]:
    return [(card.kind, card.item_key) for result in results for card in result.cards]


def _cards(
    results: list[SourceResult], states: Mapping[EntryKey, EntryState], *, keep_dismissed: bool
) -> list[FeedCard]:
    """The registered cards, dated by their entry; a removed one only when asked for."""
    cards: list[FeedCard] = []
    for result in results:
        for draft in result.cards:
            state = states.get((draft.kind, draft.item_key))
            if state is None or (state.dismissed_at is not None and not keep_dismissed):
                continue
            cards.append(
                FeedCard.model_validate({**draft.model_dump(), "added_at": state.added_at})
            )
    return cards


def _total(result: SourceResult) -> FeedKindTotal:
    return FeedKindTotal(
        kind=result.kind,
        status=result.status,
        total=result.total,
        truncated=result.truncated,
        note=result.note,
    )
