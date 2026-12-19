"""Refresh a country's TV guide into a new generation (design 2026-11-26).

One refresh:

1. CLAIMS the source (owner token + lease, ``tv_repository.claim_source``) on
   a short session, committed;
2. downloads the guide with no session open (ADR-304), conditionally on its
   ETag / Last-Modified when a generation already serves, on the address the
   SSRF check validated (``pinned_stream``), its body bounded (``read_bounded``);
3. parses it off the event loop, one batch at a time, each batch written on its
   own short session after the claim was renewed;
4. refuses a guide too small to be one, then SWITCHES the generation in one
   transaction conditioned on the claim (``activate_generation``).

Whatever fails, the previous generation keeps serving, the half-built one is
removed, and the outcome is released, logged and counted. A guide is refreshed
while someone reads it (``note_guide_read``): the scheduler leader's sweep asks
every guide read in the last ``MEDIA_TV_REQUESTED_WINDOW_DAYS`` days.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Generator, Mapping
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Final
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
import structlog
from sqlalchemy.exc import SQLAlchemyError

from src.core.config import settings
from src.core.constants import (
    MEDIA_TV_CLAIM_LEASE_SECONDS,
    MEDIA_TV_DOWNLOAD_TIMEOUT_SECONDS,
    MEDIA_TV_ETAG_MAX_CHARS,
    MEDIA_TV_INSERT_BATCH_SIZE,
    MEDIA_TV_LAST_MODIFIED_MAX_CHARS,
    MEDIA_TV_MIN_BROADCASTS,
    MEDIA_TV_ON_DEMAND_RETRY_SECONDS,
    MEDIA_TV_REQUESTED_WINDOW_DAYS,
)
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.media import tv_repository
from src.domains.media.countries import country
from src.domains.media.title_match_pass import run_title_matching
from src.domains.media.tv_repository import GenerationSummary
from src.domains.media.tv_sources import TvSource, tv_source
from src.domains.media.xmltv_parser import TvBatch, XmltvReadError, parse_batches
from src.infrastructure.async_utils import safe_fire_and_forget, write_through_cancellation
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_media import media_tv_refreshes_total
from src.infrastructure.utils.bounded_read import (
    ACCEPT_ENCODING_HEADER,
    BodyTooLargeError,
    read_bounded,
)
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.url_validation import pinned_stream, validate_url

logger = structlog.get_logger(__name__)

_LEASE: Final = timedelta(seconds=MEDIA_TV_CLAIM_LEASE_SECONDS)
_NOT_MODIFIED: Final = 304
#: A guide read again within this long is not recorded again (the sweep reads days).
_REQUEST_RESOLUTION: Final = timedelta(hours=1)
_ON_DEMAND_RETRY: Final = timedelta(seconds=MEDIA_TV_ON_DEMAND_RETRY_SECONDS)
#: Re-deliveries of a cancellation the release survives (``write_through_cancellation``).
_CANCEL_GRACE_ATTEMPTS: Final = 2


class RefreshOutcome(StrEnum):
    """How a refresh ended (a bounded label: logs and metrics)."""

    UPDATED = "updated"
    NOT_MODIFIED = "not_modified"
    BUSY = "busy"
    DOWNLOAD_FAILED = "download_failed"
    TOO_LARGE = "too_large"
    UNREADABLE = "unreadable"
    EMPTY = "empty"
    LOST_CLAIM = "lost_claim"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class GuideDownload:
    """What a guide's address answered."""

    status: int
    body: bytes | None
    etag: str | None
    last_modified: str | None


class GuideDownloadError(Exception):
    """The guide could not be fetched; ``outcome`` says how."""

    def __init__(self, outcome: RefreshOutcome, reason: str) -> None:
        super().__init__(reason)
        self.outcome = outcome
        self.reason = reason


GuideFetcher = Callable[[str, Mapping[str, str], int], Awaitable[GuideDownload]]


