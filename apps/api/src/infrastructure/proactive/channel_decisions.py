"""How a delivery chain applies the person's per-event channels (ADR-406).

The five chains (the dispatcher, the reminders, the proactive discussions, the SMS,
the routines) ask the ONE policy door (``channels_for``) and read its answer through
this view: whether the push may leave (the caller's own veto still wins), whether a
notice is queued in the banner, the toast flag every live event and push carries, and
whether the notification leaves as an e-mail from LIA's own mailbox too.

A task type the registry does not declare is refused outside production (the guard
reads every producer, so the refusal is a bug to fix before it ships); in production
the notification still leaves — pushed and said live as its caller decides, never
queued — and the gap is logged as an error: a notification is never lost to a
missing declaration.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.notifications.channel_policy import OUTSIDE_GRID_CHOICE, channels_for
from src.domains.notifications.notices import post_notice
from src.domains.notifications.preferences import ChannelChoice, choice_from
from src.domains.shared.notification_events import (
    NotificationChannel,
    NotificationEvent,
    UndeclaredNotificationTaskTypeError,
    event_for_task_type,
)
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_registry import (
    notification_channel_withheld_total,
)

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class NotificationChannels:
    """The channels one notification takes, as the person switched them.

    Attributes:
        event: The event it speaks for; None for one declared outside the grid.
        choice: The person's three switches for it, the instance's banner switch applied.
    """

    event: NotificationEvent | None
    choice: ChannelChoice

    def push_allowed(self, caller_allows: bool = True) -> bool:
        """Whether the push (devices, the iOS relay, ntfy, Telegram) may leave.

        Args:
            caller_allows: The caller's own decision (a voice session's closing word
                is never pushed): its veto always wins.

        Returns:
            True when both the caller and the person allow it.
        """
        return caller_allows and self.choice.push

    @property
    def queues_notice(self) -> bool:
        """Whether the banner keeps the notification until it is read."""
        return self.event is not None and self.choice.banner

    @property
    def toast(self) -> bool:
        """Whether the open app shows it as a toast."""
        return self.choice.toast

    @property
    def email_allowed(self) -> bool:
        """Whether it leaves as an e-mail from LIA's own mailbox, too.

        Only an event of the grid the person switched to e-mail, while their mailbox for
        LIA is active (the policy door already read both).
        """
        return self.event is not None and self.choice.email


def event_of_task_type(task_type: str) -> NotificationEvent | None:
    """The event a dispatcher task type speaks for, never losing a notification.

    Args:
        task_type: The producer's task type.

    Returns:
        The event, or None (declared outside the grid, or undeclared in production).

    Raises:
        UndeclaredNotificationTaskTypeError: An undeclared task type outside production.
    """
    try:
        return event_for_task_type(task_type)
    except UndeclaredNotificationTaskTypeError:
        if not settings.is_production:
            raise
        logger.error("notification_task_type_undeclared", task_type=task_type)
        return None


def _count_withheld(event: NotificationEvent | None, choice: ChannelChoice) -> None:
    """Count each channel the person's grid withheld from one notification.

    Only the person's own choices: the banner an instance does not offer is withheld from
    everyone, and counting it would drown what people switched off. The e-mail is off
    until someone switches it ON: its absence is no choice, and is never counted.
    """
    if event is None:
        return
    for channel in NotificationChannel:
        if channel is NotificationChannel.EMAIL:
            continue
        if channel is NotificationChannel.BANNER and not settings.notification_banner_enabled:
            continue
        if not choice.allows(channel):
            notification_channel_withheld_total.labels(
                event=event.value, channel=channel.value
            ).inc()


async def decide_channels(
    db: AsyncSession, user_id: UUID, event: NotificationEvent | None
) -> NotificationChannels:
    """The channels of one notification, read on the caller's session.

    The read runs inside a SAVEPOINT, so a failure never aborts the caller's
    transaction (the archive beside it); and switches that cannot be read mean the
    defaults — every channel on — because a notification is never lost to them.

    Args:
        db: The caller's session (read only).
        user_id: The account notified.
        event: The event, or None outside the grid.

    Returns:
        The channels the notification takes.
    """
    try:
        async with db.begin_nested():
            choice = await channels_for(db, user_id, event)
    except _UNREADABLE as error:
        _log_unreadable(user_id, event, error)
        choice = _default_choice(event)
    _count_withheld(event, choice)
    return NotificationChannels(event=event, choice=choice)


async def decide_channels_now(user_id: UUID, event: NotificationEvent) -> NotificationChannels:
    """The channels of one notification, read on a short session of its own.

    For a chain that holds no session when it decides (ADR-304: none is held across
    a network call): the read ends before any transport is reached. Unreadable
    switches (the database unreachable) mean the defaults, as above.

    Args:
        user_id: The account notified.
        event: The event.

    Returns:
        The channels the notification takes.
    """
    try:
        async with get_db_context() as db:
            choice = await channels_for(db, user_id, event)
    except _UNREADABLE as error:
        _log_unreadable(user_id, event, error)
        choice = _default_choice(event)
    _count_withheld(event, choice)
    return NotificationChannels(event=event, choice=choice)


#: What « the switches could not be read » looks like: the database or its transport.
_UNREADABLE = (SQLAlchemyError, OSError, TimeoutError)


def _default_choice(event: NotificationEvent | None) -> ChannelChoice:
    return choice_from(None, event) if event is not None else OUTSIDE_GRID_CHOICE


def _log_unreadable(user_id: UUID, event: NotificationEvent | None, error: BaseException) -> None:
    logger.warning(
        "notification_channels_unreadable",
        notification_event=event.value if event is not None else None,
        user_id=str(user_id),
        error_type=type(error).__name__,
    )


async def queue_notice(
    db: AsyncSession,
    *,
    user_id: UUID,
    event: NotificationEvent,
    message_id: UUID | None = None,
    sms_message_id: UUID | None = None,
) -> bool:
    """Queue the banner's notice beside its record, never at the record's expense.

    The notice joins the record's transaction inside a SAVEPOINT: a notice that
    cannot be written rolls back alone, and the archived message or the stored SMS
    stays (a banner is a reminder of the record, never a condition of it).

    Args:
        db: The session that wrote the record.
        user_id: The account the notice waits for.
        event: What it is about.
        message_id: The chat message it points at.
        sms_message_id: The received SMS it points at.

    Returns:
        True when a new notice was queued.
    """
    try:
        async with db.begin_nested():
            return await post_notice(
                db,
                user_id=user_id,
                event=event,
                message_id=message_id,
                sms_message_id=sms_message_id,
            )
    except SQLAlchemyError as error:
        logger.warning(
            "notification_notice_not_queued",
            notification_event=event.value,
            user_id=str(user_id),
            error_type=type(error).__name__,
        )
        return False


__all__ = [
    "NotificationChannels",
    "decide_channels",
    "decide_channels_now",
    "event_of_task_type",
    "queue_notice",
]
