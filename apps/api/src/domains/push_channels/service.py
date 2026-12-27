"""Push channel service: notification handling + watch lifecycle (lot H).

Security contract of the notification path: unknown channels and bad tokens
are silently ignored (the router answers 200 regardless — never reveal what
the registry knows), a ``sync`` handshake is acknowledged without side
effects, and accepted notifications are debounced per channel before the
per-provider cache invalidation runs.

Watch lifecycle: ``sync_channels`` (leader-elected job) ensures a channel per
active Google connector and renews those close to expiry. Polling remains
the fallback — a failed watch never breaks anything, it only means staleness
stays bounded by cache TTLs instead of push.
"""

from __future__ import annotations

import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Any
from uuid import UUID

import structlog
from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import GRAPH_DRIVE_SUBSCRIPTION_MAX_SECONDS, REDIS_KEY_PUSH_DEBOUNCE_PREFIX
from src.core.exceptions import ConnectorAPIError
from src.domains.push_channels.cache_invalidation import invalidate_for_provider
from src.domains.push_channels.models import PushChannelProvider, WebhookChannel
from src.domains.push_channels.notifications import (
    ChannelNotification,
    GmailPushEvent,
    GraphNotification,
)
from src.domains.push_channels.repository import PushChannelRepository
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.observability.metrics_push_channels import (
    push_notifications_total,
)

logger = structlog.get_logger(__name__)

# Drive watches target the whole changes feed — one logical target.
DRIVE_WATCH_TARGET = "changes"
#: Where a Graph subscription reports, beside the Google endpoint.
_GRAPH_ENDPOINT = "microsoft"


def graph_webhook_url() -> str | None:
    """The public address of Graph's endpoint: the instance's one address, read once.

    Returns:
        The address, or None while the instance has no public webhook.
    """
    address = settings.push_webhook_url
    return f"{address.rstrip('/').rsplit('/', 1)[0]}/{_GRAPH_ENDPOINT}" if address else None


class NotificationOutcome(str, Enum):
    """Result of authenticating and processing one push notification."""

    IGNORED_UNKNOWN = "ignored_unknown"
    IGNORED_BAD_TOKEN = "ignored_bad_token"
    IGNORED_STALE = "ignored_stale"
    SYNC_ACK = "sync_ack"
    DEBOUNCED = "debounced"
    PROCESSED = "processed"


