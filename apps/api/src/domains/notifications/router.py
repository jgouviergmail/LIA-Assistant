"""
API router for notifications domain.

Endpoints for FCM token management and SSE notifications.
"""

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import aclosing, suppress
from dataclasses import asdict
from time import monotonic
from typing import Any
from uuid import uuid4

import structlog
from anyio import move_on_after
from fastapi import APIRouter, Cookie, Depends, Query, status
from fastapi.responses import StreamingResponse
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    BROADCAST_HISTORY_PAGE_SIZE_DEFAULT,
    BROADCAST_HISTORY_PAGE_SIZE_MAX,
    SSE_DRAIN_READ_CANCEL_SECONDS,
)
from src.core.dependencies import get_db
from src.core.exceptions import (
    raise_invalid_input,
    raise_push_token_not_found,
    raise_test_endpoint_disabled,
)
from src.core.session_dependencies import (
    get_current_active_session,
    get_current_active_session_for_stream,
    get_current_superuser_session,
)
from src.domains.agents.api.session_watch import session_still_valid
from src.domains.notifications.broadcast_history import broadcast_history
from src.domains.notifications.broadcast_service import BroadcastService
from src.domains.notifications.hub_counts import resolve_hub_counts
from src.domains.notifications.schemas import (
    AndroidPushConfig,
    BroadcastHistoryResponse,
    BroadcastMessageRequest,
    BroadcastMessageResponse,
    HubCountsResponse,
    HubTodayCounts,
    IosPushConfig,
    PushConfigResponse,
    TokenInfo,
    TokenRegisterRequest,
    TokenRegisterResponse,
    TokenUnregisterRequest,
    TokenUnregisterResponse,
    UnreadBroadcastsResponse,
    UserTokensResponse,
)
from src.domains.notifications.service import FCMNotificationService
from src.domains.users.models import User
from src.domains.users.repository import UserRepository
from src.infrastructure.async_utils import cancel_and_wait
from src.infrastructure.cache.user_channel import user_notifications_channel
from src.infrastructure.startup.draining import is_draining, wait_until_draining

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/notifications", tags=["notifications"])


# =============================================================================
# FCM Token Management
# =============================================================================


@router.get(
    "/push-config",
    response_model=PushConfigResponse,
    summary="How this server's native shells receive notifications",
    description=(
        "One app is published per store and points at whichever server its "
        "user runs, so it carries none of this in its binary. Android gets "
        "this deployment's Firebase options; iOS gets a wake relay, because "
        "only the Apple team owning the published app may notify it."
    ),
)
async def get_push_config(
    _current_user: User = Depends(get_current_active_session),
) -> PushConfigResponse:
    """
    Report what this deployment can offer each native platform.

    Args:
        _current_user: Authenticated session. These values are not secrets, but
            they are of no use to anyone without an account here.

    Returns:
        A per-platform answer, ``None`` where this deployment offers nothing —
        which the shell shows to the user, rather than registering a token
        nothing will ever send to.
    """
    android = None
    # Firebase refuses to initialise on a partial set, so three values out of
    # four buy a crash on the device rather than a notification.
    if (
        settings.firebase_android_app_id
        and settings.firebase_api_key
        and settings.firebase_project_id
        and settings.firebase_sender_id
    ):
        android = AndroidPushConfig(
            app_id=settings.firebase_android_app_id,
            api_key=settings.firebase_api_key,
            project_id=settings.firebase_project_id,
            sender_id=settings.firebase_sender_id,
        )

    ios = IosPushConfig(relay_url=settings.push_relay_url) if settings.push_relay_url else None

    return PushConfigResponse(android=android, ios=ios)


