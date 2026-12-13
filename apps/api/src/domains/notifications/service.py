"""
Service for FCM (Firebase Cloud Messaging) notifications.

Provides high-level operations for sending push notifications
and managing FCM tokens.
"""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import DELIVERY_RETRY_AFTER_DEFAULT_SECONDS, PUSH_RELAY_HANDLE_PREFIX
from src.core.field_names import FIELD_TOAST
from src.core.notification_privacy import PRIVATE_NOTIFICATION_MARKER, NotificationPrivacy
from src.domains.notifications.delivery_payload import (
    build_broadcast_message,
    build_message,
    classify_failure,
)
from src.domains.notifications.device_commands import (
    NotificationDeviceSnapshot,
    delete_notification_device,
)
from src.domains.notifications.models import UserFCMToken
from src.domains.notifications.ntfy_delivery import NtfyBatch, push_to_ntfy
from src.domains.notifications.preferences import push_data_flag
from src.domains.notifications.repository import FCMTokenRepository
from src.infrastructure.cache.user_channel import ChannelNotice
from src.infrastructure.external.push_relay_client import PushRelayClient

logger = structlog.get_logger(__name__)


def _is_permanently_invalid_token(exc: BaseException) -> bool:
    """Whether Firebase told us this token will never accept a message again.

    Classified on the exception TYPE, which is the contract Firebase publishes,
    never on the message text. The previous check searched the message for
    ``"unregistered"``, but ``messaging.UnregisteredError`` renders as
    ``NotRegistered`` — and ``"unregistered" not in "notregistered"``. The
    deactivation branch therefore never ran: production retried the SAME dead
    token 44 times over three days (2026-07-29 → 2026-08-05).

    Both cases are permanent and mean the same thing for us:

    * ``UnregisteredError`` — the app was uninstalled, or the token was rotated;
    * ``SenderIdMismatchError`` — the token belongs to another Firebase project,
      so it can never be delivered to by this sender.

    Everything else (quota, deadline, transport) is transient: treating it as
    permanent would silently mute a live device.
    """
    from firebase_admin import messaging

    return isinstance(exc, messaging.UnregisteredError | messaging.SenderIdMismatchError)


@dataclass
class FCMSendResult:
    """Result of sending an FCM notification."""

    success: bool
    message_id: str | None = None
    error: str | None = None
    token: str | None = None
    #: Set when the failure means the token must be deactivated. Carried as a
    #: verdict rather than re-derived by the caller, so the classification has a
    #: single implementation (see ``_is_permanently_invalid_token``).
    token_invalid: bool = False
    error_code: str | None = None
    retryable: bool = False
    retry_after_seconds: int = DELIVERY_RETRY_AFTER_DEFAULT_SECONDS


@dataclass
class FCMBatchResult:
    """Result of sending notifications to multiple tokens."""

    success_count: int
    failure_count: int
    results: list[FCMSendResult]


