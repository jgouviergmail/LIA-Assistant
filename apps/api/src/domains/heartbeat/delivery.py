"""What a heartbeat notification tells its transport, beyond its words.

Every heartbeat push was titled « Proactive notification » and lived a day on an
offline device, whatever it said (measured 2026-12-08): a departure, a birthday
and a thought about the weather looked the same on a lock screen, and « leave by
13:30 » could light up a phone switched on at 19:00.

Two facts are derived here from the decision — by the code, never asked of the
model, which already said what it rested on (``sources_used``):

- a **title** that says what the notification is about: the most time-critical
  source it cites;
- **how long it stays true**, and whether the person should see it now.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, tzinfo
from enum import StrEnum
from typing import Final, get_args

from src.core.i18n_proactive import ProactiveMessages
from src.domains.heartbeat.event_times import event_start
from src.domains.heartbeat.schemas import HeartbeatSourceLabel, HeartbeatTarget
from src.infrastructure.proactive.base import DeliveryTraits
from src.infrastructure.startup.errors import StartupCompletenessError


class HeartbeatNature(StrEnum):
    """What a heartbeat notification is about — the vocabulary its title is keyed on."""

    DEPARTURE = "departure"
    AGENDA = "agenda"
    BIRTHDAY = "birthday"
    COMMITMENT = "commitment"
    MAIL = "mail"
    MESSAGE = "message"
    TASK = "task"
    WEATHER = "weather"
    HEALTH = "health"
    FOR_YOU = "for_you"
    #: Nothing in particular: the task type's own title is kept.
    GENERAL = "general"


#: The nature of each source a decision may cite, the most time-critical FIRST:
#: a notification that cites several is titled by the first one in this order.
NATURE_OF_SOURCE: tuple[tuple[HeartbeatSourceLabel, HeartbeatNature], ...] = (
    ("DEPARTURE_ADVICE", HeartbeatNature.DEPARTURE),
    ("ANTICIPATED_MOMENT", HeartbeatNature.AGENDA),
    ("UPCOMING_CALENDAR_EVENTS", HeartbeatNature.AGENDA),
    ("UPCOMING_BIRTHDAYS", HeartbeatNature.BIRTHDAY),
    ("OPEN_LOOPS", HeartbeatNature.COMMITMENT),
    ("WORKBOARD", HeartbeatNature.COMMITMENT),
    ("UNREAD_EMAILS", HeartbeatNature.MAIL),
    ("SMS", HeartbeatNature.MESSAGE),
    ("PENDING_TASKS", HeartbeatNature.TASK),
    ("WEATHER_CHANGES", HeartbeatNature.WEATHER),
    ("CURRENT_WEATHER", HeartbeatNature.WEATHER),
    ("HEALTH_SIGNALS", HeartbeatNature.HEALTH),
    ("USER_INTERESTS", HeartbeatNature.FOR_YOU),
    ("USER_MEMORIES", HeartbeatNature.FOR_YOU),
    ("JOURNAL_ENTRIES", HeartbeatNature.FOR_YOU),
    ("FOCUS_SESSIONS", HeartbeatNature.FOR_YOU),
    ("THEATRE_REHEARSALS", HeartbeatNature.FOR_YOU),
    ("TONIGHT_ON_SCREENS", HeartbeatNature.FOR_YOU),
    ("NEWS_FEED", HeartbeatNature.FOR_YOU),
)

#: The sources that name an instant, and so bound how long a notification is true.
_DEPARTURE: Final = "DEPARTURE_ADVICE"
_CALENDAR: Final = "UPCOMING_CALENDAR_EVENTS"


def assert_delivery_registry_complete() -> None:
    """Refuse to boot on a source with no nature, or a nature with no title (ADR-085).

    Left to a fallback, a source added to the decision's schema would be titled
    « general » for ever, and a nature added here would show the generic title
    in six languages without anybody having decided so.

    Raises:
        StartupCompletenessError: Naming what is missing or unknown.
    """
    declared = {label for label, _ in NATURE_OF_SOURCE}
    known = set(get_args(HeartbeatSourceLabel))
    untitled = sorted(
        nature.value
        for nature in HeartbeatNature
        if nature is not HeartbeatNature.GENERAL
        and ProactiveMessages.heartbeat_title(nature.value, "en") is None
    )
    if declared != known or untitled:
        raise StartupCompletenessError(
            "Heartbeat delivery registry incomplete: "
            f"sources with no nature={sorted(known - declared)}, "
            f"not a source={sorted(declared - known)}, natures with no title={untitled}"
        )


# The boot carries this: every process that serves a heartbeat imports the module.
assert_delivery_registry_complete()


def nature_of(sources_used: Sequence[str]) -> HeartbeatNature:
    """What a notification is about: the most time-critical source it cites.

    Args:
        sources_used: The labels the decision cites.

    Returns:
        The nature, ``GENERAL`` when it cites nothing this registry knows.
    """
    cited = set(sources_used)
    return next(
        (nature for label, nature in NATURE_OF_SOURCE if label in cited), HeartbeatNature.GENERAL
    )


def title_of(nature: HeartbeatNature, language: str) -> str | None:
    """The title of a notification of a nature, in the person's language.

    Args:
        nature: What the notification is about.
        language: The person's language, any spelling.

    Returns:
        The title, or None for ``GENERAL`` — the task type's own title is kept.
    """
    return ProactiveMessages.heartbeat_title(nature.value, language)


def _instant(written: object) -> datetime | None:
    """An ISO instant read back, or None when it is not one."""
    try:
        instant = datetime.fromisoformat(str(written))
    except ValueError:
        return None
    return instant if instant.tzinfo is not None else None


def _expires_at(target: HeartbeatTarget, zone: tzinfo) -> datetime | None:
    """The instant a notification stops being true, when what it cites names one."""
    cited = set(target.decision.sources_used)
    if _DEPARTURE in cited:
        return _instant((target.context.departure_advice or {}).get("event_start_at"))
    if _CALENDAR in cited:
        # Which event it is about is the model's: the last start bounds them all.
        starts = [
            start
            for event in target.context.calendar_events or []
            if (start := event_start(event.get("start_raw"), zone)) is not None
        ]
        return max(starts, default=None)
    return None


def delivery_traits(target: HeartbeatTarget) -> DeliveryTraits:
    """What the notification of a decision asks of its transport.

    Args:
        target: The decision and the context it was taken on.

    Returns:
        Its expiry, when it names an instant, and whether it is urgent.
    """
    local = target.context.user_local_time
    zone = local.tzinfo if local is not None and local.tzinfo is not None else UTC
    return DeliveryTraits(
        expires_at=_expires_at(target, zone), urgent=target.decision.priority == "high"
    )


__all__ = [
    "NATURE_OF_SOURCE",
    "HeartbeatNature",
    "assert_delivery_registry_complete",
    "delivery_traits",
    "nature_of",
    "title_of",
]
