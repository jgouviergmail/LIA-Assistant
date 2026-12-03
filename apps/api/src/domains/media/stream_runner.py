"""A demand-started, registered drain owns bounded Stream jobs through their whole lifetime."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Literal

import structlog

from src.core.config import settings
from src.core.constants import MEDIA_STREAM_SETTLE_CANCEL_ATTEMPTS
from src.domains.connectors.clients.tmdb_admission import AdmissionLost
from src.domains.connectors.clients.tmdb_client import TmdbClient
from src.domains.media.stream_access import ensure_stream_available
from src.domains.media.stream_admission import AdmissionAuthority, stream_authority
from src.domains.media.stream_build import build_stream_snapshot
from src.domains.media.stream_cache import (
    OriginFact,
    OriginSnapshot,
    publish_origins,
    publish_snapshot,
    read_snapshot,
)
from src.domains.media.stream_catalogue import execute_platform_window
from src.domains.media.stream_jobs import StreamOwner
from src.domains.media.stream_origins import read_stream_origins
from src.domains.media.stream_title_jobs import execute_title_search
from src.infrastructure.async_utils import safe_fire_and_forget, write_through_cancellation
from src.infrastructure.locks.redis_claim import ClaimLost, held_claim
from src.infrastructure.observability.metrics_media import media_stream_jobs_total

logger = structlog.get_logger(__name__)
_drain_task: asyncio.Task[None] | None = None


async def _build_origins(
    authority: AdmissionAuthority, owner: StreamOwner, client: TmdbClient
) -> bool:
    snapshot = await read_snapshot(
        authority.redis,
        country=owner.job.country,
        language=owner.job.language,
        generation=owner.job.source,
    )
    if snapshot is None:
        return False
    result = await read_stream_origins(snapshot.works, client=client)
    projection = OriginSnapshot(
        generation=snapshot.generation,
        revision=f"{owner.epoch}:{owner.fence}",
        facts=tuple(
            OriginFact(ref=ref, countries=countries) for ref, countries in result.origins.items()
        ),
        unread=result.unread,
    )
    await ensure_stream_available()
    return await publish_origins(authority, owner, projection)


async def _build(authority: AdmissionAuthority, owner: StreamOwner) -> bool:
    await ensure_stream_available()
    async with TmdbClient(admission=lambda: authority.attempt(owner)) as client:
        if owner.job.kind == "origins":
            return await _build_origins(authority, owner, client)
        if owner.job.kind == "search":
            return await execute_title_search(authority, owner, client)
        if owner.job.kind == "platform":
            return await execute_platform_window(authority, owner, client)
        if owner.job.kind != "catalogue":
            return False
        snapshot = await build_stream_snapshot(
            country=owner.job.country,
            language=owner.job.language,
            now=datetime.now(UTC),
            generation=f"{owner.epoch}:{owner.fence}",
            client=client,
        )
        await ensure_stream_available()
        return await publish_snapshot(authority, owner, snapshot)


async def _abandon(authority: AdmissionAuthority, owner: StreamOwner) -> None:
    try:
        await authority.settle(owner, "failed", reason="failed", keep_claim=True)
    except AdmissionLost:
        logger.debug("media_stream_settlement_unavailable")


async def run_stream_owner(authority: AdmissionAuthority, owner: StreamOwner) -> None:
    """The lease keeper cancels on failed renewal; all transport children close before release."""
    outcome: Literal["published", "failed", "cancelled", "lost"] = "failed"
    try:
        async with held_claim(
            authority.redis,
            owner.claim_key,
            owner.token,
            ttl_seconds=settings.media_stream_owner_lease_seconds,
            max_hold_seconds=settings.media_stream_build_max_seconds,
        ):
            try:
                async with asyncio.timeout(settings.media_stream_build_max_seconds):
                    published = await _build(authority, owner)
                    await authority.settle(
                        owner,
                        "succeeded" if published else "failed",
                        reason=None if published else "failed",
                        keep_claim=True,
                    )
                    outcome = "published" if published else "failed"
            except asyncio.CancelledError:
                outcome = "cancelled"
                await write_through_cancellation(
                    lambda: _abandon(authority, owner),
                    attempts=MEDIA_STREAM_SETTLE_CANCEL_ATTEMPTS,
                    label="media_stream_cancel",
                )
                raise
            except Exception:
                logger.exception("media_stream_build_failed", kind=owner.job.kind)
                await _abandon(authority, owner)
    except ClaimLost as error:
        outcome = "lost"
        logger.warning("media_stream_owner_lost", reason=error.reason)
    finally:
        media_stream_jobs_total.labels(kind=owner.job.kind, outcome=outcome).inc()


async def _drain() -> None:
    authority = await stream_authority()

    async def worker() -> None:
        try:
            while (owner := await authority.take()) is not None:
                await run_stream_owner(authority, owner)
        except AdmissionLost:
            logger.warning("media_stream_admission_unavailable")

    async with asyncio.TaskGroup() as group:
        for _ in range(settings.media_stream_builders_max):
            group.create_task(worker())


def kick_drain() -> None:
    """Start at most one bounded drain per loop; readers never create one task each."""
    global _drain_task
    loop = asyncio.get_running_loop()
    if _drain_task is not None and _drain_task.get_loop() is loop and not _drain_task.done():
        return
    _drain_task = safe_fire_and_forget(
        _drain(), name="media_stream_drain", independent_of_graph=True
    )