async def fetch_guide(url: str, headers: Mapping[str, str], max_bytes: int) -> GuideDownload:
    """Download a guide on its validated address, never following a redirect.

    Args:
        url: The guide's address (declared, or the operator's override).
        headers: Conditional request headers.
        max_bytes: Ceiling of the (transport-decoded) body.

    Returns:
        The answer; a body only on a 2xx.

    Raises:
        GuideDownloadError: The address is refused, the transfer failed or the
            body passed its ceiling.
    """
    verdict = await validate_url(url)
    if not verdict.valid:
        raise GuideDownloadError(RefreshOutcome.DOWNLOAD_FAILED, "address_refused")
    try:
        # httpx bounds each read; a server dripping one chunk per minute would never
        # trip it, so the WHOLE transfer is bounded too.
        async with (
            asyncio.timeout(MEDIA_TV_DOWNLOAD_TIMEOUT_SECONDS),
            PinnedAsyncClient(follow_redirects=False) as http,
            pinned_stream(
                http,
                "GET",
                verdict,
                headers={**headers, "Accept-Encoding": ACCEPT_ENCODING_HEADER},
                timeout=MEDIA_TV_DOWNLOAD_TIMEOUT_SECONDS,
            ) as response,
        ):
            etag = _bounded_header(response.headers.get("etag"), MEDIA_TV_ETAG_MAX_CHARS)
            modified = _bounded_header(
                response.headers.get("last-modified"), MEDIA_TV_LAST_MODIFIED_MAX_CHARS
            )
            if not response.is_success:
                return GuideDownload(response.status_code, None, etag, modified)
            body = await read_bounded(response, max_bytes)
    except BodyTooLargeError as exc:
        raise GuideDownloadError(RefreshOutcome.TOO_LARGE, "body_too_large") from exc
    except TimeoutError as exc:
        raise GuideDownloadError(RefreshOutcome.DOWNLOAD_FAILED, "total_timeout") from exc
    except httpx.HTTPError as exc:
        # A transport failure, a corrupt or refused content coding (``read_bounded``'s
        # ``httpx.DecodingError``) and a per-read timeout are all a failed download.
        raise GuideDownloadError(RefreshOutcome.DOWNLOAD_FAILED, type(exc).__name__) from exc
    return GuideDownload(200, body, etag, modified)


def _bounded_header(value: str | None, max_chars: int) -> str | None:
    """A validator header as the source row can keep it, or ``None``."""
    return value if value and len(value) <= max_chars else None


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _conditional_headers(claim: tv_repository.SourceClaim) -> dict[str, str]:
    if not claim.has_active_generation:
        return {}
    headers: dict[str, str] = {}
    if claim.etag:
        headers["If-None-Match"] = claim.etag
    if claim.last_modified:
        headers["If-Modified-Since"] = claim.last_modified
    return headers


@dataclass(slots=True)
class _Refresh:
    """One claimed refresh: its source, its claim, the generation it builds, how it ends."""

    source: TvSource
    zone: ZoneInfo
    token: UUID
    clock: Callable[[], datetime]
    generation_id: UUID | None = None

    @property
    def key(self) -> str:
        return self.source.country

    async def settle(self, outcome: RefreshOutcome) -> RefreshOutcome:
        """Release the claim with ``outcome`` and count it."""
        async with get_db_context() as db:
            await tv_repository.release_claim(
                db, self.key, self.token, outcome=outcome.value, now=self.clock()
            )
        return _counted(self.key, outcome)

    async def abandon(self, outcome: RefreshOutcome) -> RefreshOutcome:
        """Remove the half-built generation, then settle with ``outcome``."""
        if self.generation_id is not None:
            async with get_db_context() as db:
                await tv_repository.discard_generation(db, self.generation_id)
        return await self.settle(outcome)


