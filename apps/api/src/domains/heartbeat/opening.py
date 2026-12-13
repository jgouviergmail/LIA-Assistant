"""Where a heartbeat notification opens from: the conversation it lands in.

The interest notification opens from where the conversation stands (ADR-407), so that a
message never drops in the middle of a discussion out of any context; the owner extended
it to the heartbeat on 2026-12-08. The heartbeat also carries alerts, read first on a lock
screen: an urgent one starts on the substance and the conversation is not even read —
rated high by the decision, or a departure advice, time-critical whatever its rating and
the one notification let through while the person writes (``proactive/admission``).

The words come from the door every opening notification shares
(``shared/conversation_opening``): read only once a message is about to be written, filed
on the heartbeat's surface, and said when they could not be read.
"""

from __future__ import annotations

from datetime import tzinfo
from functools import partial
from uuid import UUID

from src.core.config import get_settings
from src.domains.conversations.recent_exchanges import Exchange
from src.domains.heartbeat.consultations import SURFACE
from src.domains.heartbeat.departure import SOURCE_LABEL
from src.domains.heartbeat.prompt_lines import heartbeat_lines
from src.domains.heartbeat.schemas import HeartbeatDecision
from src.domains.shared.conversation_opening import (
    ConversationReading,
    no_conversation,
    read_opening_exchanges,
    render_exchanges,
)


def opens_from_conversation(decision: HeartbeatDecision) -> bool:
    """Whether the notification may open from where the conversation stands.

    Args:
        decision: What the model decided to notify.

    Returns:
        False for an urgent alert — rated high, or a departure advice whatever its
        rating — which starts on the substance; True otherwise.
    """
    return decision.priority != "high" and SOURCE_LABEL not in decision.sources_used


def conversation_for(user_id: UUID, decision: HeartbeatDecision) -> ConversationReading:
    """What the notification's writer reads of the conversation, once it is about to write.

    Args:
        user_id: The person.
        decision: What the model decided to notify.

    Returns:
        Nothing to read for an urgent alert; else the shared door, within the
        heartbeat's own bounds (``HEARTBEAT_OPENING_*``) and filed on its surface.
    """
    if not opens_from_conversation(decision):
        return no_conversation
    settings = get_settings()
    return partial(
        read_opening_exchanges,
        user_id,
        surface=SURFACE,
        limit=settings.heartbeat_opening_exchanges,
        max_chars=settings.heartbeat_opening_exchange_chars,
    )


def conversation_section(exchanges: tuple[Exchange, ...] | None, zone: tzinfo) -> str:
    """The section the writer is shown the conversation under, or nothing at all.

    Args:
        exchanges: What was read: none when there is nothing to open from (an urgent
            alert, an empty conversation), None when it could not be read.
        zone: The person's zone, the one the present is told in.

    Returns:
        Nothing when there is nothing to open from — the message then starts on the
        substance, and no instruction reads a section that is not there (ADR-284);
        else the section's head, then one line an exchange or the line saying they
        could not be read.
    """
    if exchanges is not None and not exchanges:
        return ""
    return f"\n{heartbeat_lines()['conversation_head']}\n{render_exchanges(exchanges, zone)}\n"


__all__ = ["conversation_for", "conversation_section", "opens_from_conversation"]
