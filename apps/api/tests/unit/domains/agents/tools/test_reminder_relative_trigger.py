"""When a reminder set « one day before » fires, and what refuses to be computed.

The model writes the expression (``ISO|OFFSET|@TIME``); what it cannot mean is answered by one
of the reasons the tool words for the person, never by a bare error.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from src.domains.agents.tools.reminder_tools import RelativeTriggerError, _parse_relative_trigger
from src.domains.reminders.schemas import ReminderCreate
from src.domains.reminders.service import convert_to_utc

pytestmark = pytest.mark.unit

ZONE = "Europe/Paris"


@pytest.mark.parametrize(
    ("expression", "fires"),
    [
        ("2026-01-27T10:30:00|-1d", "2026-01-26T10:30:00+01:00"),
        ("2026-01-27T10:30:00|+2h", "2026-01-27T12:30:00+01:00"),
        ("2026-01-27T10:30:00|-30m", "2026-01-27T10:00:00+01:00"),
        # An all-day event names no hour: the override gives it one.
        ("2026-01-27|-1d|@19:00", "2026-01-26T19:00:00+01:00"),
        # An instant said in another zone is read in the person's.
        ("2026-01-27T10:30:00Z|0m", "2026-01-27T11:30:00+01:00"),
        # Across a night the clocks change, « one day before » is the same time on the wall…
        ("2026-03-29T08:00:00|-1d", "2026-03-28T08:00:00+01:00"),
        # …and « an hour before » an hour that passes: 03:30 follows 01:30 that night in March,
        ("2026-03-29T03:30:00|-1h", "2026-03-29T01:30:00+01:00"),
        # and four hours before 06:00 is, in October, the SECOND time the clocks show 02:00.
        ("2026-10-25T06:00:00|-4h", "2026-10-25T02:00:00+01:00"),
        ("2026-10-25T02:30:00+01:00|-30m", "2026-10-25T02:00:00+01:00"),
        # A time the person gives is what the wall shows, the first time it does.
        ("2026-10-25T02:30:00+01:00|0m|@02:15", "2026-10-25T02:15:00+02:00"),
    ],
)
def test_the_instant_is_the_events_moved_by_the_offset(expression: str, fires: str) -> None:
    trigger = _parse_relative_trigger(expression, ZONE)
    # Read by the request, then armed by the service, as the tool's answer is.
    request = ReminderCreate.model_validate(
        {"content": "Leave", "original_message": "Remind me", "trigger_at": trigger}
    )
    assert request.trigger_at is not None
    assert convert_to_utc(request.trigger_at, ZONE) == datetime.fromisoformat(fires)


@pytest.mark.parametrize(
    ("expression", "reason"),
    [
        ("2026-01-27T10:30:00", "invalid_format"),
        ("next Tuesday|-1d", "invalid_datetime"),
        ("2026-01-27T10:30:00|yesterday", "invalid_offset"),
        ("2026-01-27T10:30:00|-1d|@25:00", "invalid_time"),
        # Read as written, then out of the calendar: once in the person's zone, once moved.
        ("9999-12-31T23:59:00Z|-1d", "invalid_datetime"),
        ("2026-01-27T10:30:00|+9999999d", "invalid_offset"),
        ("2026-01-27T10:30:00|+99999999h", "invalid_offset"),
        ("2026-01-27T10:30:00|+99999999999999999999d", "invalid_offset"),
    ],
)
def test_an_expression_that_names_no_instant_says_which_part(expression: str, reason: str) -> None:
    with pytest.raises(RelativeTriggerError) as refused:
        _parse_relative_trigger(expression, ZONE)
    assert refused.value.error_type == reason
