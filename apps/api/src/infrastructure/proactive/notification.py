"""
Notification Dispatcher for Proactive Tasks.

Dispatches proactive notifications via all available channels:
- FCM Push (mobile + web)
- Redis Pub/Sub (SSE real-time)
- Conversation archive (historique)

Follows the established pattern from reminder_notification.py but
provides a generic, reusable interface for all proactive tasks.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import CHAT_DISCUSSION_LINK_TEMPLATE, PROACTIVE_MESSAGE_TYPE_PREFIX
from src.core.conversation_publication import return_publication
from src.core.conversation_target import ConversationOrigin
from src.core.field_names import (
    FIELD_CONVERSATION_ID,
    FIELD_FEEDBACK_ENABLED,
    FIELD_RUN_ID,
    FIELD_TARGET_ID,
    FIELD_TOAST,
)
from src.core.i18n import normalize_language
from src.core.llm_usage import LLMUsage
from src.domains.agents.display.plain_text import plain_text_for_notification
from src.domains.conversations.message_reads import declares_administration_notice
from src.domains.notifications.preferences import push_data_flag
from src.domains.shared.notification_events import NotificationEvent, is_administration_notice
from src.infrastructure.cache.user_channel import user_notifications_channel
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_channels import (
    channel_notification_errors_total,
    channel_notifications_sent_total,
)
from src.infrastructure.proactive.base import DeliveryTraits
from src.infrastructure.proactive.channel_decisions import (
    NotificationChannels,
    decide_channels,
    event_of_task_type,
    queue_notice,
)
from src.infrastructure.proactive.notification_email import (
    deliver_notification_email,
    usage_stamped_on,
)

logger = get_logger(__name__)


def with_discussion(metadata: dict[str, Any], discussion: UUID | None) -> dict[str, Any]:
    """The live event's metadata, naming the annex the notification went to.

    Main is never named: a view of Main opened without coordinates reads
    every notification that names no discussion as its own, and would ignore
    one that named Main by id (``useChatServerSync.syncNotification``).

    Args:
        metadata: The notification's metadata.
        discussion: The annex it was archived in, or None for Main.

    Returns:
        The metadata, with ``conversation_id`` only for an annex.
    """
    if discussion is None:
        return metadata
    return {**metadata, FIELD_CONVERSATION_ID: str(discussion)}


@dataclass
class NotificationResult:
    """
    Result of notification dispatch: what each channel answered.

    Whether the notification was DELIVERED has one reading,
    :attr:`durably_delivered`. The dispatcher used to compute a ``success`` that
    an SSE event alone made true, and three readers filed « delivered » on it
    (audit AC-003); a reader after something narrower reads the channel it means.

    Attributes:
        fcm_success: Number of successful FCM deliveries
        fcm_failed: Number of failed FCM deliveries
        sse_sent: Whether SSE was published
        archived: Whether the message was archived — committed, when the
            dispatcher commits it
        channel_sent: Number of channel messages sent (Telegram, etc.)
        conversation_id: Conversation ID where message was archived
        message_id: Message ID in conversation archive
        notice_posted: Whether the banner keeps it until read (ADR-406) — committed
            with the archive
        emailed: Whether it left as an e-mail from LIA's own mailbox (the mailbox
            answered that it did)
    """

    fcm_success: int = 0
    fcm_failed: int = 0
    sse_sent: bool = False
    archived: bool = False
    channel_sent: int = 0
    conversation_id: UUID | None = None
    message_id: UUID | None = None
    notice_posted: bool = False
    emailed: bool = False

    @property
    def durably_delivered(self) -> bool:
        """Whether the person can still find the notification later.

        Archived in the conversation, delivered as a push, sent on an external channel
        or as an e-mail. A live SSE event alone is not durable: it reaches an open tab
        or nobody (owner decision 2026-10-22, audit AC-003).
        """
        return self.archived or self.fcm_success > 0 or self.channel_sent > 0 or self.emailed


class NotificationNotDelivered(Exception):
    """A dispatch that had to be durable reached no durable channel.

    Raised by ``dispatch(..., require_durable=True)`` so that a consumer about to
    write a « delivered » state takes its existing failure path instead. Carries
    the result, and names in its message which channels answered — never the
    content.

    Attributes:
        result: The dispatch's verdict.
    """

    def __init__(self, result: NotificationResult) -> None:
        super().__init__(
            "notification not durably delivered "
            f"(archived={result.archived}, fcm_success={result.fcm_success}, "
            f"channel_sent={result.channel_sent}, emailed={result.emailed}, "
            f"sse_sent={result.sse_sent})"
        )
        self.result = result


async def send_notification_to_channels(
    user_id: UUID,
    title: str,
    body: str,
    task_type: str,
    target_id: str,
    *,
    language: str | None = None,
    reply_markup: dict | None = None,
) -> int:
    """
    Send notification to all active external channels (Telegram, etc.) for a user.

    This is the single entry point for channel dispatch, used by both
    NotificationDispatcher (proactive tasks) and reminder_notification. The
    bindings are read in a session of their own, closed before any channel is
    called (ADR-304): it used to read them on its caller's session and keep
    that transaction open for every message sent.

    Args:
        user_id: User UUID
        title: Notification title
        body: The full content, as the chat shows it: each channel's sender
            draws it and splits it (Telegram lot 3 — flattened here, it lost
            its bold, its quotes and its links)
        task_type: Task type for data payload (e.g., "interest", "reminder")
        target_id: Target ID for tracking
        language: The person's language (default: the declared language)
        reply_markup: The buttons the notification carries on a channel that
            draws an inline keyboard (Telegram), e.g. a fired reminder's
            « later » (ADR-268 amendment 2026-11-16); None for none

    Returns:
        Number of successfully sent channel messages
    """
    from src.domains.channels.repository import UserChannelBindingRepository
    from src.infrastructure.database.session import get_db_context

    async with get_db_context() as db:
        bindings = await UserChannelBindingRepository(db).get_active_for_user(user_id)

    if not bindings:
        return 0

    sent = 0
    for binding in bindings:
        try:
            success = await _send_to_channel(
                channel_type=binding.channel_type,
                channel_user_id=binding.channel_user_id,
                title=title,
                body=body,
                task_type=task_type,
                target_id=target_id,
                language=language,
                reply_markup=reply_markup,
            )
            if success:
                sent += 1
                channel_notifications_sent_total.labels(
                    channel_type=binding.channel_type,
                    task_type=task_type,
                ).inc()
        except Exception as e:
            channel_notification_errors_total.labels(
                channel_type=binding.channel_type,
                error_type=type(e).__name__,
            ).inc()
            logger.warning(
                "channel_send_failed",
                channel_type=binding.channel_type,
                channel_user_id=binding.channel_user_id[:8],
                user_id=str(user_id),
                error=str(e),
            )

    return sent


async def _send_to_channel(
    channel_type: str,
    channel_user_id: str,
    title: str,
    body: str,
    task_type: str,
    target_id: str,
    language: str | None = None,
    reply_markup: dict | None = None,
) -> bool:
    """
    Send notification to a specific channel binding.

    Routes to the correct sender based on channel_type.
    New channel types (Discord, WhatsApp, etc.) should be added here.
    """
    from src.core.constants import CHANNEL_TYPE_TELEGRAM

    if channel_type == CHANNEL_TYPE_TELEGRAM:
        from src.infrastructure.channels.telegram.sender import TelegramSender

        sender = TelegramSender()
        return await sender.send_notification(
            channel_user_id=channel_user_id,
            title=title,
            body=body,
            data={
                "type": task_type,
                FIELD_TARGET_ID: target_id,
            },
            language=language,
            reply_markup=reply_markup,
        )

    logger.warning(
        "channel_type_unsupported",
        channel_type=channel_type,
    )
    return False


class NotificationDispatcher:
    """
    Dispatches proactive notifications via all available channels.

    Channels:
    1. FCM Push (mobile + web) - if tokens registered
    2. Redis Pub/Sub (SSE real-time) - for connected clients
    3. Conversation archive (historique) - for persistence and UI
    4. External channels (Telegram, etc.) - if bindings exist
    5. E-mail from LIA's own mailbox - if the person switched the event to it

    Usage:
        >>> dispatcher = NotificationDispatcher()
        >>> result = await dispatcher.dispatch(
        ...     user=user,
        ...     content="Here's an interesting fact about...",
        ...     task_type="interest",
        ...     target_id=str(interest.id),
        ...     metadata={"source": "brave", "citations": ["https://..."]},
        ...     db=db,
        ... )
    """

    def __init__(
        self,
        fcm_enabled: bool = True,
        sse_enabled: bool = True,
        archive_enabled: bool = True,
        channel_enabled: bool | None = None,
    ):
        """
        Initialize notification dispatcher.

        Args:
            fcm_enabled: Whether to send FCM push notifications
            sse_enabled: Whether to publish to Redis for SSE
            archive_enabled: Whether to archive in conversation
            channel_enabled: Whether to send via external channels (Telegram, etc.)
                If None, auto-detects from settings.channels_enabled.
        """
        self.fcm_enabled = fcm_enabled
        self.sse_enabled = sse_enabled
        self.archive_enabled = archive_enabled
        if channel_enabled is None:
            self.channel_enabled = getattr(settings, "channels_enabled", False)
        else:
            self.channel_enabled = channel_enabled

    async def dispatch(
        self,
        user: Any,
        content: str,
        task_type: str,
        target_id: str,
        metadata: dict[str, Any],
        db: AsyncSession,
        title: str | None = None,
        run_id: str | None = None,
        commit_before_notification: bool = True,
        push_enabled: bool = True,
        require_durable: bool = False,
        archive_conversation_id: UUID | None = None,
        origin: ConversationOrigin | None = None,
        delivery: DeliveryTraits | None = None,
    ) -> NotificationResult:
        """
        Dispatch notification via all enabled channels.

        Args:
            user: User model instance
            content: Notification content
            task_type: Task type identifier (e.g., "interest", "birthday")
            target_id: Target identifier for tracking
            metadata: Additional metadata for the notification
            db: Database session
            title: Optional notification title (defaults to localized title)
            run_id: Optional run_id for token tracking linkage
            commit_before_notification: If True (default), commits the archived message
                before sending FCM/SSE. Prevents race condition where user clicks
                FCM notification before message is visible in database.
            push_enabled: Whether to send push notifications (FCM, Telegram).
                When False, only archive + SSE are used. Defaults to True.
            require_durable: The caller writes a durable « delivered » state
                from this dispatch: raise unless it was archived, pushed or sent
                on an external channel (``NotificationResult.durably_delivered``).
            archive_conversation_id: A conversation already established by an atomic
                caller. Avoids get-or-create's internal commit inside its transaction.
            origin: The discussion generation the act this notification
                returns from began in (a call, a meeting import): it is archived
                there while that generation lives, else in Main, and the live
                event and the push name the annex. None: the current Main.
            delivery: What the notification asks of the push beyond its words
                — an expiry, an urgency. None: the push's defaults.

        Returns:
            NotificationResult with dispatch status for each channel

        Raises:
            NotificationNotDelivered: ``require_durable`` was set and no durable
                channel delivered the notification.
        """
        result = NotificationResult()
        language = normalize_language(getattr(user, "language", None))
        if title is None:
            title = self._get_localized_title(task_type, language)
        full_metadata = self._full_metadata(task_type, target_id, metadata, run_id)
        # The person's switches for this event (ADR-406), read once: they govern
        # the push, the banner and the toast of this one notification.
        channels = await self._resolve_channels(db, user.id, task_type)
        push = channels.push_allowed(push_enabled)

        # CRITICAL: archive FIRST (and commit), then the external notifications:
        # the message must exist before a push can be clicked.
        if self.archive_enabled:
            await self._archive_step(
                result,
                channels,
                user=user,
                content=content,
                metadata=full_metadata,
                db=db,
                conversation_id=archive_conversation_id,
                origin=origin,
                commit=commit_before_notification,
            )
        # The annex the notification returns to, when it is not Main: named by
        # the live event and opened by the push.
        discussion = await self._annex_of(db, user.id, origin)
        if self.fcm_enabled and push:
            await self._push_step(
                result,
                user=user,
                title=title,
                content=content,
                task_type=task_type,
                target_id=target_id,
                db=db,
                run_id=run_id,
                discussion=discussion,
                toast=channels.toast,
                delivery=delivery,
            )
        if self.sse_enabled:
            await self._live_step(
                result,
                user_id=user.id,
                content=content,
                title=title,
                task_type=task_type,
                target_id=target_id,
                metadata=with_discussion(full_metadata, discussion),
                toast=channels.toast,
            )
        if self.channel_enabled and push:
            await self._channels_step(
                result,
                user_id=user.id,
                title=title,
                content=content,
                task_type=task_type,
                target_id=target_id,
                language=language,
            )
        # The fourth channel, switched on its own: LIA's own mailbox. The caller's veto
        # is on everything that leaves the app, an e-mail included.
        if push_enabled and channels.email_allowed:
            # A proactive run is billed AFTER this dispatch: its cost row is not written
            # yet, and the figures its message states are what the e-mail can say.
            result.emailed = await self._send_email(
                user.id, title, content, run_id, language, usage_stamped_on(metadata)
            )
        logger.info(
            "proactive_notification_dispatched",
            task_type=task_type,
            user_id=str(user.id),
            target_id=target_id[:12] if target_id else None,
            durably_delivered=result.durably_delivered,
            fcm_success=result.fcm_success,
            fcm_failed=result.fcm_failed,
            sse_sent=result.sse_sent,
            archived=result.archived,
            channel_sent=result.channel_sent,
            notice_posted=result.notice_posted,
            emailed=result.emailed,
            push_withheld=push_enabled and not push,
        )
        if require_durable and not result.durably_delivered:
            raise NotificationNotDelivered(result)
        return result

    @staticmethod
    def _full_metadata(
        task_type: str, target_id: str, metadata: dict[str, Any], run_id: str | None
    ) -> dict[str, Any]:
        """The archived message's metadata, as the live event and the chat read it."""
        full_metadata = {
            "type": f"{PROACTIVE_MESSAGE_TYPE_PREFIX}{task_type}",
            FIELD_TARGET_ID: target_id,
            FIELD_FEEDBACK_ENABLED: settings.proactive_feedback_enabled,
            "sent_at": datetime.now(UTC).isoformat(),
            **metadata,
        }
        if run_id:
            full_metadata[FIELD_RUN_ID] = run_id
        return full_metadata

    async def _resolve_channels(
        self, db: AsyncSession, user_id: UUID, task_type: str
    ) -> NotificationChannels:
        """The person's channels for this notification's event (ADR-406).

        Args:
            db: The caller's session (read only).
            user_id: The account notified.
            task_type: The producer's task type.

        Returns:
            The channels the notification takes (the defaults when unreadable).
        """
        return await decide_channels(db, user_id, event_of_task_type(task_type))

    async def _queue_notice(
        self, db: AsyncSession, user_id: UUID, event: NotificationEvent, message_id: UUID
    ) -> bool:
        """Queue the banner's notice beside the archived message, in its transaction.

        Args:
            db: The session that archived the message.
            user_id: The account notified.
            event: The event it speaks for.
            message_id: The archived message.

        Returns:
            True when a new notice was queued. A notice that cannot be written rolls
            back to its savepoint: it never costs the archive beside it.
        """
        return await queue_notice(db, user_id=user_id, event=event, message_id=message_id)

    async def _archive_step(
        self,
        result: NotificationResult,
        channels: NotificationChannels,
        *,
        user: Any,
        content: str,
        metadata: dict[str, Any],
        db: AsyncSession,
        conversation_id: UUID | None,
        origin: ConversationOrigin | None,
        commit: bool,
    ) -> None:
        """Archive the message (and its banner notice), then commit when asked.

        The notice joins the archive's transaction: both are kept or neither. Recorded
        only once committed: a failed commit kept no row, and « archived » is what
        ``durably_delivered`` trusts (audit AC-003). Without the commit, the rows join
        the caller's transaction.
        """
        try:
            archived = await self._archive_message(
                user=user,
                content=content,
                metadata=metadata,
                db=db,
                conversation_id=conversation_id,
                origin=origin,
                # The instance's own notices to its operator are no exchange (ADR-416): by
                # the event they speak for, or because this one declares itself.
                administration_notice=(
                    is_administration_notice(channels.event)
                    or declares_administration_notice(metadata)
                ),
            )
            message_id = archived.get("message_id")
            queued = False
            if archived.get("archived") and channels.queues_notice and message_id is not None:
                assert channels.event is not None  # queues_notice says so
                queued = await self._queue_notice(db, user.id, channels.event, message_id)
            if commit:
                await db.commit()
            result.archived = archived.get("archived", False)
            result.conversation_id = archived.get("conversation_id")
            result.message_id = message_id
            result.notice_posted = queued
        except Exception as e:
            logger.warning(
                "proactive_archive_failed",
                task_type=metadata.get("type"),
                user_id=str(user.id),
                error_type=type(e).__name__,
            )

    async def _push_step(
        self,
        result: NotificationResult,
        *,
        user: Any,
        title: str,
        content: str,
        task_type: str,
        target_id: str,
        db: AsyncSession,
        run_id: str | None,
        discussion: UUID | None,
        toast: bool,
        delivery: DeliveryTraits | None = None,
    ) -> None:
        """Push the notification to the person's devices and ntfy topics; never raises."""
        try:
            fcm_result = await self._send_fcm(
                user=user,
                title=title,
                body=self._truncate_for_notification(plain_text_for_notification(content)),
                task_type=task_type,
                target_id=target_id,
                db=db,
                run_id=run_id,
                discussion=discussion,
                toast=toast,
                delivery=delivery,
            )
            result.fcm_success = fcm_result.get("success", 0)
            result.fcm_failed = fcm_result.get("failed", 0)
        except Exception as e:
            logger.warning(
                "proactive_fcm_failed",
                task_type=task_type,
                user_id=str(user.id),
                error_type=type(e).__name__,
            )

    async def _live_step(
        self,
        result: NotificationResult,
        *,
        user_id: UUID,
        content: str,
        title: str,
        task_type: str,
        target_id: str,
        metadata: dict[str, Any],
        toast: bool,
    ) -> None:
        """Say the notification to the open tabs (SSE); never raises."""
        try:
            await self._publish_sse(
                user_id=user_id,
                content=content,
                title=title,
                task_type=task_type,
                target_id=target_id,
                metadata=metadata,
                toast=toast,
            )
            result.sse_sent = True
        except Exception as e:
            logger.warning(
                "proactive_sse_failed",
                task_type=task_type,
                user_id=str(user_id),
                error_type=type(e).__name__,
            )

    async def _channels_step(
        self,
        result: NotificationResult,
        *,
        user_id: UUID,
        title: str,
        content: str,
        task_type: str,
        target_id: str,
        language: str,
    ) -> None:
        """Send the notification on the external channels (Telegram…); never raises."""
        try:
            result.channel_sent = await self._send_channels(
                user_id=user_id,
                title=title,
                # The content as the chat shows it: each channel draws it
                # (Telegram's one door, ``telegram_answer_html``).
                body=content,
                task_type=f"{PROACTIVE_MESSAGE_TYPE_PREFIX}{task_type}",
                target_id=target_id,
                language=language,
            )
        except Exception as e:
            logger.warning(
                "proactive_channels_failed",
                task_type=task_type,
                user_id=str(user_id),
                error_type=type(e).__name__,
            )

    async def _send_email(
        self,
        user_id: UUID,
        title: str,
        body: str,
        run_id: str | None,
        language: str,
        usage_at_send: LLMUsage | None,
    ) -> bool:
        """Send the notification as an e-mail from LIA's own mailbox; never raises.

        Args:
            user_id: The account notified.
            title: The notification's title: the e-mail's subject.
            body: What it says, as the chat shows it.
            run_id: The run whose cost the e-mail states, when it has one.
            language: The account's language.
            usage_at_send: The figures the notification's message states, when its run
                is billed after this dispatch; None: the run's own cost row is read.

        Returns:
            Whether the mailbox answered that the e-mail left.
        """
        return await deliver_notification_email(
            user_id,
            title=title,
            body=body,
            run_id=run_id,
            language=language,
            usage_at_send=usage_at_send,
        )

    async def _send_fcm(
        self,
        user: Any,
        title: str,
        body: str,
        task_type: str,
        target_id: str,
        db: AsyncSession,
        run_id: str | None = None,
        discussion: UUID | None = None,
        toast: bool = True,
        delivery: DeliveryTraits | None = None,
    ) -> dict[str, int]:
        """
        Send FCM push notification.

        The data payload must describe the SAME card as the archived message:
        the client rebuilds the card's metadata from whichever road arrived
        first, so a field present on one side and absent (or different) on the
        other produces two cards for one notification.

        Args:
            user: User model instance
            title: Notification title
            body: Notification body (truncated)
            task_type: Task type for data payload
            target_id: Target ID for tracking
            db: Database session
            run_id: Token-tracking run of this notification. Carried so a
                verdict given on a push-built card can name the notification it
                is about — both to record it in the audit trail and to lock
                only that card. Omitted from the payload when absent rather
                than sent empty: an empty string is a value the client would
                forward as a run_id.
            discussion: The annex the notification went to: the push opens
                it (``url``, followed by the service worker). None: the chat.
            toast: Whether an open app shows it as a toast (ADR-406): the push
                received in the foreground obeys the same choice as the live event.
            delivery: An expiry the push must not outlive, and whether it is
                urgent; None asks the push service for its defaults.

        Returns:
            Dict with success/failed counts
        """
        from src.domains.notifications.service import FCMNotificationService

        fcm_service = FCMNotificationService(db)

        # FCM data values must be strings — a transport constraint, not a
        # licence to answer differently from the archive. `feedback_enabled`
        # was hardcoded "true" here while the archived metadata read the
        # setting, so a disabled product feature still shipped its buttons.
        data: dict[str, str] = {
            "type": f"{PROACTIVE_MESSAGE_TYPE_PREFIX}{task_type}",
            FIELD_TARGET_ID: target_id,
            FIELD_FEEDBACK_ENABLED: str(settings.proactive_feedback_enabled).lower(),
            FIELD_TOAST: push_data_flag(toast),
            "click_action": "OPEN_CHAT",
        }
        if run_id:
            data[FIELD_RUN_ID] = run_id
        if discussion is not None:
            # The card's metadata names its annex on both halves (with_discussion).
            data[FIELD_CONVERSATION_ID] = str(discussion)
            data["url"] = CHAT_DISCUSSION_LINK_TEMPLATE.format(conversation_id=discussion)

        traits: dict[str, Any] = (
            {}
            if delivery is None
            else {"expires_at": delivery.expires_at, "urgent": delivery.urgent}
        )
        fcm_result = await fcm_service.send_to_user(
            user_id=user.id,
            title=title,
            body=body,
            data=data,
            **traits,
        )

        return {
            "success": fcm_result.success_count,
            "failed": fcm_result.failure_count,
        }

    async def _publish_sse(
        self,
        user_id: UUID,
        content: str,
        title: str,
        task_type: str,
        target_id: str,
        metadata: dict[str, Any],
        toast: bool = True,
    ) -> None:
        """
        Publish notification to Redis for SSE real-time delivery.

        Args:
            user_id: User UUID
            content: Full notification content
            title: Notification title
            task_type: Task type identifier
            target_id: Target identifier
            metadata: Full metadata dict
            toast: Whether the open app shows it as a toast (ADR-406)
        """
        from src.infrastructure.cache.redis import get_redis_cache

        redis = await get_redis_cache()
        if not redis:
            logger.warning(
                "proactive_sse_redis_unavailable",
                user_id=str(user_id),
                task_type=task_type,
            )
            return

        channel = user_notifications_channel(user_id)
        payload = {
            "type": f"{PROACTIVE_MESSAGE_TYPE_PREFIX}{task_type}",
            "content": content,
            "title": title,
            FIELD_TARGET_ID: target_id,
            "metadata": metadata,
            FIELD_TOAST: toast,
            "timestamp": datetime.now(UTC).isoformat(),
        }

        await redis.publish(
            channel,
            json.dumps(payload, ensure_ascii=False),
        )

        logger.debug(
            "proactive_sse_published",
            user_id=str(user_id),
            task_type=task_type,
            channel=channel,
        )

    async def _send_channels(
        self,
        user_id: UUID,
        title: str,
        body: str,
        task_type: str,
        target_id: str,
        language: str,
    ) -> int:
        """Delegate to module-level send_notification_to_channels()."""
        return await send_notification_to_channels(
            user_id=user_id,
            title=title,
            body=body,
            task_type=task_type,
            target_id=target_id,
            language=language,
        )

    async def _archive_message(
        self,
        user: Any,
        content: str,
        metadata: dict[str, Any],
        db: AsyncSession,
        conversation_id: UUID | None = None,
        origin: ConversationOrigin | None = None,
        *,
        administration_notice: bool = False,
    ) -> dict[str, Any]:
        """
        Archive notification message in conversation.

        Args:
            user: User model instance
            content: Message content
            metadata: Message metadata
            db: Database session
            conversation_id: Existing conversation, when the caller owns atomicity.
            origin: The generation the act began in; None for the current Main.
            administration_notice: The notification is a notice of the instance's
                administration: archived and shown, never kept as an exchange (ADR-416).

        Returns:
            Dict with archived status, conversation_id, message_id
        """
        from src.domains.conversations.service import ConversationService

        conv_service = ConversationService()

        # Get or create conversation
        if conversation_id is None:
            await conv_service.get_or_create_conversation(user.id, db, language=user.language)
        else:
            existing = await conv_service.get_active_conversation(user.id, db)
            if existing is None or existing.id != conversation_id:
                raise ValueError("The archive conversation must belong to the notification owner")

        # Archive the proactive message: in the generation its act began in
        # while it lives, else in the current Main.
        message = await conv_service.archive_message(
            conversation_id=return_publication(user.id, origin),
            role="assistant",
            content=content,
            metadata=metadata,
            db=db,
            administration_notice=administration_notice,
        )
        conversation_id = message.conversation_id
        run_id = metadata.get(FIELD_RUN_ID)
        if isinstance(run_id, str) and run_id:
            # The run's bill joins the discussion its words were just written
            # in, when its spend began outside any (a call's lookups and
            # synthesis, a meeting's processing): its bubble shows the cost
            # there, and that discussion's totals count it.
            from src.domains.conversations.run_bills import attach_run_bill

            await attach_run_bill(
                db, owner_id=user.id, run_id=run_id, conversation_id=conversation_id
            )

        # Commit is handled by caller (ProactiveTaskRunner)

        logger.debug(
            "proactive_message_archived",
            user_id=str(user.id),
            conversation_id=str(conversation_id),
            message_id=str(message.id),
        )

        return {
            "archived": True,
            "conversation_id": conversation_id,
            "message_id": message.id,
        }

    async def _annex_of(
        self, db: AsyncSession, owner_id: UUID, origin: ConversationOrigin | None
    ) -> UUID | None:
        """The annex a notification returns to, while its generation lives; else None."""
        if origin is None:
            return None
        from src.domains.conversations.publication_repository import (
            ConversationPublicationRepository,
        )

        return await ConversationPublicationRepository(db).secondary_origin(owner_id, origin)

    def _get_localized_title(self, task_type: str, language: str) -> str:
        """
        Get localized notification title for task type.

        Delegates to the centralized ProactiveMessages (i18n systemic rule).
        The previous inline table was keyed "zh" while User.language is
        backend-canonical "zh-CN" — Chinese users silently got English titles.

        Args:
            task_type: Task type identifier
            language: Backend-canonical user language code (e.g. "zh-CN")

        Returns:
            Localized title string
        """
        from src.core.i18n_proactive import ProactiveMessages

        return ProactiveMessages.notification_title(task_type, language)

    def _truncate_for_notification(self, text: str, max_length: int | None = None) -> str:
        """
        Truncate text for notification body (push notifications have limits).

        Args:
            text: Full text content
            max_length: Maximum length (uses settings.proactive_notification_max_length if not provided)

        Returns:
            Truncated text with ellipsis if needed
        """
        if max_length is None:
            max_length = settings.proactive_notification_max_length
        if len(text) <= max_length:
            return text
        return text[: max_length - 3] + "..."