class FCMNotificationService:
    """
    Service for Firebase Cloud Messaging operations.

    Handles:
    - Token registration/management
    - Sending push notifications
    - Token validation and cleanup
    """

    def __init__(self, db: AsyncSession) -> None:
        """
        Initialize FCM notification service.

        Args:
            db: SQLAlchemy async session
        """
        self.db = db
        self.repository = FCMTokenRepository(db)
        self._firebase_app = None

    def _get_firebase_app(self) -> Any:
        """
        Get or initialize Firebase app (lazy loading).

        Returns:
            Firebase App instance
        """
        if self._firebase_app is not None:
            return self._firebase_app

        try:
            import firebase_admin
            from firebase_admin import credentials

            from src.core.config import settings

            # Check if already initialized
            try:
                self._firebase_app = firebase_admin.get_app()
            except ValueError:
                # Not initialized, create new app
                cred = credentials.Certificate(settings.firebase_credentials_path)
                self._firebase_app = firebase_admin.initialize_app(cred)

            return self._firebase_app

        except ImportError:
            logger.warning("firebase_admin not installed, FCM disabled")
            return None
        except Exception as e:
            logger.error("firebase_init_failed", error=str(e))
            return None

    # =========================================================================
    # Token Management
    # =========================================================================

    async def register_token(
        self,
        user_id: UUID,
        token: str,
        device_type: str,
        device_name: str | None = None,
    ) -> UserFCMToken:
        """
        Register an FCM token for a user.

        Args:
            user_id: User UUID
            token: FCM token from client
            device_type: Device type (android, ios, web)
            device_name: Optional device name

        Returns:
            Created or updated UserFCMToken
        """
        fcm_token = await self.repository.register_token(
            user_id=user_id,
            token=token,
            device_type=device_type,
            device_name=device_name,
        )

        logger.info(
            "fcm_token_registered",
            user_id=str(user_id),
            device_type=device_type,
            token_id=str(fcm_token.id),
        )

        return fcm_token

    async def unregister_token(self, token: str, user_id: UUID) -> bool:
        """
        Unregister an FCM token belonging to the given user.

        Args:
            token: FCM token to remove
            user_id: Owner of the token — enforced, not assumed

        Returns:
            True if token was removed
        """
        result = await self.repository.unregister_token(token, user_id)

        if result:
            logger.info("fcm_token_unregistered", user_id=str(user_id))

        return result

    async def get_user_tokens(self, user_id: UUID) -> list[UserFCMToken]:
        """
        Get all tokens for a user.

        Args:
            user_id: User UUID

        Returns:
            List of FCM tokens
        """
        return await self.repository.get_all_tokens_for_user(user_id)

    async def get_active_tokens(self, user_id: UUID) -> list[UserFCMToken]:
        """
        Get active tokens for a user.

        Args:
            user_id: User UUID

        Returns:
            List of active FCM tokens
        """
        return await self.repository.get_active_tokens_for_user(user_id)

    async def get_active_token_strings(self, user_ids: Sequence[UUID]) -> list[str]:
        """
        Get the active token strings of several users in one query.

        Args:
            user_ids: The users whose devices a batch reaches

        Returns:
            Their active FCM token strings
        """
        return await self.repository.get_active_token_strings(user_ids)

    async def delete_token_by_id(
        self,
        token_id: UUID,
        user_id: UUID,
        *,
        expected: NotificationDeviceSnapshot | None = None,
    ) -> bool:
        """
        Delete a token by ID (with user ownership check).

        Args:
            token_id: Token UUID
            user_id: User UUID (must own the token)

        Returns:
            True if token was deleted
        """
        result = await delete_notification_device(self.db, user_id, token_id, expected=expected)

        if result:
            logger.info(
                "fcm_token_deleted",
                token_id=str(token_id),
                user_id=str(user_id),
            )

        return result

    # =========================================================================
    # Notification Sending
    # =========================================================================

    async def send_to_user(
        self,
        user_id: UUID,
        title: str,
        body: str,
        data: dict | None = None,
        image_url: str | None = None,
        expires_at: datetime | None = None,
        urgent: bool = False,
    ) -> FCMBatchResult:
        """
        Send notification to all user's active devices, and to their ntfy topics.

        Every push of a person starts here, so ntfy is published to here, once (ADR-391):
        a publication a server accepted counts as delivered, like a push.

        Args:
            user_id: User UUID
            title: Notification title
            body: Notification body
            data: Optional data payload (``url``: the path the notification opens)
            image_url: Optional image URL
            expires_at: The instant the notification stops being true, if it
                names one: a device push does not outlive it.
            urgent: The person should see it now.

        Returns:
            FCMBatchResult with success/failure counts, ntfy's included
        """
        tokens = await self.get_active_tokens(user_id)

        if not tokens:
            # Push enrollment is optional; no device registered is an ordinary
            # unavailable channel, not a failed delivery attempt.
            logger.info("no_active_tokens", user_id=str(user_id))

        results = [
            await self._send_to_token(
                token=token.token,
                title=title,
                body=body,
                data=data,
                image_url=image_url,
                expires_at=expires_at,
                urgent=urgent,
            )
            for token in tokens
        ]
        ntfy = await self._publish_to_ntfy(user_id, title, body, data)

        # Every send first, every status write after (ADR-304): a token row
        # updated between two sends — or before a topic is published — stayed
        # locked while the next server was being reached.
        for token, result in zip(tokens, results, strict=True):
            if result.success:
                await self.repository.update_last_used(token.id)
            elif result.token_invalid:
                await self.repository.deactivate_token(token.token, result.error)

        fcm_success = sum(1 for r in results if r.success)
        success_count = fcm_success + ntfy.sent
        failure_count = len(results) - fcm_success + ntfy.failed

        logger.info(
            "fcm_batch_sent",
            user_id=str(user_id),
            success=success_count,
            failed=failure_count,
            ntfy_sent=ntfy.sent,
        )

        return FCMBatchResult(
            success_count=success_count,
            failure_count=failure_count,
            results=results,
        )

    @staticmethod
    async def _publish_to_ntfy(
        user_id: UUID, title: str, body: str, data: dict | None
    ) -> NtfyBatch:
        """The person's ntfy topics receive what the push shows (ADR-391).

        A topic that fails never unsays the devices: their pushes left, and a caller that saw
        an exception would send them again.
        """
        try:
            return await push_to_ntfy(
                user_id,
                title=title,
                body=body,
                click_path=(data or {}).get("url"),
                privacy=(
                    NotificationPrivacy.IN_APP_SENSITIVE
                    if (data or {}).get(PRIVATE_NOTIFICATION_MARKER) == "true"
                    else NotificationPrivacy.NORMAL
                ),
            )
        except Exception as error:
            logger.warning("ntfy_push_failed", error_type=type(error).__name__)
            return NtfyBatch()

    async def send_reminder_notification(
        self,
        user_id: UUID,
        title: str,
        body: str,
        reminder_id: str,
        *,
        snooze: Mapping[str, str] | None = None,
        toast: bool = True,
    ) -> FCMBatchResult:
        """
        Send a reminder notification.

        Args:
            user_id: User UUID
            title: Notification title
            body: Notification body (reminder content)
            reminder_id: Reminder UUID for tracking
            snooze: The fields that let a web push offer the postponement of the
                occurrence that rang (ADR-268 amendment 2026-11-16), or None.
            toast: Whether an open app shows it as a toast (ADR-406).

        Returns:
            FCMBatchResult
        """
        return await self.send_to_user(
            user_id=user_id,
            title=title,
            body=body,
            data={
                "type": ChannelNotice.REMINDER,
                "reminder_id": reminder_id,
                "click_action": "OPEN_CHAT",
                FIELD_TOAST: push_data_flag(toast),
                **(snooze or {}),
            },
        )

    async def send_to_device(
        self,
        *,
        token: str,
        title: str,
        body: str,
        data: dict[str, str],
        occurrence_key: str,
    ) -> FCMSendResult:
        """Send one detached device snapshot; never query, fan out or commit."""
        if not occurrence_key or len(occurrence_key) > 64:
            raise ValueError("Invalid notification occurrence")
        return await self._send_to_token(
            token=token, title=title, body=body, data=data, occurrence_key=occurrence_key
        )

    async def _send_to_token(
        self,
        token: str,
        title: str,
        body: str,
        data: dict | None = None,
        image_url: str | None = None,
        occurrence_key: str | None = None,
        expires_at: datetime | None = None,
        urgent: bool = False,
    ) -> FCMSendResult:
        """
        Send notification to a single FCM token.

        Args:
            token: FCM token
            title: Notification title
            body: Notification body
            data: Optional data payload
            image_url: Optional image URL
            occurrence_key: The thing said, collapsing its repeats on the device
            expires_at: The instant the push must not outlive, if any
            urgent: The person should see it now

        Returns:
            FCMSendResult
        """
        if token.startswith(PUSH_RELAY_HANDLE_PREFIX):
            return await self._wake_through_relay(token)

        app = self._get_firebase_app()

        if app is None:
            return FCMSendResult(
                success=False,
                error="Firebase not configured",
                error_code="TRANSPORT_UNAVAILABLE",
                retryable=True,
                token=token,
            )

        try:
            from firebase_admin import messaging

            message = build_message(
                token=token,
                title=title,
                body=body,
                data=data or {},
                image_url=image_url,
                occurrence=occurrence_key,
                expires_at=expires_at,
                urgent=urgent,
            )

            # Send message (messaging.send is a blocking HTTP call — keep it
            # off the event loop)
            response = await asyncio.to_thread(messaging.send, message)

            logger.debug(
                "fcm_message_sent",
                message_id=response,
            )

            return FCMSendResult(
                success=True,
                message_id=response,
                token=token,
            )

        except Exception as e:
            error_msg = str(e)
            token_invalid = _is_permanently_invalid_token(e)

            failure = classify_failure(e)
            logger.warning(
                "fcm_delivery_refused", error_type=type(e).__name__, error_code=failure.code
            )

            return FCMSendResult(
                success=False,
                error=error_msg,
                token=token,
                token_invalid=token_invalid,
                error_code=failure.code,
                retryable=failure.retryable,
                retry_after_seconds=failure.retry_after_seconds,
            )

    async def _wake_through_relay(self, token: str) -> FCMSendResult:
        """
        Notify a device this deployment cannot reach itself.

        The published iOS app belongs to one Apple Developer team, so only that
        team may push to it. A shell running against this server therefore
        registers a relay handle, and reaching it means asking the deployment
        that owns the app.

        Args:
            token: The stored token, still carrying its ``relay:`` prefix.

        Returns:
            The same result shape as a Firebase send, so callers need no branch
            of their own. ``token_invalid`` is set only when the relay says the
            handle can never work again — never on an outage of its own.
        """
        if not settings.push_relay_url:
            # Loud and named: the device is fine, one variable is missing, and
            # an operator reading this log knows exactly which.
            logger.error(
                "push_relay_not_configured",
                detail="a device registered through a wake relay, but PUSH_RELAY_URL is unset",
            )
            return FCMSendResult(
                success=False,
                error="push_relay_url_not_configured",
                error_code="TRANSPORT_UNAVAILABLE",
                retryable=True,
                token=token,
            )

        client = PushRelayClient(
            base_url=settings.push_relay_url,
            timeout=settings.push_relay_timeout_seconds,
        )
        result = await client.wake(token.removeprefix(PUSH_RELAY_HANDLE_PREFIX))

        return FCMSendResult(
            success=result.sent,
            error=result.error,
            token=token,
            token_invalid=result.should_forget_handle,
            error_code="DEVICE_INVALID" if result.should_forget_handle else "DELIVERY_ACK_UNKNOWN",
        )

    # =========================================================================
    # Token Cleanup
    # =========================================================================

    # =========================================================================
    # Multicast (Batch) Sending
    # =========================================================================

    def is_enabled(self) -> bool:
        """
        Check if FCM is enabled and configured.

        Returns:
            True if Firebase app is available
        """
        return self._get_firebase_app() is not None

    async def send_multicast(
        self,
        tokens: list[str],
        title: str,
        body: str,
        data: dict[str, str] | None = None,
    ) -> tuple[int, int]:
        """
        Send FCM notifications to multiple tokens in batch.

        Sends one message per token (send_multicast/send_each_for_multicast
        misbehave with some Firebase configs). Each messaging.send is a
        synchronous HTTP call, so it runs via asyncio.to_thread to keep the
        event loop responsive during broadcasts.

        Args:
            tokens: List of FCM token strings
            title: Notification title
            body: Notification body
            data: Optional data payload (values must be strings)

        Returns:
            Tuple of (success_count, failure_count)
        """
        if not tokens:
            return 0, 0

        app = self._get_firebase_app()
        if app is None:
            logger.warning("fcm_multicast_disabled")
            return 0, len(tokens)

        # Use individual send() calls like _send_to_token (proven to work)
        # send_multicast/send_each_for_multicast have issues with some Firebase configs
        from firebase_admin import messaging

        total_sent = 0
        total_failed = 0
        # Dead tokens met during a broadcast. This path used to merely SKIP their
        # log line, so a token the per-user path would have deactivated stayed
        # active here and was re-tried at every broadcast, forever.
        invalid_tokens: list[str] = []

        for token in tokens:
            try:
                message = build_broadcast_message(
                    token=token, title=title, body=body, data=data or {}
                )

                await asyncio.to_thread(messaging.send, message)
                total_sent += 1

            except Exception as e:
                total_failed += 1

                # Same classification as the per-user path, via the single
                # predicate: a dead token is an expected outcome, anything else
                # is a real failure worth a warning.
                if _is_permanently_invalid_token(e):
                    invalid_tokens.append(token)
                else:
                    logger.warning(
                        "fcm_send_failed",
                        token_prefix=token[:20] if token else "none",
                        error=str(e),
                        error_type=type(e).__name__,
                    )

        # Deactivate outside the send loop: one pass, and a repository failure
        # cannot cost a delivery that already succeeded. The failure is reported
        # rather than swallowed — a token that stays active is retried at every
        # broadcast, which is the defect this block exists to end.
        for dead_token in invalid_tokens:
            try:
                await self.repository.deactivate_token(dead_token, "permanently invalid token")
            except Exception as exc:
                logger.warning(
                    "fcm_token_deactivation_failed",
                    token_prefix=dead_token[:20] if dead_token else "none",
                    error=str(exc),
                    error_type=type(exc).__name__,
                )

        logger.debug(
            "fcm_multicast_completed",
            total_tokens=len(tokens),
            success=total_sent,
            failed=total_failed,
            deactivated=len(invalid_tokens),
        )

        return total_sent, total_failed
