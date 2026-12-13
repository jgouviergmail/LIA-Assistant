"""The banner's page: the newest unread notices and their exact total, in ONE read (ADR-406).

The page and its total come from the same filtered statement (a window count), so the
figure the banner shows is the figure of the rows it can browse (ADR-185). A chat
notice reads as its message, flattened to plain text through the notification door
(``plain_text_for_notification``) and bounded; an SMS notice carries no text: the web
reads the SMS through its own route, which holds the SMS read authority and the
sender's resolved name.

Only what the chat shows is read: a hidden row (an out-of-turn run's synthetic
question, ADR-276) is never a notice's preview, and a message is read only from a
conversation of the account asking.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import NOTIFICATION_NOTICE_PREVIEW_MAX_CHARS
from src.core.conversation_target import ConversationKind
from src.core.notification_privacy import PRIVATE_NOTIFICATION_MARKER
from src.domains.agents.display.plain_text import plain_text_for_notification
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.notifications.models import NotificationNotice
from src.domains.notifications.notice_schemas import (
    ChatNoticeTarget,
    NoticePage,
    NoticeSnooze,
    NoticeView,
    SmsNoticeTarget,
)
from src.domains.shared.notification_events import NotificationEvent

_KNOWN_EVENTS = tuple(event.value for event in NotificationEvent)


def _snooze(metadata: Mapping[str, Any], now: datetime) -> NoticeSnooze | None:
    """A reminder occurrence still open to « later », read defensively from its message."""
    try:
        firing_id = UUID(str(metadata["firing_id"]))
        until = datetime.fromisoformat(str(metadata["snoozable_until"]))
    except KeyError, ValueError:
        return None
    if until.tzinfo is None or until <= now:
        return None
    return NoticeSnooze(
        firing_id=firing_id, until=until, short_minutes=settings.reminder_snooze_short_minutes
    )


def _chat_view(row: Row[Any], notice: NotificationNotice, now: datetime) -> NoticeView:
    text = plain_text_for_notification(row.content or "")
    metadata: Mapping[str, Any] = row.message_metadata or {}
    return NoticeView(
        id=notice.id,
        event=NotificationEvent(notice.event),
        created_at=notice.created_at,
        preview=text[:NOTIFICATION_NOTICE_PREVIEW_MAX_CHARS],
        preview_truncated=len(text) > NOTIFICATION_NOTICE_PREVIEW_MAX_CHARS,
        sensitive=metadata.get(PRIVATE_NOTIFICATION_MARKER) is True,
        target=ChatNoticeTarget(
            kind="chat",
            conversation_id=row.conversation_id,
            main=row.conversation_kind == ConversationKind.MAIN,
            message_id=row.message_id,
            message_created_at=row.message_created_at,
        ),
        snooze=_snooze(metadata, now),
    )


def _sms_view(notice: NotificationNotice) -> NoticeView:
    assert notice.sms_message_id is not None  # the one-target CHECK guarantees it
    return NoticeView(
        id=notice.id,
        event=NotificationEvent(notice.event),
        created_at=notice.created_at,
        preview=None,
        preview_truncated=False,
        sensitive=False,
        target=SmsNoticeTarget(kind="sms", message_id=notice.sms_message_id),
    )


async def read_notices(db: AsyncSession, user_id: UUID, *, limit: int) -> NoticePage:
    """The account's newest unread notices, with the exact total.

    Args:
        db: A session to read with.
        user_id: The account asking.
        limit: How many notices the page holds.

    Returns:
        The page, newest first, its total, and the read's instant.
    """
    as_of = datetime.now(UTC)
    statement = (
        select(
            NotificationNotice,
            ConversationMessage.id.label("message_id"),
            ConversationMessage.content,
            ConversationMessage.message_metadata,
            ConversationMessage.created_at.label("message_created_at"),
            Conversation.id.label("conversation_id"),
            Conversation.kind.label("conversation_kind"),
            func.count().over().label("total"),
        )
        .outerjoin(ConversationMessage, ConversationMessage.id == NotificationNotice.message_id)
        .outerjoin(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .where(
            NotificationNotice.user_id == user_id,
            NotificationNotice.event.in_(_KNOWN_EVENTS),
            or_(
                NotificationNotice.message_id.is_(None),
                ConversationMessage.hidden.is_(False) & (Conversation.user_id == user_id),
            ),
        )
        .order_by(NotificationNotice.created_at.desc(), NotificationNotice.id.desc())
        .limit(limit)
    )
    rows = (await db.execute(statement)).all()
    items = [
        (
            _sms_view(row.NotificationNotice)
            if row.NotificationNotice.message_id is None
            else _chat_view(row, row.NotificationNotice, as_of)
        )
        for row in rows
    ]
    return NoticePage(items=items, total=rows[0].total if rows else 0, as_of=as_of)


__all__ = ["read_notices"]