async def refresh_tv_source(
    country_code: str,
    *,
    fetch: GuideFetcher | None = None,
    clock: Callable[[], datetime] = _utcnow,
) -> RefreshOutcome:
    """Refresh one country's guide; the previous generation serves until the new one is whole.

    Args:
        country_code: A declared country.
        fetch: How the guide is downloaded; :func:`fetch_guide` when omitted.
        clock: The current instant (a test passes a fixed one).

    Returns:
        How the refresh ended. A refresh another one holds answers ``BUSY``.

    Raises:
        ValueError: No guide is declared for the country.
    """
    source = tv_source(country_code)
    declared = country(country_code)
    if source is None or declared is None:
        raise ValueError(f"no TV guide is declared for {country_code!r}")
    run = _Refresh(source=source, zone=ZoneInfo(declared.zone), token=uuid4(), clock=clock)
    try:
        async with get_db_context() as db:
            claim = await tv_repository.claim_source(
                db, run.key, run.token, now=clock(), lease=_LEASE
            )
        if claim is None:
            return _counted(run.key, RefreshOutcome.BUSY)
        return await _run_claimed(run, claim, fetch or fetch_guide)
    except asyncio.CancelledError:
        # ``except Exception`` never sees a cancellation (a shutdown, a timeout): the
        # claim and the half-built generation are released THROUGH it, then it stays raised.
        await write_through_cancellation(
            lambda: _cancelled(run),
            attempts=_CANCEL_GRACE_ATTEMPTS,
            label="media_tv_refresh_release",
        )
        raise
    except GuideDownloadError as exc:
        logger.warning("media_tv_guide_download_failed", country=run.key, reason=exc.reason)
        return await run.abandon(exc.outcome)
    except XmltvReadError as exc:
        logger.warning("media_tv_guide_unreadable", country=run.key, reason=exc.reason)
        too_large = exc.reason == "too_large"
        return await run.abandon(
            RefreshOutcome.TOO_LARGE if too_large else RefreshOutcome.UNREADABLE
        )
    except Exception:
        logger.exception("media_tv_guide_refresh_failed", country=run.key)
        await run.abandon(RefreshOutcome.FAILED)
        raise


async def _cancelled(run: _Refresh) -> None:
    await run.abandon(RefreshOutcome.CANCELLED)


async def _run_claimed(
    run: _Refresh, claim: tv_repository.SourceClaim, fetch: GuideFetcher
) -> RefreshOutcome:
    """Download, build and switch, the claim held; every early end is settled here."""
    source = run.source
    download = await fetch(source.url, _conditional_headers(claim), source.max_compressed_bytes)
    if download.status == _NOT_MODIFIED:
        return await run.settle(RefreshOutcome.NOT_MODIFIED)
    if download.body is None:
        logger.warning("media_tv_guide_refused", country=run.key, status=download.status)
        return await run.settle(RefreshOutcome.DOWNLOAD_FAILED)
    async with get_db_context() as db:
        generation_id = await tv_repository.create_generation(
            db, run.key, run.token, now=run.clock()
        )
    run.generation_id = generation_id
    summary = await _write_generation(download.body, download, run, generation_id)
    if summary is None:
        return await run.abandon(RefreshOutcome.LOST_CLAIM)
    if summary.broadcast_count < MEDIA_TV_MIN_BROADCASTS:
        return await run.abandon(RefreshOutcome.EMPTY)
    async with get_db_context() as db:
        switched = await tv_repository.activate_generation(
            db,
            run.key,
            generation_id,
            run.token,
            summary,
            outcome=RefreshOutcome.UPDATED,
            now=run.clock(),
        )
    if not switched:
        return await run.abandon(RefreshOutcome.LOST_CLAIM)
    logger.info(
        "media_tv_guide_refreshed",
        country=run.key,
        channels=summary.channel_count,
        broadcasts=summary.broadcast_count,
    )
    return _counted(run.key, RefreshOutcome.UPDATED)


