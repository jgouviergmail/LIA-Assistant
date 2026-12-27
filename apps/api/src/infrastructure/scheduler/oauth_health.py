"""
Scheduled task for proactive OAuth token health check notifications.

SIMPLIFIED DESIGN:
- Only notifies on status=ERROR (refresh failed, needs manual re-auth)
- Does NOT notify on normal token expiration (proactive refresh handles that)
- Sends push notifications to offline users so they know to reconnect

Why this design:
- Proactive refresh job runs every 15 min, refreshes tokens 30 min before expiry
- access_token.expires_at in the past is NORMAL - on-demand refresh gets new token
- Only status=ERROR indicates a real problem (refresh token revoked/expired)

One reminder per authorization to give again (ADR-302 amendment 2026-12-27): a provider
revokes an account, so its services fail together and one consent repairs them all. The
reminder names each of them, and one cooldown holds them all.

Configuration (via .env):
    OAUTH_HEALTH_CHECK_ENABLED=true
    OAUTH_HEALTH_CHECK_INTERVAL_MINUTES=5
    OAUTH_HEALTH_CRITICAL_COOLDOWN_HOURS=12

Notification Flow:
    1. Gather the connectors with status=ERROR by the authorization they need
    2. Anti-spam: one Redis cooldown key per authorization, holding who it named
    3. Check if user has active SSE connection (Redis key)
    4. If NO SSE: Send FCM push notification, which opens the connectors' settings
    5. Always publish to Redis channel (the page shows its modal from its own health poll)

NOTE: Uses SchedulerLock to prevent duplicate execution with multiple uvicorn workers.
Each worker's APScheduler triggers this job, but only one acquires the lock and executes.

Metrics:
    - background_job_duration_seconds{job_name="oauth_health_check"}
    - background_job_errors_total{job_name="oauth_health_check"}
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import structlog

if TYPE_CHECKING:
    from uuid import UUID

    from redis.asyncio import Redis
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.domains.connectors.models import Connector

from src.core.config import settings
from src.core.constants import (
    OAUTH_HEALTH_NOTIFIED_KEY_PREFIX,
    SCHEDULER_JOB_OAUTH_HEALTH,
    SSE_CONNECTION_KEY_PREFIX,
)
from src.core.i18n import normalize_language
from src.core.i18n_api_messages import APIMessages
from src.domains.connectors.models import (
    ConnectorStatus,
    get_connector_authorize_path,
    get_connector_display_name,
)
from src.domains.connectors.oauth_bulk import bulk_reconnect_provider
from src.domains.connectors.repository import ConnectorRepository
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.cache.user_channel import ChannelNotice, user_notifications_channel
from src.infrastructure.database import get_db_context
from src.infrastructure.locks import SchedulerLock
from src.infrastructure.observability.metrics import (
    background_job_duration_seconds,
    background_job_errors_total,
)

logger = structlog.get_logger(__name__)

# Job name for metrics (matches SCHEDULER_JOB_OAUTH_HEALTH constant)
_JOB_NAME = SCHEDULER_JOB_OAUTH_HEALTH


@dataclass(frozen=True, slots=True)
class _Reconnection:
    """What one person has to reconnect at once: the services of one authorization.

    Attributes:
        user_id: The person.
        authorization: What names the authorization within their account.
        connectors: Its services in error, by their displayed name.
    """

    user_id: UUID
    authorization: str
    connectors: tuple[Connector, ...]

    @property
    def cooldown_key(self) -> str:
        """The key that holds the next reminder back, and whom the last one named."""
        return f"{OAUTH_HEALTH_NOTIFIED_KEY_PREFIX}:{self.user_id}:{self.authorization}"

    @property
    def names(self) -> list[str]:
        """The services, as the person knows them."""
        return [get_connector_display_name(row.connector_type) for row in self.connectors]

    @property
    def authorize_url(self) -> str:
        """The address that repairs it whole: a service alone has one, several have none.

        Several are repaired by the grouped consent of the connectors' settings; the
        address of one of them would leave the others broken.
        """
        if len(self.connectors) > 1:
            return ""
        path = get_connector_authorize_path(self.connectors[0].connector_type)
        return f"/connectors{path}" if path else ""

    def facts(self) -> dict[str, Any]:
        """What a log line says of it."""
        return {
            "user_id": str(self.user_id),
            "connector_ids": [str(row.id) for row in self.connectors],
            "connector_types": [row.connector_type.value for row in self.connectors],
        }


def _authorization_of(connector: Connector) -> str:
    """Name the authorization that repairs a connector in error.

    The provider account it was granted by; for a service connected before the shared
    grants, its provider, when one consent takes that provider's services together
    (``bulk_reconnect_provider``); else the connector itself, which has its own journey.
    """
    if connector.oauth_grant_id is not None:
        return f"grant:{connector.oauth_grant_id}"
    provider = bulk_reconnect_provider(connector.connector_type, connector.status)
    return f"provider:{provider}" if provider else f"connector:{connector.id}"


def _reconnections(failed: Iterable[Connector]) -> list[_Reconnection]:
    """Gather the connectors in error by the authorization that repairs them.

    Args:
        failed: The connectors in error, of every account.

    Returns:
        One entry per authorization, in the order it was first met.
    """
    gathered: dict[tuple[UUID, str], list[Connector]] = {}
    for connector in failed:
        gathered.setdefault((connector.user_id, _authorization_of(connector)), []).append(connector)
    return [
        _Reconnection(
            user_id,
            authorization,
            tuple(sorted(rows, key=lambda row: get_connector_display_name(row.connector_type))),
        )
        for (user_id, authorization), rows in gathered.items()
    ]


async def check_oauth_health_all_users() -> dict[str, Any]:
    """
    Check OAuth connector health for all users and send notifications.

    SIMPLIFIED: Only notifies on status=ERROR (refresh failed).
    Normal token expiration is handled by proactive refresh job.

    Uses distributed lock to prevent duplicate execution with multiple workers.

    Configuration:
        - settings.oauth_health_critical_cooldown_hours: Cooldown before re-notifying

    Metrics:
        - background_job_duration_seconds{job_name="oauth_health_check"}
        - background_job_errors_total{job_name="oauth_health_check"}

    Returns:
        Stats dict with checked, healthy, error, notified counts,
        or {"status": "skipped", "reason": "lock_busy"} if another worker is executing.
    """
    # Acquire distributed lock to prevent duplicate execution across workers
    redis = await get_redis_cache()
    if not redis:
        logger.warning("oauth_health_check_redis_unavailable")
        return {"checked": 0, "healthy": 0, "error": 0, "notified": 0}

    async with SchedulerLock(redis, SCHEDULER_JOB_OAUTH_HEALTH) as lock:
        if not lock.acquired:
            # Another worker is executing this job - skip silently
            logger.debug(
                "oauth_health_check_skipped_lock_busy",
                job_id=SCHEDULER_JOB_OAUTH_HEALTH,
            )
            return {"status": "skipped", "reason": "lock_busy"}

        return await _execute_oauth_health_check(redis)


async def _execute_oauth_health_check(redis: Redis) -> dict[str, int]:
    """
    Execute the actual OAuth health check logic.

    Separated from main function to keep lock scope clean.

    Args:
        redis: Redis client (already verified available)

    Returns:
        Stats dict with checked, healthy, error (connectors) and notified (reminders) counts
    """
    start_time = time.perf_counter()
    stats: dict[str, int] = {
        "checked": 0,
        "healthy": 0,
        "error": 0,
        "notified": 0,
    }

    async with get_db_context() as db:
        try:
            repository = ConnectorRepository(db)
            connectors = await repository.get_oauth_connectors_for_health_check()

            if not connectors:
                logger.debug("oauth_health_check_no_connectors")
                _record_duration(start_time)
                return stats

            logger.info(
                "oauth_health_check_starting",
                total_connectors=len(connectors),
            )

            # SIMPLIFIED: Only check for ERROR status
            failed = [row for row in connectors if row.status == ConnectorStatus.ERROR]
            stats["checked"] = len(connectors)
            stats["error"] = len(failed)
            stats["healthy"] = len(connectors) - len(failed)
            for reconnection in _reconnections(failed):
                stats["notified"] += await _maybe_notify(reconnection, redis=redis, db=db)

            # Commit any pending changes
            await db.commit()

            # Record metrics and log completion
            duration = _record_duration(start_time)
            logger.info(
                "oauth_health_check_completed",
                **stats,
                duration_seconds=round(duration, 3),
            )

            return stats

        except Exception as e:
            background_job_errors_total.labels(job_name=_JOB_NAME).inc()
            duration = _record_duration(start_time)

            logger.error(
                "oauth_health_check_failed",
                error=str(e),
                error_type=type(e).__name__,
                duration_seconds=round(duration, 3),
            )
            raise


async def _log_notification_skipped(
    reconnection: _Reconnection,
    *,
    reason: str,
    cooldown_remaining_seconds: int | None = None,
) -> None:
    """Record why services in error produced no notification.

    Args:
        reconnection: The services whose owner was not notified.
        reason: ``cooldown`` (suppressed on purpose) or ``user_unavailable``
            (the owner is gone, deactivated or deleted).
        cooldown_remaining_seconds: Seconds left on the anti-spam key, which is
            what dates the last notification without reading Redis by hand.
    """
    from src.infrastructure.observability.metrics_registry import (
        oauth_health_notification_skipped_total,
    )

    logger.info(
        "oauth_health_notification_skipped",
        reason=reason,
        cooldown_remaining_seconds=cooldown_remaining_seconds,
        **reconnection.facts(),
    )
    oauth_health_notification_skipped_total.labels(reason=reason).inc()


def _settings_url() -> str:
    """Absolute deep link to the connectors' settings (locale-less).

    The one place that repairs every case: each service has its own button there, and
    several of one provider have the grouped consent.
    """
    return f"{settings.frontend_url}/dashboard/settings?section=connectors"


async def _maybe_notify(
    reconnection: _Reconnection,
    *,
    redis: Redis,
    db: AsyncSession,
) -> bool:
    """
    Remind a person of one authorization to give again, unless they were told recently.

    The cooldown holds as long as every service in error was named by the last reminder. One
    that failed since was not: waiting out the cooldown would hide it for hours, so the
    reminder leaves at once, names the whole authorization again, and restarts the cooldown.

    Args:
        reconnection: The services in error that one reconnection repairs.
        redis: Redis client.
        db: Database session.

    Returns:
        True if notification was sent, False if skipped (already notified).
    """
    # Both exits below used to `return False` in silence, which made a correct
    # cooldown indistinguishable from a broken notifier: the dev instance
    # logged `error=5 notified=0` for three hours and dating the one
    # notification that HAD fired took reading the Redis keyspace and doing
    # arithmetic on a TTL (2026-07-30).
    cooldown_key = reconnection.cooldown_key
    in_error = {str(row.id) for row in reconnection.connectors}
    already_named = await redis.get(cooldown_key)
    if already_named and in_error <= set(json.loads(already_named)):
        await _log_notification_skipped(
            reconnection,
            reason="cooldown",
            cooldown_remaining_seconds=int(await redis.ttl(cooldown_key) or 0),
        )
        return False

    # Get user for language preference
    from src.domains.users.repository import UserRepository

    user_repo = UserRepository(db)
    user = await user_repo.get_by_id(reconnection.user_id)
    if not user:
        await _log_notification_skipped(reconnection, reason="user_unavailable")
        return False

    # Generate i18n message (only critical - ERROR status)
    language = normalize_language(user.language)
    title = APIMessages.oauth_health_critical_title(language)
    body = APIMessages.oauth_health_critical_body(reconnection.names, language)

    # Check if user has active SSE connection
    has_sse = bool(await redis.exists(f"{SSE_CONNECTION_KEY_PREFIX}:{reconnection.user_id}"))

    # Send FCM push notification only if NO SSE connection
    if not has_sse:
        await _push(reconnection, title, body, db)
    # Always publish to Redis for SSE
    await _publish(reconnection, title, body, redis)

    # Set cooldown key with TTL
    cooldown_seconds = settings.oauth_health_critical_cooldown_hours * 3600
    await redis.set(cooldown_key, json.dumps(sorted(in_error)), ex=cooldown_seconds)

    logger.info(
        "oauth_health_notification_sent",
        push_sent=not has_sse,
        cooldown_hours=cooldown_seconds // 3600,
        **reconnection.facts(),
    )

    return True


def _payload(reconnection: _Reconnection) -> dict[str, str]:
    """What both channels carry; for several services, the first stands for their account."""
    first = reconnection.connectors[0]
    return {
        "type": ChannelNotice.OAUTH_HEALTH_CRITICAL,
        "connector_id": str(first.id),
        "connector_type": first.connector_type.value,
        "authorize_url": reconnection.authorize_url,
    }


async def _push(reconnection: _Reconnection, title: str, body: str, db: AsyncSession) -> None:
    """Push the reminder to the person's devices; its tap opens the connectors' settings."""
    try:
        from src.domains.notifications.service import FCMNotificationService

        fcm_service = FCMNotificationService(db)
        await fcm_service.send_to_user(
            user_id=reconnection.user_id,
            title=title,
            body=body,
            data={**_payload(reconnection), "url": _settings_url()},
        )
        logger.debug("oauth_health_push_sent", **reconnection.facts())
    except Exception as e:
        logger.warning("oauth_health_push_failed", error=str(e), **reconnection.facts())


async def _publish(reconnection: _Reconnection, title: str, body: str, redis: Redis) -> None:
    """Publish the reminder on the person's channel, for the pages open now."""
    try:
        await redis.publish(
            user_notifications_channel(reconnection.user_id),
            json.dumps(
                {
                    **_payload(reconnection),
                    "title": title,
                    "content": body,
                    "display_name": ", ".join(reconnection.names),
                },
                ensure_ascii=False,
            ),
        )
    except Exception as e:
        logger.warning("oauth_health_sse_publish_failed", error=str(e), **reconnection.facts())


def _record_duration(start_time: float) -> float:
    """Record job duration metric and return elapsed time."""
    duration = time.perf_counter() - start_time
    background_job_duration_seconds.labels(job_name=_JOB_NAME).observe(duration)
    return duration
