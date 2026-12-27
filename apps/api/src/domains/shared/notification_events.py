"""The events LIA notifies a person about, and the channels each one may take (ADR-406).

ONE registry for three readers: the settings grid lists its events in this order and
group, every delivery chain asks it which event it is speaking for, and the web mirrors
it (``test_notification_events_frontend_sync``). An event is what a person chooses
channels for — Push (devices, the iOS relay, ntfy, Telegram), Toast (in the open app),
Banner (the persistent strip under the header), E-mail (from LIA's own mailbox, while
the account has one) — never the record itself: the chat archive and the « Alertes » hub
keep everything, whatever the switches say.

The dispatcher receives a ``task_type`` (a bounded word its producers already carry),
so the registry maps every one of them to its event, or declares it OUTSIDE the grid
with the reason. An undeclared task type is refused rather than guessed
(``test_notification_task_type_guard`` reads every producer's call).

The task types are spelled here as literals on purpose: importing each producer's
constant would make this leaf depend on the peers, workboard and telephony domains,
which depend on the dispatcher in turn. The guard above holds the two spellings equal.

It lives in ``domains/shared`` because it is a vocabulary several domains read — the
peers domain names its event, the assistant's tools switch the grid — while the
``notifications`` domain already imports ``agents``: inside ``notifications``, the
registry would close runtime import cycles the coupling ratchet refuses (F009). It
imports no domain, so every reader depends on it and it depends on none of them.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Final

from src.core.constants import NOTIFICATION_CHANNEL_DEFAULTS
from src.infrastructure.startup.errors import StartupCompletenessError


class NotificationEvent(str, Enum):
    """What a notification is about, as the person switches its channels."""

    HEARTBEAT = "heartbeat"
    INTEREST = "interest"
    DISCUSSION = "discussion"
    REMINDER = "reminder"
    ROUTINE = "routine"
    WEATHER_ALERT = "weather_alert"
    MEDIA_AIRING = "media_airing"
    SMS = "sms"
    PEERS = "peers"
    PHONE_CALL = "phone_call"
    WORKBOARD = "workboard"
    MEETING = "meeting"
    MCP_CONTRACT = "mcp_contract"
    INCIDENT = "incident"


class NotificationChannel(str, Enum):
    """A way a notification reaches the person; each one is switched on its own."""

    #: Outside the app: the person's devices (FCM, the iOS relay), ntfy and Telegram.
    PUSH = "push"
    #: Inside the open app: a passing toast, on whatever page is open.
    TOAST = "toast"
    #: Inside the app: the banner under the header, until read.
    BANNER = "banner"
    #: Outside the app: an e-mail from LIA's own mailbox to the account's verified
    #: address — offered only while that mailbox is active, and off until switched on.
    EMAIL = "email"


class NotificationGroup(str, Enum):
    """How the grid gathers its rows."""

    INITIATIVE = "initiative"
    SCHEDULED = "scheduled"
    MESSAGES = "messages"
    WORK = "work"
    ADMINISTRATION = "administration"


@dataclass(frozen=True, slots=True)
class EventSpec:
    """Where an event sits in the grid, and who is offered it.

    Attributes:
        group: The grid's section.
        superuser_only: Only an administrator receives it (the incident reports).
    """

    group: NotificationGroup
    superuser_only: bool = False


#: Every event, in the grid's order.
EVENT_SPECS: Final[Mapping[NotificationEvent, EventSpec]] = MappingProxyType(
    {
        NotificationEvent.HEARTBEAT: EventSpec(NotificationGroup.INITIATIVE),
        NotificationEvent.INTEREST: EventSpec(NotificationGroup.INITIATIVE),
        NotificationEvent.DISCUSSION: EventSpec(NotificationGroup.INITIATIVE),
        NotificationEvent.REMINDER: EventSpec(NotificationGroup.SCHEDULED),
        NotificationEvent.ROUTINE: EventSpec(NotificationGroup.SCHEDULED),
        NotificationEvent.WEATHER_ALERT: EventSpec(NotificationGroup.SCHEDULED),
        NotificationEvent.MEDIA_AIRING: EventSpec(NotificationGroup.SCHEDULED),
        NotificationEvent.SMS: EventSpec(NotificationGroup.MESSAGES),
        NotificationEvent.PEERS: EventSpec(NotificationGroup.MESSAGES),
        NotificationEvent.PHONE_CALL: EventSpec(NotificationGroup.MESSAGES),
        NotificationEvent.WORKBOARD: EventSpec(NotificationGroup.WORK),
        NotificationEvent.MEETING: EventSpec(NotificationGroup.WORK),
        NotificationEvent.MCP_CONTRACT: EventSpec(NotificationGroup.ADMINISTRATION),
        NotificationEvent.INCIDENT: EventSpec(
            NotificationGroup.ADMINISTRATION, superuser_only=True
        ),
    }
)

#: Every task type the dispatcher is handed → the event it speaks for. The reminders,
#: the proactive discussions and the SMS have chains of their own and name their event
#: themselves.
TASK_TYPE_EVENTS: Final[Mapping[str, NotificationEvent]] = MappingProxyType(
    {
        "heartbeat": NotificationEvent.HEARTBEAT,
        "interest": NotificationEvent.INTEREST,
        "scheduled_action": NotificationEvent.ROUTINE,
        "weather_alert": NotificationEvent.WEATHER_ALERT,
        "media_airing": NotificationEvent.MEDIA_AIRING,
        "peer_request": NotificationEvent.PEERS,
        "peer_message": NotificationEvent.PEERS,
        "peer_image": NotificationEvent.PEERS,
        "peer_connection": NotificationEvent.PEERS,
        "peer_capability_shared": NotificationEvent.PEERS,
        "phone_call": NotificationEvent.PHONE_CALL,
        "workboard": NotificationEvent.WORKBOARD,
        "meeting": NotificationEvent.MEETING,
        "mcp_contract": NotificationEvent.MCP_CONTRACT,
        "diagnostics": NotificationEvent.INCIDENT,
    }
)

#: Task types that speak but are no event a person chooses channels for → why.
TASK_TYPES_OUTSIDE_GRID: Final[Mapping[str, str]] = MappingProxyType(
    {
        "live_session": (
            "the closing word of a live voice session the person is in: it confirms their "
            "own act, is never pushed and never queued, so there is nothing to choose"
        ),
        "devops_run": (
            "the answer to a task an administrator asked of a host, arriving after the turn "
            "that asked for it (ADR-408): it returns like the answer it is, so there is no "
            "event to switch off"
        ),
    }
)


class UndeclaredNotificationTaskTypeError(LookupError):
    """A producer handed the dispatcher a task type the registry does not know.

    Attributes:
        task_type: The undeclared word — a bounded code, never content.
    """

    def __init__(self, task_type: str) -> None:
        super().__init__(f"notification task type not declared in the registry: {task_type}")
        self.task_type = task_type


def event_for_task_type(task_type: str) -> NotificationEvent | None:
    """The event a dispatcher task type speaks for.

    Args:
        task_type: The producer's task type.

    Returns:
        The event, or None for a task type declared outside the grid.

    Raises:
        UndeclaredNotificationTaskTypeError: The task type is declared nowhere.
    """
    event = TASK_TYPE_EVENTS.get(task_type)
    if event is not None:
        return event
    if task_type in TASK_TYPES_OUTSIDE_GRID:
        return None
    raise UndeclaredNotificationTaskTypeError(task_type)


def is_administration_notice(event: NotificationEvent | None) -> bool:
    """Whether an event is a notice of the instance's administration.

    Such a notice is the instance speaking to its operator (an incident report, a
    contract that moved), not something said in the person's discussion: whoever
    archives one declares it, and the exchange history keeps none (ADR-416).

    Args:
        event: The event a notification speaks for; None for one outside the grid.

    Returns:
        True only for an event the grid files under its administration.
    """
    return event is not None and EVENT_SPECS[event].group is NotificationGroup.ADMINISTRATION


def assert_notification_registry_completeness() -> None:
    """Refuse a registry that leaves an event without a place, a task type twice declared
    or a channel without its default.

    Read at boot (ADR-085 pattern): the grid draws ``EVENT_SPECS`` and the dispatcher
    reads both task type maps, so a gap there is a notification nobody governs; a channel
    nobody stated a default for would be on or off by accident.

    Raises:
        StartupCompletenessError: Naming every defect found.
    """
    defects = [
        f"event without a spec: {event.value}"
        for event in NotificationEvent
        if event not in EVENT_SPECS
    ]
    defects.extend(
        f"task type both mapped and outside the grid: {task_type}"
        for task_type in set(TASK_TYPE_EVENTS) & set(TASK_TYPES_OUTSIDE_GRID)
    )
    defects.extend(
        f"task type outside the grid without a reason: {task_type}"
        for task_type, reason in TASK_TYPES_OUTSIDE_GRID.items()
        if not reason.strip()
    )
    channels = {channel.value for channel in NotificationChannel}
    defects.extend(
        f"channel without a default, or default of no channel: {name}"
        for name in channels ^ set(NOTIFICATION_CHANNEL_DEFAULTS)
    )
    if defects:
        raise StartupCompletenessError("; ".join(sorted(defects)))


__all__ = [
    "EVENT_SPECS",
    "TASK_TYPES_OUTSIDE_GRID",
    "TASK_TYPE_EVENTS",
    "EventSpec",
    "NotificationChannel",
    "NotificationEvent",
    "NotificationGroup",
    "UndeclaredNotificationTaskTypeError",
    "assert_notification_registry_completeness",
    "event_for_task_type",
    "is_administration_notice",
]
