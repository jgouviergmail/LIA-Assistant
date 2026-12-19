"""The one name of a person's real-time channel, and the one way to publish on it.

Every real-time event a person's open tabs receive travels on one Redis Pub/Sub
channel, which the SSE route (``GET /notifications/stream``) subscribes to. Five
publishers used to spell that name by hand beside the route that reads it — a
name written six times is a name that can drift, and the day one of them is
misspelled its events reach nobody while nothing fails (ADR-320). Writers and
reader now share this function.

The family is declared ``USER_RUNTIME`` in ``key_families``: a Pub/Sub channel
holds no value, so a conversation reset has nothing to purge there.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from src.infrastructure.cache.redis import get_redis_cache


class ChannelNotice(StrEnum):
    """The notices a person's open page shows, by their ``type``.

    The page validates a notice's type against a closed list of its own
    (``sseNotice`` in ``apps/web/src/hooks/useNotifications.ts``): a type it does
    not know is refused whole, and no toast is shown. On the channel and in the
    push that carries the same notice, a notice is named by a member here, never by
    a string typed in place (``test_user_channel_notices_guard.py``), and the page's
    list is held to these members (``test_web_closed_lists_guard.py``). A proactive
    notification rides beside them by its prefix; a signal the page routes itself
    is no notice.
    """

    REMINDER = "reminder"
    SCHEDULED_ACTION = "scheduled_action"
    ADMIN_BROADCAST = "admin_broadcast"
    OAUTH_HEALTH_CRITICAL = "oauth_health_critical"


class ChannelSignal(StrEnum):
    """What the person's open page routes itself from the channel, by its ``type``.

    A signal is never shown as a notice: the page matches it by name, with a constant
    of its own module, before it reads a notice. Every spelling the server keeps beside
    a member, and every page constant that routes one, is held equal to it
    (``test_user_channel_notices_guard.py``). A signal spelled differently on one side
    falls to the notice reader, which refuses it and says so.
    """

    CONVERSATION_UPDATED = "conversation_updated"
    CONVERSATION_RESET = "conversation_reset"
    CONVERSATION_METADATA = "conversation_metadata"
    NEWS_CHANGED = "news_changed"
    NOTICES_CHANGED = "notices_changed"
    COMPANION_WEATHER = "companion_weather"
    MAIL_ANALYSIS = "mail_analysis"
    SMS_RECEIVED = "sms_received"
    #: A Live session's books closed: the page that holds its provider
    #: connection cuts it at once (one voice session at a time, 2026-12-16).
    LIVE_SESSION_ENDED = "live_session_ended"


def user_notifications_channel(user_id: uuid.UUID | str) -> str:
    """The Pub/Sub channel a person's open tabs listen to.

    Args:
        user_id: The account.

    Returns:
        The channel name.
    """
    return f"user_notifications:{user_id}"


async def publish_to_user(user_id: uuid.UUID | str, payload: Mapping[str, Any]) -> bool:
    """Publish one event to a person's open tabs.

    Args:
        user_id: The account.
        payload: The event, JSON-serialisable; the SSE route forwards it as is.

    Returns:
        False when no Redis client is available (the event did not leave);
        True once Redis accepted it — a tab that is closed simply misses it.

    Raises:
        Whatever the Redis client raises: the caller decides how a failure is
        counted, since only it knows what the event was for.
    """
    redis = await get_redis_cache()
    if redis is None:
        return False
    await redis.publish(
        user_notifications_channel(user_id), json.dumps(payload, ensure_ascii=False)
    )
    return True