@router.post(
    "/register-token",
    response_model=TokenRegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register FCM token",
    description="Register a Firebase Cloud Messaging token for push notifications.",
)
async def register_fcm_token(
    request: TokenRegisterRequest,
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> TokenRegisterResponse:
    """
    Register an FCM token for the current user.

    This endpoint should be called:
    - When the user grants notification permission
    - When the app starts (token may have changed)
    - When the user logs in on a new device
    """
    service = FCMNotificationService(db)

    token = await service.register_token(
        user_id=current_user.id,
        token=request.token,
        device_type=request.device_type,
        device_name=request.device_name,
    )

    await db.commit()

    return TokenRegisterResponse(
        id=token.id,
        device_type=token.device_type,
        device_name=token.device_name,
        created_at=token.created_at,
    )


@router.post(
    "/unregister-token",
    response_model=TokenUnregisterResponse,
    summary="Unregister FCM token",
    description="Remove an FCM token (e.g., on logout).",
)
async def unregister_fcm_token(
    request: TokenUnregisterRequest,
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> TokenUnregisterResponse:
    """
    Unregister an FCM token.

    Should be called when:
    - User logs out
    - User disables notifications
    """
    service = FCMNotificationService(db)

    success = await service.unregister_token(request.token, current_user.id)

    await db.commit()

    if success:
        return TokenUnregisterResponse(
            success=True,
            message="Token unregistered successfully",
        )
    else:
        return TokenUnregisterResponse(
            success=False,
            message="Token not found",
        )


@router.get(
    "/tokens",
    response_model=UserTokensResponse,
    summary="List user tokens",
    description="List all registered FCM tokens for the current user.",
)
async def list_user_tokens(
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> UserTokensResponse:
    """
    List all FCM tokens for the current user.

    Useful for debugging and managing notification devices.
    """
    service = FCMNotificationService(db)

    tokens = await service.get_user_tokens(current_user.id)

    token_infos = [
        TokenInfo(
            id=t.id,
            device_type=t.device_type,
            device_name=t.device_name,
            is_active=t.is_active,
            last_used_at=t.last_used_at,
            created_at=t.created_at,
        )
        for t in tokens
    ]

    return UserTokensResponse(
        tokens=token_infos,
        total=len(token_infos),
    )


@router.delete(
    "/tokens/{token_id}",
    response_model=TokenUnregisterResponse,
    summary="Delete token by ID",
    description="Remove an FCM token by its ID.",
)
async def delete_token_by_id(
    token_id: str,
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> TokenUnregisterResponse:
    """
    Delete an FCM token by its ID.

    The token must belong to the current user.
    """
    from uuid import UUID

    service = FCMNotificationService(db)

    try:
        token_uuid = UUID(token_id)
    except ValueError:
        raise_invalid_input("Invalid token ID format", token_id=token_id)

    success = await service.delete_token_by_id(
        token_id=token_uuid,
        user_id=current_user.id,
    )

    await db.commit()

    if success:
        return TokenUnregisterResponse(
            success=True,
            message="Token deleted successfully",
        )
    else:
        raise_push_token_not_found(current_user.id)


# =============================================================================
# SSE Notifications Stream
# =============================================================================


@router.get(
    "/stream",
    summary="SSE notifications stream",
    description="Server-Sent Events stream for real-time notifications.",
)
async def stream_notifications(
    current_user: User = Depends(get_current_active_session_for_stream),
    lia_session: str | None = Cookie(default=None),
) -> StreamingResponse:
    """
    SSE endpoint for real-time notifications.

    Subscribes to Redis Pub/Sub channel for the user and streams
    notifications as Server-Sent Events.

    Use this endpoint when the user has the app open to receive
    real-time updates (like reminders).

    SSE Connection Tracking:
        - Sets Redis key when connection established
        - Refreshes TTL on each keepalive
        - Deletes key when the user's LAST stream closes (multi-tab safe)
        - Used by OAuth health check to avoid duplicate push notifications

    Capacity (incident 2026-08-14/15): each stream pins a pooled Redis
    pub/sub connection, so concurrent streams per user are capped
    (``sse_max_streams_per_user``), newest wins — an evicted stream
    discovers it at its next keepalive tick, emits ``superseded`` and
    closes. The new connection is never refused: EventSource cannot read
    an HTTP status, a refusal would only feed a blind retry loop.

    A revoked session (« sign out this device ») closes the stream at the same
    tick with ``session_revoked``, as the chat streams already did (point 22):
    before, a signed-out device kept receiving the person's notifications.
    """

    async def event_generator() -> AsyncGenerator[str]:
        """Generate SSE events from Redis Pub/Sub."""
        from src.core.constants import SSE_CONNECTION_KEY_PREFIX
        from src.domains.notifications import stream_registry
        from src.infrastructure.cache.redis import get_redis_cache

        redis = await get_redis_cache()
        if redis is None:
            yield "event: error\ndata: Redis not available\n\n"
            return

        channel = user_notifications_channel(current_user.id)
        sse_key = f"{SSE_CONNECTION_KEY_PREFIX}:{current_user.id}"
        sse_ttl = settings.sse_connection_ttl_seconds
        user_key = str(current_user.id)
        stream_id = uuid4().hex
        pubsub = redis.pubsub()

        try:
            await pubsub.subscribe(channel)

            # Track SSE connection in Redis for OAuth health check deduplication
            await redis.set(sse_key, "1", ex=sse_ttl)

            # Newest-wins capacity guard (fail-open on Redis errors).
            await stream_registry.register_stream(
                redis,
                user_key,
                stream_id,
                cap=settings.sse_max_streams_per_user,
                ttl_seconds=sse_ttl,
            )

            logger.info(
                "sse_client_connected",
                user_id=user_key,
                channel=channel,
                sse_ttl=sse_ttl,
                stream_id=stream_id,
            )

            # Send initial connection event
            yield f"event: connected\ndata: {json.dumps({'status': 'connected'})}\n\n"

            async with aclosing(
                _notification_events(
                    redis,
                    pubsub,
                    user_key=user_key,
                    stream_id=stream_id,
                    session_id=lia_session,
                    sse_key=sse_key,
                    ttl_seconds=sse_ttl,
                )
            ) as events:
                async for event in events:
                    yield event

        except asyncio.CancelledError:
            logger.info(
                "sse_client_disconnected",
                user_id=str(current_user.id),
            )
            raise
        except Exception as e:
            logger.error(
                "sse_stream_error",
                user_id=str(current_user.id),
                error_type=type(e).__name__,
            )
            logger.debug("sse_stream_error_detail", error=str(e))
            yield f"event: error\ndata: {json.dumps({'error': 'An unexpected error occurred'})}\n\n"
        finally:
            await _cleanup_stream(
                redis, pubsub, channel, user_key=user_key, stream_id=stream_id, sse_key=sse_key
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        },
    )


async def _notification_events(
    redis: Redis,
    pubsub: PubSub,
    *,
    user_key: str,
    stream_id: str,
    session_id: str | None,
    sse_key: str,
    ttl_seconds: int,
) -> AsyncGenerator[str]:
    """Poll notifications, checking authority on a deadline independent of traffic.

    The stream never ends on its own, so it ends when its worker starts to stop: uvicorn
    waits for open connections before the lifespan shutdown, and this one held that wait
    for its whole bound, then was cancelled (ADR-117 amendment 2026-12-26). The page
    reconnects by itself, to whichever worker serves next.
    """
    from src.domains.notifications import stream_registry

    checked_at = monotonic()
    interval = settings.http_timeout_sse_polling
    while True:
        try:
            # Pass the remaining timeout to Redis itself: no busy-wait and no
            # deadline reset when another notification arrives.
            drained, message = await _message_unless_draining(
                pubsub, timeout=max(0.0, interval - (monotonic() - checked_at))
            )
            if drained:
                logger.debug("sse_stream_closed_worker_draining", user_id=user_key)
                return
            if message is None or monotonic() - checked_at >= interval:
                await redis.expire(sse_key, ttl_seconds)
                await stream_registry.refresh_registry(redis, user_key, ttl_seconds=ttl_seconds)
                closing = await _closing_event(redis, user_key, stream_id, session_id)
                if closing is not None:
                    yield closing
                    return
                checked_at = monotonic()
            if message is None:
                yield ": keepalive\n\n"
            elif message["type"] == "message":
                data = message["data"]
                if isinstance(data, bytes):
                    data = data.decode("utf-8")
                yield f"event: notification\ndata: {data}\n\n"
        except Exception as error:
            logger.warning(
                "sse_get_message_error", user_id=user_key, error_type=type(error).__name__
            )
            logger.debug("sse_get_message_error_detail", error=str(error))
            await asyncio.sleep(1.0)


async def _message_unless_draining(
    pubsub: PubSub, *, timeout: float
) -> tuple[bool, dict[str, Any] | None]:
    """The next pub/sub message, or the news that this worker starts to stop.

    Args:
        pubsub: The stream's subscription.
        timeout: How long the read may wait for a message.

    Returns:
        ``(True, None)`` when the worker started to stop first; else ``(False, message)``,
        the message ``None`` when the read timed out.
    """
    if is_draining():
        return True, None
    reading = asyncio.ensure_future(
        pubsub.get_message(ignore_subscribe_messages=True, timeout=timeout)
    )
    stopping = asyncio.ensure_future(wait_until_draining())
    try:
        await asyncio.wait({reading, stopping}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (reading, stopping):
            if not task.done():
                await cancel_and_wait(task, timeout_seconds=SSE_DRAIN_READ_CANCEL_SECONDS)
    if reading.done() and not reading.cancelled():
        message: dict[str, Any] | None = reading.result()
        return False, message
    return True, None


async def _cleanup_stream(
    redis: Redis,
    pubsub: PubSub,
    channel: str,
    *,
    user_key: str,
    stream_id: str,
    sse_key: str,
) -> None:
    """Release the pinned connection despite ASGI level cancellation, under a deadline."""
    from src.domains.notifications import stream_registry

    with move_on_after(settings.redis_socket_timeout, shield=True) as cleanup:
        # Free the pooled connection BEFORE registry writes need a spare one.
        await _close_pubsub(pubsub, channel)
        # A closing tab must not remove another tab's OAuth-health marker.
        with suppress(Exception):
            remaining = await stream_registry.unregister_stream(redis, user_key, stream_id)
            if remaining == 0:
                await redis.delete(sse_key)
    if cleanup.cancel_called:
        logger.warning("sse_cleanup_timeout")


async def _close_pubsub(pubsub: PubSub, channel: str) -> None:
    """Release the connection even if unsubscribing from a broken socket fails."""
    try:
        await pubsub.unsubscribe(channel)
    except Exception as error:
        logger.warning("sse_unsubscribe_failed", error_type=type(error).__name__)
        logger.debug("sse_cleanup_error_detail", error=str(error))
    finally:
        try:
            await pubsub.aclose()
        except Exception as error:
            logger.warning("sse_pubsub_close_failed", error_type=type(error).__name__)
            logger.debug("sse_cleanup_error_detail", error=str(error))


async def _closing_event(
    redis: Redis, user_key: str, stream_id: str, session_id: str | None
) -> str | None:
    """The event a keepalive tick closes the stream with, if it must close.

    Args:
        redis: The cache client the stream registry lives in.
        user_key: The account the stream belongs to.
        stream_id: This stream's slot in the per-user registry.
        session_id: The ``lia_session`` cookie the stream was opened with.

    Returns:
        ``superseded`` when a newer stream took the slot (newest wins),
        ``session_revoked`` when the session is gone, None to go on.
    """
    from src.domains.notifications import stream_registry

    if not await stream_registry.stream_is_active(redis, user_key, stream_id):
        logger.info("sse_stream_superseded", user_id=user_key, stream_id=stream_id)
        return f"event: superseded\ndata: {json.dumps({'reason': 'newer_stream'})}\n\n"
    if not await session_still_valid(session_id):
        logger.info("sse_stream_session_revoked", user_id=user_key, stream_id=stream_id)
        return f"event: session_revoked\ndata: {json.dumps({'reason': 'session_revoked'})}\n\n"
    return None


# =============================================================================
# Admin Broadcast Messages
# =============================================================================


@router.post(
    "/admin/broadcast",
    response_model=BroadcastMessageResponse,
    summary="Send broadcast to users (Admin)",
    description="Send a broadcast message to all active users or selected users via SSE and FCM.",
)
async def send_broadcast(
    request: BroadcastMessageRequest,
    current_user: User = Depends(get_current_superuser_session),
    db: AsyncSession = Depends(get_db),
) -> BroadcastMessageResponse:
    """
    Send a broadcast message to users.

    Admin-only endpoint. Sends:
    - SSE notification to users with active connections
    - FCM push notification to offline users

    If user_ids is provided, sends only to those users.
    Otherwise, sends to all active users.

    The message is persisted first (Archive-First pattern), ensuring
    all users will eventually see it even if they were offline.
    """
    service = BroadcastService(db)

    result = await service.send_broadcast(
        message=request.message,
        admin_user_id=current_user.id,
        expires_in_days=request.expires_in_days,
        user_ids=request.user_ids,
    )

    # Create audit log
    is_targeted = request.user_ids is not None and len(request.user_ids) > 0
    user_repo = UserRepository(db)
    await user_repo.create_audit_log(
        admin_user_id=current_user.id,
        action="admin_broadcast_sent",
        resource_type="broadcast",
        resource_id=result.broadcast_id,
        details={
            "message_preview": request.message[:100],
            "total_users": result.total_users,
            "fcm_sent": result.fcm_sent,
            "fcm_failed": result.fcm_failed,
            "expires_in_days": request.expires_in_days,
            "is_targeted": is_targeted,
            "target_user_ids": (
                [str(uid) for uid in request.user_ids] if is_targeted and request.user_ids else None
            ),
        },
    )
    await db.commit()

    return BroadcastMessageResponse(
        success=result.success,
        broadcast_id=result.broadcast_id,
        total_users=result.total_users,
        fcm_sent=result.fcm_sent,
        fcm_failed=result.fcm_failed,
    )


@router.get(
    "/admin/broadcasts",
    response_model=BroadcastHistoryResponse,
    summary="Sent broadcasts history (Admin)",
    description=(
        "One page of every broadcast sent, newest first, with the exact total: "
        "audience and a sample of its recipients, expiry, delivery stats and read "
        "receipts (ADR-312)."
    ),
)
async def list_broadcast_history(
    limit: int = Query(
        BROADCAST_HISTORY_PAGE_SIZE_DEFAULT,
        ge=1,
        le=BROADCAST_HISTORY_PAGE_SIZE_MAX,
        description=f"Page size (max {BROADCAST_HISTORY_PAGE_SIZE_MAX}).",
    ),
    offset: int = Query(0, ge=0, description="Page offset."),
    _current_user: User = Depends(get_current_superuser_session),
    db: AsyncSession = Depends(get_db),
) -> BroadcastHistoryResponse:
    """The sent-broadcasts history drawn under the admin send form.

    Args:
        limit: Page size, bounded by the published maximum.
        offset: Page offset.
        _current_user: The authenticated superuser (the guard, not a reader).
        db: Database session.

    Returns:
        The page and its exact total.
    """
    return await broadcast_history(db, limit=limit, offset=offset)


@router.get(
    "/broadcasts/unread",
    response_model=UnreadBroadcastsResponse,
    summary="Get unread broadcasts",
    description="Get recent unread broadcast messages for the current user.",
)
async def get_unread_broadcasts(
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> UnreadBroadcastsResponse:
    """
    Get unread broadcasts for the current user.

    Called by the frontend:
    - At login to show any broadcasts missed while offline
    - On visibility change (app comes to foreground)

    Only considers the N most recent eligible broadcasts (non-expired,
    created after the user's signup). From those, returns the ones the user
    hasn't marked as read yet, translated to their preferred language.
    This prevents new users from seeing old broadcasts and limits notification
    volume for existing users.
    """
    service = BroadcastService(db)
    broadcasts = await service.get_unread_broadcasts(
        user_id=current_user.id,
        user_language=current_user.language,
        user_created_at=current_user.created_at,
    )

    return UnreadBroadcastsResponse(
        broadcasts=broadcasts,
        total=len(broadcasts),
    )


@router.post(
    "/broadcasts/{broadcast_id}/read",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark broadcast as read",
    description="Mark a broadcast message as read for the current user.",
)
async def mark_broadcast_read(
    broadcast_id: str,
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    """
    Mark a broadcast as read for the current user.

    Called when user dismisses the broadcast modal.
    Idempotent: can be called multiple times safely.
    """
    from uuid import UUID

    try:
        broadcast_uuid = UUID(broadcast_id)
    except ValueError:
        raise_invalid_input("Invalid broadcast ID format", broadcast_id=broadcast_id)

    service = BroadcastService(db)
    await service.mark_broadcast_read(current_user.id, broadcast_uuid)


# =============================================================================
# Test Endpoint (Development Only)
# =============================================================================


@router.post(
    "/test",
    summary="Test notification",
    description="Send a test notification (development only).",
    include_in_schema=False,  # Hidden from OpenAPI docs
)
async def send_test_notification(
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Send a test notification to the current user.

    Only available in development mode.
    """

    if settings.is_production:
        raise_test_endpoint_disabled()

    service = FCMNotificationService(db)

    result = await service.send_to_user(
        user_id=current_user.id,
        title="Test Notification",
        body="This is a test notification from LIA!",
        data={"type": "test"},
    )

    return {
        "success_count": result.success_count,
        "failure_count": result.failure_count,
        "results": [
            {
                "success": r.success,
                "message_id": r.message_id,
                "error": r.error,
            }
            for r in result.results
        ],
    }


@router.get(
    "/hub-counts",
    response_model=HubCountsResponse,
    summary="The five totals the notifications hub badges",
    description=(
        "One exact total per hub section, resolved in a single pass. Lets a "
        "folded section be chosen from rather than opened to find out whether "
        "it holds anything. Read-only and cheap: aggregates over indexed "
        "columns, never the rows themselves."
    ),
)
async def get_hub_counts(
    user: User = Depends(get_current_active_session),
) -> HubCountsResponse:
    """Every hub badge for the authenticated account.

    Args:
        user: Authenticated session owner.

    Returns:
        The exact totals, with a null count when a source could not be read.
    """
    counts = await resolve_hub_counts(user)
    return HubCountsResponse(
        peer_messages=counts.peer_messages,
        proactive=counts.proactive,
        interests=counts.interests,
        reminders=counts.reminders,
        scheduled=counts.scheduled,
        offers=counts.offers,
        workboard=counts.workboard,
        discussions=counts.discussions,
        sms=counts.sms,
        weather_alerts=counts.weather_alerts,
        today=HubTodayCounts.model_validate(asdict(counts.today)),
    )