async def _write_generation(
    body: bytes, download: GuideDownload, run: _Refresh, generation_id: UUID
) -> GenerationSummary | None:
    """Parse and write the guide batch by batch; ``None`` when the claim was lost."""
    batches: Generator[TvBatch] = parse_batches(
        body, run.source, zone=run.zone, now=run.clock(), batch_size=MEDIA_TV_INSERT_BATCH_SIZE
    )
    channel_ids: dict[str, UUID] = {}
    written = 0
    categorized = 0
    skipped: dict[str, int] = {}
    starts: list[datetime] = []
    stops: list[datetime] = []
    try:
        while (batch := await asyncio.to_thread(next, batches, None)) is not None:
            async with get_db_context() as db:
                if not await tv_repository.renew_claim(
                    db, run.key, run.token, now=run.clock(), lease=_LEASE
                ):
                    return None
                channel_ids |= await tv_repository.insert_channels(
                    db, generation_id, batch.channels
                )
                counts = await tv_repository.insert_broadcasts(
                    db, generation_id, channel_ids, batch.broadcasts
                )
                written += counts.written
                categorized += counts.categorized
            for reason, count in batch.skipped.items():
                skipped[reason] = skipped.get(reason, 0) + count
            if batch.broadcasts:
                starts.append(min(b.start_at for b in batch.broadcasts))
                stops.append(max(b.stop_at for b in batch.broadcasts))
    finally:
        # A cancellation that lands while the worker thread is inside ``next`` finds the
        # generator executing: it cannot be closed then, and the batch that thread is
        # parsing is dropped. ``refresh_tv_source`` then discards the half-built
        # generation and releases the claim through the cancellation.
        with suppress(ValueError):
            batches.close()
    if skipped:
        logger.info("media_tv_guide_entries_skipped", country=run.key, **skipped)
    return GenerationSummary(
        channel_count=len(channel_ids),
        broadcast_count=written,
        categorized_count=categorized,
        coverage_start=min(starts, default=None),
        coverage_end=max(stops, default=None),
        etag=download.etag,
        last_modified=download.last_modified,
    )


def _counted(key: str, outcome: RefreshOutcome) -> RefreshOutcome:
    media_tv_refreshes_total.labels(country=key, outcome=outcome.value).inc()
    return outcome


async def note_guide_read(country_code: str, *, clock: Callable[[], datetime] = _utcnow) -> bool:
    """Record a read of a country's guide; whether this read may start its refresh.

    Args:
        country_code: A declared country.
        clock: The current instant.

    Returns:
        ``True`` when nothing serves the country, no refresh holds it and none was
        attempted within ``MEDIA_TV_ON_DEMAND_RETRY_SECONDS`` (``refresh_wanted``).
    """
    key = country_code.strip().upper()
    now = clock()
    async with get_db_context() as db:
        await tv_repository.note_requested(db, key, now=now, resolution=_REQUEST_RESOLUTION)
        wanted = await tv_repository.refresh_wanted(db, key, now=now, retry_after=_ON_DEMAND_RETRY)
    return wanted


async def note_read_and_refresh(code: str) -> None:
    """Record a read of the guide and start the ONE refresh it is owed (the guide's rule).

    The door of every reader that has no request to hang a refresh on: the airings, and the
    feed's update, which reads the guide as Media's page does (owner 2026-12-14: the first of
    the two pages visited prepares it). A country no guide declares is no read.

    Args:
        code: The country whose guide was read.
    """
    if country(code) is None:
        return
    try:
        if await note_guide_read(code):
            safe_fire_and_forget(refresh_tv_source(code))
    except (SQLAlchemyError, OSError) as exc:
        # The read itself still runs: what the guide holds is what it says.
        logger.warning("media_guide_read_unrecorded", country=code, error_type=type(exc).__name__)


async def run_media_tv_sweep(*, clock: Callable[[], datetime] = _utcnow) -> None:
    """Refresh every guide read lately and due, then match their films to TMDB
    (the scheduler leader's job).

    Reads the deployment ceiling and the operator's switch at every tick: off,
    nothing is downloaded and every generation stays as it is (ADR-280).
    """
    if not settings.media_enabled or not await is_capability_enabled(PlatformCapability.MEDIA):
        return
    async with get_db_context() as db:
        due = await tv_repository.due_source_keys(
            db,
            now=clock(),
            refresh_after=timedelta(minutes=settings.media_tv_refresh_interval_minutes),
            requested_within=timedelta(days=MEDIA_TV_REQUESTED_WINDOW_DAYS),
        )
    for key in due:
        if tv_source(key) is None:
            continue
        try:
            await refresh_tv_source(key, clock=clock)
        except Exception as exc:
            # The refresh logged and counted what failed inside it; whatever escaped
            # its own cleanup is said here. One broken guide never keeps the others
            # from refreshing.
            logger.warning(
                "media_tv_sweep_refresh_raised", country=key, error_type=type(exc).__name__
            )
    try:
        await run_title_matching(clock=clock)
    except Exception as exc:
        # Matching only decorates the guide: a failure here never fails the sweep, and
        # what it did not decide waits for the next tick.
        logger.warning("media_tv_matching_raised", error_type=type(exc).__name__)
