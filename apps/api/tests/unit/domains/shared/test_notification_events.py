"""The notification events registry (ADR-406): one list, read by the grid and every chain.

What a person can switch per event is decided here once: the settings list it, the
delivery chains read it, the web mirrors it. A registry that misses an event, or a
task type that maps to nothing, is how a notification ends up governed by nobody.
"""

from __future__ import annotations

import pytest

from src.domains.shared import notification_events as events
from src.domains.shared.notification_events import (
    EVENT_SPECS,
    TASK_TYPE_EVENTS,
    TASK_TYPES_OUTSIDE_GRID,
    NotificationEvent,
    NotificationGroup,
    UndeclaredNotificationTaskTypeError,
    assert_notification_registry_completeness,
    event_for_task_type,
)

pytestmark = pytest.mark.unit


def test_every_event_has_exactly_one_spec_in_display_order() -> None:
    assert list(EVENT_SPECS) == list(NotificationEvent)


def test_only_incidents_are_reserved_to_administrators() -> None:
    reserved = {event for event, spec in EVENT_SPECS.items() if spec.superuser_only}

    assert reserved == {NotificationEvent.INCIDENT}
    assert EVENT_SPECS[NotificationEvent.INCIDENT].group is NotificationGroup.ADMINISTRATION


def test_a_task_type_is_either_an_event_or_declared_outside_the_grid() -> None:
    assert not set(TASK_TYPE_EVENTS) & set(TASK_TYPES_OUTSIDE_GRID)
    assert all(reason.strip() for reason in TASK_TYPES_OUTSIDE_GRID.values())


@pytest.mark.parametrize(
    ("task_type", "expected"),
    [
        ("heartbeat", NotificationEvent.HEARTBEAT),
        ("interest", NotificationEvent.INTEREST),
        ("scheduled_action", NotificationEvent.ROUTINE),
        ("peer_capability_shared", NotificationEvent.PEERS),
        ("diagnostics", NotificationEvent.INCIDENT),
        ("live_session", None),
    ],
)
def test_a_declared_task_type_resolves(task_type: str, expected: NotificationEvent | None) -> None:
    assert event_for_task_type(task_type) is expected


def test_an_undeclared_task_type_is_refused_never_guessed() -> None:
    with pytest.raises(UndeclaredNotificationTaskTypeError) as refused:
        event_for_task_type("never_declared")

    assert refused.value.task_type == "never_declared"


def test_the_boot_assert_passes_on_the_shipped_registry() -> None:
    assert_notification_registry_completeness()


def test_the_boot_assert_refuses_an_event_without_a_spec(monkeypatch: pytest.MonkeyPatch) -> None:
    partial = dict(EVENT_SPECS)
    partial.pop(NotificationEvent.SMS)
    monkeypatch.setattr(events, "EVENT_SPECS", partial)

    with pytest.raises(RuntimeError, match="sms"):
        assert_notification_registry_completeness()


def test_the_boot_assert_refuses_a_task_type_declared_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        events,
        "TASK_TYPES_OUTSIDE_GRID",
        {**TASK_TYPES_OUTSIDE_GRID, "heartbeat": "wrongly declared twice"},
    )

    with pytest.raises(RuntimeError, match="heartbeat"):
        assert_notification_registry_completeness()
