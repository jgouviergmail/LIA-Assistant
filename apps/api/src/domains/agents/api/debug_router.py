"""Authenticated observation controls. No action here can cancel or replay a chat run."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import aclosing, asynccontextmanager
from secrets import token_urlsafe
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, Path, Response
from redis.exceptions import RedisError

from src.core.config import settings
from src.core.constants import DEBUG_OBSERVATION_EVENT_BYTES, DEBUG_OBSERVATION_TOKEN_HEADER
from src.core.conversation_selection import ConversationSelection
from src.core.conversation_target import ConversationRef
from src.core.debug_observation import (
    chat_observation_scope,
    is_jev_scope,
    jev_observation_scope,
)
from src.core.exceptions import (
    ExternalServiceError,
    raise_invalid_state_transition,
    raise_not_found_or_unauthorized,
    raise_permission_denied,
    raise_rate_limit_exceeded,
)
from src.core.session_dependencies import get_current_active_session_for_stream
from src.core.sse_response import EventStreamResponse
from src.domains.agents.api.debug_history import DebugHistoryRepository, RunHistory
from src.domains.agents.api.debug_schemas import (
    ObservationAcknowledgement,
    ObservationRenewal,
    ObservationRequest,
    ObservationReservation,
)
from src.domains.agents.api.run_controls import read_target
from src.domains.system_settings.debug_access import can_read_debug
from src.domains.users.models import User
from src.domains.users.repository import UserRepository
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.database.session import get_db_context
from src.infrastructure.debug_observation.feed import events
from src.infrastructure.debug_observation.presence import Lease, PresenceStore
from src.infrastructure.debug_observation.transport import new_store

router = APIRouter(prefix="/debug/observations", tags=["debug"])
ViewerToken = Annotated[
    str, Header(alias=DEBUG_OBSERVATION_TOKEN_HEADER, min_length=16, max_length=128)
]


@asynccontextmanager
async def _store() -> AsyncIterator[PresenceStore]:
    store = new_store()
    try:
        yield store
    except (RedisError, OSError) as exc:
        raise ExternalServiceError("debug", error_type=type(exc).__name__) from None
    finally:
        await finish_owned_task(asyncio.create_task(store.client.aclose()))


async def _require_access(user: User) -> None:
    if not await can_read_debug(user):
        raise_permission_denied(action="read", resource_type="debug", user_id=user.id)


async def _require_current_scope(user: User, lease: Lease) -> ConversationRef:
    """The discussion generation a lease watches, still the account's and still current.

    Both views carry it: the discussion's events and the JEV calls its work makes.
    """
    if lease.admin != bool(user.is_superuser):
        raise_not_found_or_unauthorized("debug")
    try:
        _, discussion, revision = lease.scope.split(":")
        selection = ConversationSelection(
            conversation_id=UUID(discussion), conversation_revision=int(revision)
        )
    except ValueError:
        # A lease naming no discussion: the account-wide JEV view of a page opened before
        # both views followed one. It is refused, and the page opens a current one.
        raise_not_found_or_unauthorized("debug")
    target = await read_target(user.id, selection)
    if target is None:
        raise_not_found_or_unauthorized("debug")
    return target


async def _authorized(store: PresenceStore, user: User, viewer: UUID, token: str) -> Lease:
    lease = await store.authorize(str(user.id), str(viewer), token)
    if lease is None:
        raise_not_found_or_unauthorized("debug")
    try:
        await _require_access(user)
        await _require_current_scope(user, lease)
    except Exception:
        await store.change(lease, "close")
        raise
    return lease


@router.post("", response_model=ObservationReservation)
async def create_observation(
    request: ObservationRequest,
    response: Response,
    user: User = Depends(get_current_active_session_for_stream),
) -> ObservationReservation:
    """The account's own permission and discussion are resolved before reservation.

    Both views follow one discussion: its events, or the JEV calls its work makes.
    """
    response.headers["Cache-Control"] = "no-store"
    await _require_access(user)
    target = await read_target(user.id, request)
    if target is None:
        raise_not_found_or_unauthorized("debug")
    scope = (
        jev_observation_scope(target.id, target.revision)
        if request.kind == "jev"
        else chat_observation_scope(target)
    )
    candidate = Lease(str(uuid4()), str(user.id), token_urlsafe(32), scope, bool(user.is_superuser))
    async with _store() as store:
        lease = await store.reserve(candidate, str(request.operation_id))
    if lease is None:
        raise_rate_limit_exceeded(settings.debug_observation_max_per_account, 1, 1)
    return ObservationReservation(
        id=UUID(lease.id),
        token=lease.token,
        conversation_id=target.id,
        conversation_revision=target.revision,
        lease_ms=settings.debug_observation_lease_ms,
        renew_ms=settings.debug_observation_renew_ms,
        event_bytes=DEBUG_OBSERVATION_EVENT_BYTES,
    )


@router.get("/{viewer}/events", response_class=EventStreamResponse)
async def observation_events(
    viewer: UUID,
    token: ViewerToken,
    user: User = Depends(get_current_active_session_for_stream),
) -> EventStreamResponse:
    """Attach once. The stream owns its pool only when iteration actually begins."""
    async with _store() as store:
        lease = await _authorized(store, user, viewer, token)
        result = await store.change(lease, "activate")
        if result != "active":
            raise_invalid_state_transition("debug_observation", result, "active")

    async def stream() -> AsyncIterator[str]:
        async with aclosing(events(new_store(streaming=True), lease)) as feed:
            async for frame in feed:
                yield frame

    return EventStreamResponse(
        stream(), headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )


@router.patch("/{viewer}", response_model=ObservationAcknowledgement)
async def renew_observation(
    viewer: UUID,
    request: ObservationRenewal,
    token: ViewerToken,
    response: Response,
    user: User = Depends(get_current_active_session_for_stream),
) -> ObservationAcknowledgement:
    """Recheck permission and discussion generation on every visible renewal."""
    response.headers["Cache-Control"] = "no-store"
    async with _store() as store:
        lease = await _authorized(store, user, viewer, token)
        result = await store.change(lease, "renew", request.sequence)
        if result not in {"active", "duplicate"}:
            raise_not_found_or_unauthorized("debug")
    return ObservationAcknowledgement(
        phase="active", max_remote_stop_ms=settings.debug_observation_lease_ms
    )


@router.delete("/{viewer}", response_model=ObservationAcknowledgement)
async def close_observation(
    viewer: UUID,
    token: ViewerToken,
    response: Response,
    user: User = Depends(get_current_active_session_for_stream),
) -> ObservationAcknowledgement:
    """Closing stays possible after permission withdrawal; old viewers touch no new one."""
    response.headers["Cache-Control"] = "no-store"
    async with _store() as store:
        lease = await store.authorize(str(user.id), str(viewer), token)
        if lease is not None:
            await store.change(lease, "close")
    return ObservationAcknowledgement(
        phase="closed", max_remote_stop_ms=settings.debug_observation_lease_ms
    )


@router.get("/{viewer}/runs/{run_id}", response_model=RunHistory)
async def observation_run(
    viewer: UUID,
    run_id: Annotated[str, Path(min_length=1, max_length=128)],
    token: ViewerToken,
    response: Response,
    user: User = Depends(get_current_active_session_for_stream),
) -> RunHistory:
    """An explicit visible read; no database session lives across the Redis checks."""
    response.headers["Cache-Control"] = "no-store"
    async with _store() as store:
        lease = await _authorized(store, user, viewer, token)
        target = await _require_current_scope(user, lease)
        # A run's history belongs to the discussion's events view, never to its JEV view.
        if is_jev_scope(lease.scope) or await store.read(lease.member) is None:
            raise_not_found_or_unauthorized("debug")
        async with get_db_context() as db:
            result = await DebugHistoryRepository(db).read_run(target, run_id)
            current_user = await UserRepository(db).get_by_id(user.id)
            if current_user is None:
                raise_not_found_or_unauthorized("debug")
        # A concurrent reset, role withdrawal or close must win over the completed read.
        await _authorized(store, current_user, viewer, token)
        if await store.read(lease.member) is None:
            raise_not_found_or_unauthorized("debug")
    return result
