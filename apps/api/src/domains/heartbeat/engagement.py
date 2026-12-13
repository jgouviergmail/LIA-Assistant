"""A message written right under a notification answers it (ADR-375 amendment 2026-12-08).

A thumb was the only reaction a heartbeat notification could carry, and nobody
gives one, while three notifications in four end with a question whose answer is
typed in the chat. The turn asks, before the person's request joins its
discussion, what that request directly follows: when it is a heartbeat
notification, the notification keeps the instant.

What is recorded is a fact about the discussion — « this stood last when they
wrote » — never a reading of what they meant. Both readers of the instant apply
the freshness window (``HEARTBEAT_REPLY_WINDOW_MINUTES``): a message written
under a notification the next morning is the person coming back, not answering.

So the discussion is read only WHILE a notification can still be answered: one
leaving opens the window for its own length (``note_replyable``), and a message
written outside every window costs no database read — every message of every
person used to cost one. A cache that cannot say leaves the database to decide.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Final, Literal
from uuid import UUID

import structlog

from src.core.constants import HEARTBEAT_REPLY_WINDOW_MINUTES, PROACTIVE_MESSAGE_TYPE_PREFIX
from src.domains.conversations.reply_target import latest_visible_message
from src.domains.heartbeat.repository import HeartbeatNotificationRepository

logger = structlog.get_logger(__name__)

#: The archived ``type`` of a heartbeat notification, as the dispatcher writes it.
_HEARTBEAT_MESSAGE_TYPE = f"{PROACTIVE_MESSAGE_TYPE_PREFIX}heartbeat"

Reaction = Literal["liked", "disliked", "answered"]
"""What a person made of a notification, as the next decision is told it."""

#: What each stored thumb reads as.
_THUMBS: Final[dict[str, Reaction]] = {"thumbs_up": "liked", "thumbs_down": "disliked"}


def reaction_of(
    user_feedback: str | None, replied_at: datetime | None, created_at: datetime
) -> Reaction | None:
    """What a person made of one notification, or None when they made nothing of it.

    A thumb says it outright and wins; an answer typed under the notification
    while it was fresh says it was worth answering. Silence is no verdict, and a
    value the vocabulary does not know is not guessed.

    Args:
        user_feedback: The stored thumb, if any.
        replied_at: When their next own message directly followed it, if it did.
        created_at: When the notification was sent.

    Returns:
        ``liked``, ``disliked``, ``answered`` — or None.
    """
    thumb = _THUMBS.get(user_feedback or "")
    if thumb is not None:
        return thumb
    fresh_until = created_at + timedelta(minutes=HEARTBEAT_REPLY_WINDOW_MINUTES)
    return "answered" if replied_at is not None and replied_at <= fresh_until else None


def _window_key(user_id: UUID) -> str:
    """The marker of a reply window, one per person (family ``heartbeat:replyable``)."""
    return f"heartbeat:replyable:{user_id}"


async def note_replyable(user_id: UUID) -> None:
    """Open the reply window: a heartbeat notification has just left. Never raises.

    Args:
        user_id: The person it was sent to.
    """
    from src.infrastructure.cache.redis import get_redis_cache

    try:
        redis = await get_redis_cache()
        await redis.set(_window_key(user_id), "1", ex=HEARTBEAT_REPLY_WINDOW_MINUTES * 60)
    except Exception as exc:  # noqa: BLE001 — a measurement never fails a send
        logger.debug("heartbeat_reply_window_not_opened", error_type=type(exc).__name__)


async def _window_open(user_id: UUID) -> bool:
    """Whether a notification left within the window; True when the cache cannot say."""
    from src.infrastructure.cache.redis import get_redis_cache

    try:
        redis = await get_redis_cache()
        return bool(await redis.exists(_window_key(user_id)))
    except Exception as exc:  # noqa: BLE001 — unknown is not « closed »: the database decides
        logger.debug("heartbeat_reply_window_unreadable", error_type=type(exc).__name__)
        return True


def _notification_id(target_id: str | None) -> UUID | None:
    """The row a card points at, or None for a card that names none.

    Cards archived before the row id travelled with them carry a synthetic
    identifier no row answers to.
    """
    if not target_id:
        return None
    try:
        return UUID(target_id)
    except ValueError:
        return None


async def note_reply(conversation_id: UUID, user_id: UUID) -> bool:
    """Mark the heartbeat notification a person's new message directly follows.

    Called once per request a person wrote themselves, BEFORE that request is
    archived: afterwards the newest row of the discussion is the request. Never
    raises — the mark is a measurement, the turn it rides on is somebody waiting.

    Args:
        conversation_id: The discussion the request is written in.
        user_id: The person; the mark is conditional on the row being theirs.

    Returns:
        True when a notification was marked answered.
    """
    # Resolved at call time, like the archive step this precedes
    # (``archive_first``): a turn's test doubles replace the session door at its
    # source, and a name bound at import would open a real connection behind them.
    from src.infrastructure.database import get_db_context

    if not await _window_open(user_id):
        return False
    try:
        async with get_db_context() as db:
            last = await latest_visible_message(db, conversation_id)
            if last is None or last.message_type != _HEARTBEAT_MESSAGE_TYPE:
                return False
            notification_id = _notification_id(last.target_id)
            if notification_id is None:
                return False
            return await HeartbeatNotificationRepository(db).mark_replied(
                notification_id, user_id, datetime.now(UTC)
            )
    except Exception as exc:  # noqa: BLE001 — a measurement never fails the person's turn
        logger.warning(
            "heartbeat_reply_not_noted",
            conversation_id=str(conversation_id),
            error_type=type(exc).__name__,
        )
        return False


__all__ = ["Reaction", "note_replyable", "note_reply", "reaction_of"]
