"""Which of LIA's other messages the heartbeat's anti-redundancy window reads.

The decision is shown what LIA already told the person on its other surfaces, so the same
topic is not delivered twice in one window (P10). Which surfaces is DECIDED here, for every
event of the notification registry (``shared/notification_events``, the vocabulary a person
switches channels by): read under the event's own name, or left out for a written reason.
A list of two archived types had drifted both ways — one of them named a type nothing
writes, and every notification added since was unknown to it.

Decided by EVENT, never by task type: several task types speak for one event (the peers'
five), and a task type added under an event inherits its decision. Two rules need no entry:

- an administration notice is the instance speaking to its operator, not something said in
  the person's day — out by the registry's own group, and out of the reader's statement when
  the notice alone declares itself one (a report the administrators hold, on the Workboard);
- a task type the registry files outside its grid (the closing word of a voice session, the
  answer to an administrator's task) speaks for no event: it answers the person's own act
  and is never read.

Held complete against ``NotificationEvent`` at import (ADR-085): an event added there with
no decision here refuses the boot, and so does an event read from no archived message.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from src.core.constants import (
    PROACTIVE_DISCUSSION_MESSAGE_TYPE,
    PROACTIVE_MESSAGE_TYPE_PREFIX,
    REMINDER_NOTIFICATION_MESSAGE_TYPE,
)
from src.domains.shared import notification_events
from src.domains.shared.notification_events import NotificationEvent, is_administration_notice
from src.infrastructure.startup.errors import StartupCompletenessError

#: The events whose archived messages the window reads, each told to the decision under
#: its own name.
WINDOW_EVENTS: Final[frozenset[NotificationEvent]] = frozenset(
    {
        NotificationEvent.REMINDER,
        NotificationEvent.DISCUSSION,
        NotificationEvent.WEATHER_ALERT,
        NotificationEvent.MEDIA_AIRING,
        NotificationEvent.PHONE_CALL,
        NotificationEvent.WORKBOARD,
        NotificationEvent.MEETING,
    }
)

_OWN_WINDOW: Final = "it has a window of its own in the decision's context"
_THIRD_PARTY: Final = (
    "a third party's words, not something LIA told: their text is never quoted, "
    "unwrapped, in front of the decision"
)

#: The events the window leaves out -> why.
OUTSIDE_THE_WINDOW: Final[Mapping[NotificationEvent, str]] = MappingProxyType(
    {
        NotificationEvent.HEARTBEAT: _OWN_WINDOW,
        NotificationEvent.INTEREST: _OWN_WINDOW,
        NotificationEvent.ROUTINE: (
            "a routine that ran is told by its own row (title and last run), the reader's "
            "second statement: its archived result would tell it twice"
        ),
        NotificationEvent.PEERS: _THIRD_PARTY,
        NotificationEvent.SMS: _THIRD_PARTY,
    }
)

#: The events archived by a chain of their own, outside the dispatcher -> the stamp that
#: chain puts in ``message_metadata["type"]``.
_OWN_STAMPS: Final[Mapping[NotificationEvent, str]] = MappingProxyType(
    {
        NotificationEvent.REMINDER: REMINDER_NOTIFICATION_MESSAGE_TYPE,
        NotificationEvent.DISCUSSION: PROACTIVE_DISCUSSION_MESSAGE_TYPE,
    }
)


def window_kinds() -> dict[str, str]:
    """The archived message types the window reads, each with the word the decision sees.

    Returns:
        ``message_metadata["type"]`` -> the event's name: the one mapping the reader both
        asks the database with and labels each row from.
    """
    kinds = {
        f"{PROACTIVE_MESSAGE_TYPE_PREFIX}{task_type}": event.value
        for task_type, event in notification_events.TASK_TYPE_EVENTS.items()
        if event in WINDOW_EVENTS
    }
    kinds.update(
        {stamp: event.value for event, stamp in _OWN_STAMPS.items() if event in WINDOW_EVENTS}
    )
    return kinds


def assert_window_complete() -> None:
    """Refuse an event the window neither reads nor leaves out with a reason.

    Raises:
        StartupCompletenessError: Naming every event decided twice, left undecided, left
            out without a reason, or read from no archived message.
    """
    left_out = set(OUTSIDE_THE_WINDOW)
    administration = {event for event in NotificationEvent if is_administration_notice(event)}
    told = set(window_kinds().values())
    defects = [
        f"decided twice: {event.value}"
        for event in (WINDOW_EVENTS & left_out) | ((WINDOW_EVENTS | left_out) & administration)
    ]
    defects.extend(
        f"undecided: {event.value}"
        for event in set(NotificationEvent) - WINDOW_EVENTS - left_out - administration
    )
    defects.extend(
        f"left out without a reason: {event.value}"
        for event, reason in OUTSIDE_THE_WINDOW.items()
        if not reason.strip()
    )
    defects.extend(
        f"read from no archived message: {event.value}"
        for event in WINDOW_EVENTS
        if event.value not in told
    )
    if defects:
        raise StartupCompletenessError(
            "Heartbeat anti-redundancy window incomplete: " + "; ".join(sorted(defects))
        )


# The boot carries this: every process that serves a heartbeat imports the module.
assert_window_complete()


__all__ = [
    "OUTSIDE_THE_WINDOW",
    "WINDOW_EVENTS",
    "assert_window_complete",
    "window_kinds",
]