class PushChannelService:
    """Notification handling + watch lifecycle over the channel registry."""

    def __init__(self, db: AsyncSession, repository: PushChannelRepository | None = None) -> None:
        """Bind the service to a session.

        Args:
            db: Async database session.
            repository: Optional repository override (tests).
        """
        self.db = db
        self.repo = repository or PushChannelRepository(db)

    # ========================================================================
    # Notification handling (webhook path)
    # ========================================================================

    async def handle_channel_notification(self, notif: ChannelNotification) -> NotificationOutcome:
        """Authenticate and process one X-Goog-* channel notification.

        Args:
            notif: The parsed notification.

        Returns:
            The processing outcome (the router answers 200 regardless).
        """
        channel = await self.repo.get_by_channel_id(notif.channel_id)
        if channel is None:
            return self._observed("unknown", NotificationOutcome.IGNORED_UNKNOWN)
        if not hmac.compare_digest(channel.token, notif.token):
            logger.warning(
                "push_notification_bad_token",
                channel_id=notif.channel_id,
            )
            return self._observed(channel.provider, NotificationOutcome.IGNORED_BAD_TOKEN)
        if notif.resource_state == "sync":
            return self._observed(channel.provider, NotificationOutcome.SYNC_ACK)
        return await self._accepted(channel)

    async def handle_graph_notification(self, notif: GraphNotification) -> NotificationOutcome:
        """Authenticate and process one entry of a Graph delivery.

        Args:
            notif: The parsed entry.

        Returns:
            The processing outcome (the router answers 202 regardless).
        """
        provider = PushChannelProvider.MICROSOFT_ONEDRIVE.value
        channel = await self.repo.get_by_resource(provider, notif.subscription_id)
        if channel is None:
            return self._observed(provider, NotificationOutcome.IGNORED_UNKNOWN)
        if not hmac.compare_digest(channel.token, notif.client_state):
            logger.warning("push_notification_bad_token", channel_id=channel.channel_id)
            return self._observed(provider, NotificationOutcome.IGNORED_BAD_TOKEN)
        return await self._accepted(channel)

    async def _accepted(self, channel: WebhookChannel) -> NotificationOutcome:
        """What every authenticated notification owes: one wake per debounce window."""
        if not await self._try_acquire_debounce(channel.channel_id):
            return self._observed(channel.provider, NotificationOutcome.DEBOUNCED)

        channel.last_notification_at = datetime.now(UTC)
        await self.db.commit()
        await invalidate_for_provider(channel.provider, channel.user_id)
        await self._enqueue_wake(channel.user_id, channel.provider)
        logger.info(
            "push_notification_processed",
            provider=channel.provider,
            channel_id=channel.channel_id,
        )
        return self._observed(channel.provider, NotificationOutcome.PROCESSED)

    async def handle_gmail_push(
        self, event: GmailPushEvent, provided_token: str
    ) -> NotificationOutcome:
        """Authenticate and process one Gmail Pub/Sub push event (phase 2).

        Args:
            event: The parsed Gmail push event.
            provided_token: The ?token= value from the push subscription URL.

        Returns:
            The processing outcome (the router answers 200 regardless).
        """
        gmail = PushChannelProvider.GOOGLE_GMAIL.value
        expected = settings.gmail_pubsub_push_token or ""
        if not expected or not hmac.compare_digest(expected, provided_token):
            logger.warning("gmail_push_bad_token")
            return self._observed(gmail, NotificationOutcome.IGNORED_BAD_TOKEN)

        channel = await self.repo.get_by_provider_target(gmail, event.email_address)
        if channel is None:
            return self._observed(gmail, NotificationOutcome.IGNORED_UNKNOWN)

        # Pub/Sub deliveries are at-least-once and unordered: the historyId
        # ledger makes processing idempotent.
        if channel.last_history_id is not None and event.history_id <= channel.last_history_id:
            return self._observed(gmail, NotificationOutcome.IGNORED_STALE)
        if not await self._try_acquire_debounce(channel.channel_id):
            return self._observed(gmail, NotificationOutcome.DEBOUNCED)

        channel.last_history_id = event.history_id
        channel.last_notification_at = datetime.now(UTC)
        await self.db.commit()
        await invalidate_for_provider(channel.provider, channel.user_id)
        await self._enqueue_wake(channel.user_id, gmail, history_id=event.history_id)
        logger.info(
            "gmail_push_processed",
            channel_id=channel.channel_id,
            history_id=event.history_id,
        )
        return self._observed(gmail, NotificationOutcome.PROCESSED)

    @staticmethod
    async def _enqueue_wake(
        user_id: UUID,
        provider: str,
        *,
        history_id: int | None = None,
    ) -> None:
        """Queue a heartbeat wake for a processed notification (ADR-261).

        Flag-gated and best-effort: the webhook path never waits on, nor
        fails on, the wake queue.
        """
        if not settings.push_wake_enabled:
            return
        try:
            from src.domains.push_channels.wake import enqueue_wake

            await enqueue_wake(
                await get_redis_cache(),
                user_id,
                provider,
                ttl_seconds=settings.push_wake_payload_ttl_seconds,
                history_id=history_id,
            )
        except Exception as exc:  # noqa: BLE001 — a lost wake is a tick, never a failed webhook
            logger.debug("push_wake_enqueue_skipped", provider=provider, error=str(exc))

    @staticmethod
    def _observed(provider: str, outcome: NotificationOutcome) -> NotificationOutcome:
        """Count the outcome (bounded label sets) and pass it through."""
        push_notifications_total.labels(provider=provider, outcome=outcome.value).inc()
        return outcome

    async def _try_acquire_debounce(self, channel_id: str) -> bool:
        """One invalidation per channel per debounce window (best-effort).

        A Redis failure returns True (process the notification): missing a
        debounce costs one redundant invalidation, missing a notification
        costs freshness.
        """
        try:
            redis = await get_redis_cache()
            acquired = await redis.set(
                f"{REDIS_KEY_PUSH_DEBOUNCE_PREFIX}{channel_id}",
                "1",
                nx=True,
                ex=settings.push_notification_debounce_seconds,
            )
            return bool(acquired)
        except Exception:  # noqa: BLE001 — best-effort gate, never blocks the path
            return True

    # ========================================================================
    # Watch lifecycle (leader-elected sync job)
    # ========================================================================

    async def ensure_calendar_watch(self, user_id: UUID, client: Any) -> WebhookChannel | None:
        """Ensure a live events.watch channel on the user's primary calendar.

        Args:
            user_id: Channel owner.
            client: A GoogleCalendarClient bound to the user.

        Returns:
            The live channel, or None when push is not configured/needed.
        """
        return await self._ensure_channel(
            user_id,
            PushChannelProvider.GOOGLE_CALENDAR.value,
            watch_target="primary",
            opener=lambda channel_id, token, address, ttl: client.watch_events(
                channel_id=channel_id, token=token, address=address, ttl_seconds=ttl
            ),
            stopper=client.stop_channel,
        )

    async def ensure_drive_watch(self, user_id: UUID, client: Any) -> WebhookChannel | None:
        """Ensure a live changes.watch channel on the user's Drive.

        Args:
            user_id: Channel owner.
            client: A GoogleDriveClient bound to the user.

        Returns:
            The live channel, or None when push is not configured/needed.
        """

        async def _open(channel_id: str, token: str, address: str, ttl: int) -> dict[str, Any]:
            page_token = await client.get_changes_start_page_token()
            response: dict[str, Any] = await client.watch_changes(
                channel_id=channel_id,
                token=token,
                address=address,
                ttl_seconds=ttl,
                page_token=page_token,
            )
            response["_page_token"] = page_token
            return response

        return await self._ensure_channel(
            user_id,
            PushChannelProvider.GOOGLE_DRIVE.value,
            watch_target=DRIVE_WATCH_TARGET,
            opener=_open,
            stopper=client.stop_channel,
        )

    async def ensure_onedrive_watch(self, user_id: UUID, client: Any) -> WebhookChannel | None:
        """Ensure a live Graph subscription on the user's OneDrive.

        Graph holds one per resource: a running one has its end moved, and a new one is only for
        one Graph has lost. The feed's token stays with the row through both, or the changes in
        between would be lost.

        Args:
            user_id: Channel owner.
            client: A MicrosoftOneDriveClient bound to the user.

        Returns:
            The live channel, or None while the instance has no public webhook.
        """
        address = graph_webhook_url()
        provider = PushChannelProvider.MICROSOFT_ONEDRIVE.value
        if not address:
            logger.warning("push_webhook_url_not_configured", provider=provider)
            return None

        existing = await self.repo.get_for_user(user_id, provider, DRIVE_WATCH_TARGET)
        if existing is not None and not self._needs_renewal(existing):
            return existing
        # The read ends before Graph is asked (ADR-304); the row is written below.
        await self.db.commit()

        lifetime = min(settings.push_watch_ttl_seconds, GRAPH_DRIVE_SUBSCRIPTION_MAX_SECONDS)
        expires_at = datetime.now(UTC) + timedelta(seconds=lifetime)
        if existing is not None and existing.resource_id:
            renewed = await self._renewed(client, existing.resource_id, expires_at)
            if renewed is not None:
                existing.expiration = self._parse_instant(renewed.get("expirationDateTime"))
                await self.db.commit()
                return existing

        # Read first: whatever changes while Graph subscribes stays in the feed from here.
        page_token = (existing.page_token if existing is not None else None) or (
            await client.get_changes_start_page_token()
        )
        token = secrets.token_urlsafe(32)
        subscription = await client.create_subscription(address, token, expires_at)
        expiration = self._parse_instant(subscription.get("expirationDateTime"))
        if existing is None:
            existing = WebhookChannel(
                user_id=user_id,
                provider=provider,
                watch_target=DRIVE_WATCH_TARGET,
                channel_id=uuid.uuid4().hex,
                token=token,
                resource_id=subscription.get("id"),
                expiration=expiration,
                page_token=page_token,
            )
            self.db.add(existing)
        else:
            existing.token = token
            existing.resource_id = subscription.get("id")
            existing.expiration = expiration
            existing.page_token = page_token
        await self.db.commit()
        logger.info(
            "push_channel_ensured",
            provider=provider,
            user_id=str(user_id),
            expiration=expiration.isoformat(),
        )
        return existing

    @staticmethod
    async def _renewed(
        client: Any, subscription_id: str, expires_at: datetime
    ) -> dict[str, Any] | None:
        """A subscription with its end moved; None when Graph no longer holds it."""
        try:
            renewed: dict[str, Any] = await client.renew_subscription(subscription_id, expires_at)
        except ConnectorAPIError as error:
            if error.upstream_status_code != status.HTTP_404_NOT_FOUND:
                raise
            return None
        return renewed

    async def ensure_gmail_watch(
        self, user_id: UUID, client: Any, email_address: str
    ) -> WebhookChannel | None:
        """Ensure a live Gmail users.watch subscription (phase 2).

        Gmail has no channel/stop pair: re-issuing users.watch replaces the
        previous subscription, and expiry is fixed at 7 days by Google.

        Args:
            user_id: Channel owner.
            client: A GoogleGmailSettingsClient bound to the user.
            email_address: The mailbox address (Pub/Sub events resolve by it).

        Returns:
            The live channel row, or None when phase 2 is not configured.
        """
        topic = settings.gmail_pubsub_topic
        if not topic:
            return None
        provider = PushChannelProvider.GOOGLE_GMAIL.value
        existing = await self.repo.get_for_user(user_id, provider, email_address)
        if existing is not None and not self._needs_renewal(existing):
            return existing
        # The read ends before Google is asked (ADR-304); the row is written
        # and committed below, once the answer is in.
        await self.db.commit()

        response = await client.watch_mailbox(topic)
        expiration = self._parse_expiration_ms(response.get("expiration"))
        history_id = self._parse_int(response.get("historyId"))
        if existing is None:
            existing = WebhookChannel(
                user_id=user_id,
                provider=provider,
                watch_target=email_address,
                channel_id=uuid.uuid4().hex,
                token=secrets.token_urlsafe(32),
                expiration=expiration,
                last_history_id=history_id,
            )
            self.db.add(existing)
        else:
            existing.expiration = expiration
            if history_id is not None and (
                existing.last_history_id is None or history_id > existing.last_history_id
            ):
                existing.last_history_id = history_id
        await self.db.commit()
        logger.info(
            "gmail_watch_ensured",
            user_id=str(user_id),
            expiration=expiration.isoformat(),
        )
        return existing

    async def _ensure_channel(
        self,
        user_id: UUID,
        provider: str,
        watch_target: str,
        opener: Any,
        stopper: Any,
    ) -> WebhookChannel | None:
        """Create or renew one X-Goog channel (calendar/drive shared path)."""
        address = settings.push_webhook_url
        if not address:
            logger.warning("push_webhook_url_not_configured", provider=provider)
            return None

        existing = await self.repo.get_for_user(user_id, provider, watch_target)
        if existing is not None and not self._needs_renewal(existing):
            return existing
        # The read ends before Google is asked to open (and stop) a channel
        # (ADR-304); the row is written and committed below.
        await self.db.commit()

        channel_id = uuid.uuid4().hex
        token = secrets.token_urlsafe(32)
        response = await opener(channel_id, token, address, settings.push_watch_ttl_seconds)
        expiration = self._parse_expiration_ms(response.get("expiration"))
        resource_id = response.get("resourceId")

        if existing is not None:
            # Best-effort stop of the superseded channel — it would expire on
            # its own; a failed stop only means a few duplicate notifications.
            if existing.resource_id:
                try:
                    await stopper(existing.channel_id, existing.resource_id)
                except Exception as exc:  # noqa: BLE001 — superseded channel
                    logger.debug(
                        "push_channel_stop_failed",
                        provider=provider,
                        error=str(exc),
                    )
            existing.channel_id = channel_id
            existing.token = token
            existing.resource_id = resource_id
            existing.expiration = expiration
            existing.page_token = response.get("_page_token", existing.page_token)
        else:
            existing = WebhookChannel(
                user_id=user_id,
                provider=provider,
                watch_target=watch_target,
                channel_id=channel_id,
                token=token,
                resource_id=resource_id,
                expiration=expiration,
                page_token=response.get("_page_token"),
            )
            self.db.add(existing)
        await self.db.commit()
        logger.info(
            "push_channel_ensured",
            provider=provider,
            user_id=str(user_id),
            expiration=expiration.isoformat(),
        )
        return existing

    def _needs_renewal(self, channel: WebhookChannel) -> bool:
        """A channel expiring within the renewal margin must be recreated."""
        margin = timedelta(seconds=settings.push_renewal_margin_seconds)
        return channel.expiration <= datetime.now(UTC) + margin

    @staticmethod
    def _parse_expiration_ms(raw: Any) -> datetime:
        """Google returns expiration as epoch milliseconds (string)."""
        try:
            return datetime.fromtimestamp(int(raw) / 1000, tz=UTC)
        except TypeError, ValueError, OverflowError, OSError:
            # Defensive: an unparseable expiration means "renew at next sync".
            return datetime.now(UTC)

    @staticmethod
    def _parse_instant(raw: Any) -> datetime:
        """Graph writes an instant; an unreadable one means « renew at next sync »."""
        try:
            return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            return datetime.now(UTC)

    @staticmethod
    def _parse_int(raw: Any) -> int | None:
        try:
            return int(raw)
        except TypeError, ValueError:
            return None
