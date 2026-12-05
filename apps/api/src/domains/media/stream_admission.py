"""Fail-closed, cross-worker authority for Stream's bounded background reads."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from functools import partial
from uuid import uuid4

from pydantic import ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError

from src.core.config import settings
from src.core.constants import (
    MEDIA_STREAM_ADMISSION_PREFIX,
    MEDIA_STREAM_SEARCH_PREFIX,
    MEDIA_STREAM_SETTLE_CANCEL_ATTEMPTS,
    TMDB_TIMEOUT_SECONDS,
)
from src.domains.connectors.clients.tmdb_admission import AdmissionLost, AttemptPermit
from src.domains.media.stream_admission_lua import SCRIPT
from src.domains.media.stream_jobs import (
    AdmissionReason,
    AdmissionReply,
    BuildState,
    GrantedAttempt,
    JobStatus,
    StreamJobKey,
    StreamOwner,
)
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.observability.metrics_media import media_stream_http_admissions_total
from src.infrastructure.utils.single_flight import run_single_flight


def _limits() -> dict[str, int | float]:
    """Use the settings authority; permit lifetime derives from the actual transport bound."""
    return {
        "builders": settings.media_stream_builders_max,
        "http": settings.media_stream_http_inflight_max,
        "rate": settings.media_stream_http_admissions_per_second,
        "queue": settings.media_stream_queue_max,
        "queue_age": settings.media_stream_queue_ttl_seconds,
        "job_age": settings.media_stream_build_max_seconds,
        "lease": settings.media_stream_owner_lease_seconds,
        "permit": TMDB_TIMEOUT_SECONDS + settings.media_stream_close_grace_seconds,
        "refresh": settings.media_stream_refresh_min_seconds,
        "retention": settings.media_stream_retention_seconds,
    }


class AdmissionAuthority:
    """One short Redis operation per transition, never a held database session."""

    def __init__(self, redis: Redis, *, namespace: str = MEDIA_STREAM_ADMISSION_PREFIX) -> None:
        self.redis = redis
        self.namespace = namespace
        self.state_key = f"{namespace}:state"

    async def _call(self, operation: str, **fields: object) -> AdmissionReply:
        """Read Redis's process identity and execute one atomic, bounded transition."""
        try:
            async with asyncio.timeout(settings.media_stream_owner_lease_seconds / 3):
                arguments = {
                    "operation": operation,
                    "prefix": self.namespace,
                    "new_epoch": str(uuid4()),
                    "token": str(uuid4()),
                    "limits": _limits(),
                    **fields,
                }
                raw = await self.redis.eval(SCRIPT, 1, self.state_key, json.dumps(arguments))
                if not isinstance(raw, str | bytes):
                    raise AdmissionLost("authority_unreadable")
                return AdmissionReply.model_validate_json(raw)
        except (RedisError, TimeoutError, ValidationError) as error:
            raise AdmissionLost("authority_unavailable") from error

    async def enqueue(
        self, job: StreamJobKey, *, explicit: bool = False, refresh_completed: bool = False
    ) -> BuildState:
        """Join without renewing age; only a new gesture can rearm a retained terminal state."""
        flight = await run_single_flight(
            (self.namespace, "enqueue", job.digest, explicit, refresh_completed),
            lambda: self._call(
                "enqueue",
                id=job.digest,
                job=job.model_dump(),
                explicit=explicit,
                refresh_completed=refresh_completed,
            ),
        )
        reply = flight.value
        if reply.state is None:
            raise AdmissionLost("authority_unreadable")
        return reply.state

    async def take(self) -> StreamOwner | None:
        """Acquire the FIFO head only when a global builder place and quarantine permit it."""
        return (await self._call("take")).owner

    async def state(self, job: StreamJobKey) -> BuildState | None:
        """Read an attempt without creating work or extending its queue lifetime."""
        return (await self._call("state", id=job.digest)).state

    async def _grant(self, owner: StreamOwner) -> AdmissionReply:
        reply = await self._call("grant", id=owner.job.digest, owner=owner.model_dump())
        if reply.permit is not None:
            media_stream_http_admissions_total.labels(kind=owner.job.kind).inc()
        return reply

    async def grant(self, owner: StreamOwner) -> GrantedAttempt | None:
        """Try once; no acknowledgement means no transport is authorized."""
        return (await self._grant(owner)).permit

    async def wait_for_grant(self, owner: StreamOwner) -> GrantedAttempt:
        """Wait inside an owned job only; admission loss aborts without fallback."""
        while True:
            reply = await self._grant(owner)
            if reply.lost:
                raise AdmissionLost("owner_lost")
            if reply.permit is not None:
                return reply.permit
            await asyncio.sleep(
                max(reply.retry_after, 1 / settings.media_stream_http_admissions_per_second)
            )

    async def release(self, owner: StreamOwner, permit: GrantedAttempt) -> None:
        """Release the exact epoch/owner/permit only after the transport has closed."""
        await self._call("release", owner=owner.model_dump(), token=permit.token)

    async def settle(
        self,
        owner: StreamOwner,
        status: JobStatus,
        *,
        reason: AdmissionReason | None = None,
        keep_claim: bool = False,
    ) -> bool:
        """Write a retained terminal outcome and release only this current owner's claim."""
        if status not in ("succeeded", "failed", "deferred"):
            raise ValueError("An owner settles a terminal status only")
        reply = await self._call(
            "settle",
            id=owner.job.digest,
            owner=owner.model_dump(),
            status=status,
            reason=reason,
            keep_claim=keep_claim,
        )
        return reply.accepted

    async def publish(
        self,
        owner: StreamOwner,
        writes: Mapping[str, str],
        *,
        immutable: Sequence[str] = (),
        required: Sequence[str] = (),
    ) -> bool:
        """Atomically publish validated public projections under the still-current fence."""
        private_result = f"{MEDIA_STREAM_SEARCH_PREFIX}:{owner.job.source}:result"
        if any(
            not key.startswith("media:tmdb:")
            and not (owner.job.kind == "search" and key == private_result)
            for key in writes
        ):
            raise ValueError("Stream publication does not belong to this owner's cache scope")
        if any(key not in writes for key in immutable):
            raise ValueError("An immutable key must be published in this same transition")
        return (
            await self._call(
                "publish",
                id=owner.job.digest,
                owner=owner.model_dump(),
                writes=dict(writes),
                immutable=list(immutable),
                required=list(required),
            )
        ).accepted

    @asynccontextmanager
    async def attempt(self, owner: StreamOwner) -> AsyncIterator[AttemptPermit]:
        """Reserve after the shaper; a delayed acknowledgement reduces the local start window."""
        while True:
            started = time.monotonic()
            reply = await self._grant(owner)
            if reply.lost:
                raise AdmissionLost("owner_lost")
            if reply.permit is not None:
                break
            await asyncio.sleep(
                max(reply.retry_after, 1 / settings.media_stream_http_admissions_per_second)
            )
        permit = AttemptPermit(latest_start=started + settings.media_stream_close_grace_seconds)
        granted = reply.permit
        try:
            permit.check()
            yield permit
        finally:
            # An unacknowledged close keeps the place until its bounded quarantine expires.
            if permit.closed:
                if await write_through_cancellation(
                    partial(self.release, owner, granted),
                    attempts=MEDIA_STREAM_SETTLE_CANCEL_ATTEMPTS,
                    label="media_stream_attempt_release",
                ):
                    raise asyncio.CancelledError


async def stream_authority() -> AdmissionAuthority:
    """Obtain the existing loop-owned Redis pool; the authority does not own or close it."""
    return AdmissionAuthority(await get_redis_cache())
