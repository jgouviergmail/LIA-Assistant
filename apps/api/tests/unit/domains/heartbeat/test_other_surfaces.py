"""Which of LIA's other messages the heartbeat's anti-redundancy window reads.

The window knew two archived types. One of them, ``proactive_reminder``, is written by
nothing: a fired reminder is archived under the scheduler's own stamp
(``REMINDER_NOTIFICATION_MESSAGE_TYPE``), so the heartbeat never saw a reminder it was
supposed to avoid repeating (dev database, 2026-12-15: 7 fired reminders, 0 rows of the
type the window asked for). And every notification added since — the weather alert, the
airing alert, the board, a meeting, a discussion LIA opened — was unknown to it.

A list of types is not the fix: the administration's notices must stay out (3 250
incident reports on that same database would fill a six-row window), and so must a third
party's words. So every EVENT of the registry is decided — read under its own name, or
left out for a written reason — and a task type inherits the decision of its event.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from src.core.constants import (
    PROACTIVE_DISCUSSION_MESSAGE_TYPE,
    PROACTIVE_MESSAGE_TYPE_PREFIX,
    REMINDER_NOTIFICATION_MESSAGE_TYPE,
)
from src.domains.heartbeat import other_surfaces
from src.domains.heartbeat.context_sources import fetch_recent_other_notifications
from src.domains.heartbeat.other_surfaces import (
    OUTSIDE_THE_WINDOW,
    WINDOW_EVENTS,
    assert_window_complete,
    window_kinds,
)
from src.domains.shared import notification_events
from src.domains.shared.notification_events import (
    TASK_TYPE_EVENTS,
    TASK_TYPES_OUTSIDE_GRID,
    NotificationEvent,
    is_administration_notice,
)
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


def _stamp(task_type: str) -> str:
    return f"{PROACTIVE_MESSAGE_TYPE_PREFIX}{task_type}"


def _administration() -> set[NotificationEvent]:
    return {event for event in NotificationEvent if is_administration_notice(event)}


class TestEveryEventIsDecided:
    def test_the_shipped_declaration_is_complete(self) -> None:
        assert_window_complete()

    def test_each_event_is_decided_exactly_once(self) -> None:
        decided = [*WINDOW_EVENTS, *OUTSIDE_THE_WINDOW, *_administration()]

        assert sorted(event.value for event in decided) == sorted(
            event.value for event in NotificationEvent
        )

    def test_an_event_nobody_decided_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The oversight this guard exists for: a new notification the window ignores."""
        monkeypatch.setattr(
            other_surfaces, "WINDOW_EVENTS", WINDOW_EVENTS - {NotificationEvent.WORKBOARD}
        )

        with pytest.raises(StartupCompletenessError, match="undecided: workboard"):
            assert_window_complete()

    def test_an_event_decided_both_ways_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            other_surfaces,
            "OUTSIDE_THE_WINDOW",
            MappingProxyType({**OUTSIDE_THE_WINDOW, NotificationEvent.MEETING: "and out as well"}),
        )

        with pytest.raises(StartupCompletenessError, match="decided twice: meeting"):
            assert_window_complete()

    def test_an_administration_notice_cannot_be_read_in(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            other_surfaces, "WINDOW_EVENTS", WINDOW_EVENTS | {NotificationEvent.INCIDENT}
        )

        with pytest.raises(StartupCompletenessError, match="decided twice: incident"):
            assert_window_complete()

    def test_an_event_left_out_says_why(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            other_surfaces,
            "OUTSIDE_THE_WINDOW",
            MappingProxyType({**OUTSIDE_THE_WINDOW, NotificationEvent.PEERS: "  "}),
        )

        with pytest.raises(StartupCompletenessError, match="without a reason: peers"):
            assert_window_complete()

    def test_an_event_read_from_no_archived_message_is_refused(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A reminder has a chain of its own: without its stamp the window reads nothing."""
        monkeypatch.setattr(other_surfaces, "_OWN_STAMPS", MappingProxyType({}))

        with pytest.raises(StartupCompletenessError, match="no archived message: reminder"):
            assert_window_complete()


class TestWhatTheWindowReads:
    def test_a_fired_reminder_is_read_under_the_stamp_the_scheduler_writes(self) -> None:
        kinds = window_kinds()

        assert kinds[REMINDER_NOTIFICATION_MESSAGE_TYPE] == "reminder"
        assert _stamp("reminder") not in kinds

    def test_what_lia_said_on_its_own_elsewhere_is_read_under_its_events_name(self) -> None:
        kinds = window_kinds()

        assert kinds[PROACTIVE_DISCUSSION_MESSAGE_TYPE] == "discussion"
        assert {
            task_type: kinds.get(_stamp(task_type))
            for task_type in ("phone_call", "weather_alert", "media_airing", "workboard", "meeting")
        } == {
            "phone_call": "phone_call",
            "weather_alert": "weather_alert",
            "media_airing": "media_airing",
            "workboard": "workboard",
            "meeting": "meeting",
        }

    def test_a_task_type_inherits_the_decision_of_its_event(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A new alert under a read event is read at once; a new peer message never is."""
        monkeypatch.setattr(
            notification_events,
            "TASK_TYPE_EVENTS",
            MappingProxyType(
                {
                    **TASK_TYPE_EVENTS,
                    "tide_alert": NotificationEvent.WEATHER_ALERT,
                    "peer_file": NotificationEvent.PEERS,
                }
            ),
        )

        kinds = window_kinds()

        assert kinds[_stamp("tide_alert")] == "weather_alert"
        assert _stamp("peer_file") not in kinds
        assert_window_complete()

    def test_the_heartbeats_and_the_interests_keep_their_own_windows(self) -> None:
        kinds = window_kinds()

        assert _stamp("heartbeat") not in kinds and _stamp("interest") not in kinds

    def test_an_administration_notice_is_out_by_rule_not_by_a_list(self) -> None:
        """The instance speaking to its operator is nothing said in the person's day."""
        administration = _administration()
        told = set(window_kinds().values())

        assert administration, "the registry files no administration notice any more"
        assert not administration & set(OUTSIDE_THE_WINDOW)
        assert not {event.value for event in administration} & told

    def test_a_third_partys_words_never_enter_the_window(self) -> None:
        kinds = window_kinds()
        peers = [
            task for task, event in TASK_TYPE_EVENTS.items() if event is NotificationEvent.PEERS
        ]

        assert peers
        assert not {_stamp(task_type) for task_type in peers} & set(kinds)
        assert "sms" not in kinds.values()

    def test_what_answers_the_persons_own_act_speaks_for_no_event(self) -> None:
        """Outside the registry's grid: never read, whatever is archived under it."""
        kinds = window_kinds()

        assert TASK_TYPES_OUTSIDE_GRID
        assert not {_stamp(task_type) for task_type in TASK_TYPES_OUTSIDE_GRID} & set(kinds)


class TestTheReaderAsksForExactlyTheWindow:
    async def test_the_statement_names_the_windows_types_and_labels_each_row(self) -> None:
        user = SimpleNamespace(timezone="America/Toronto")
        rows = [
            SimpleNamespace(
                created_at=datetime(2026, 12, 15, 18, 0, tzinfo=UTC),
                content="Reminder: call the plumber",
                message_metadata={"type": REMINDER_NOTIFICATION_MESSAGE_TYPE},
            ),
            SimpleNamespace(
                created_at=datetime(2026, 12, 15, 17, 0, tzinfo=UTC),
                content="A film you keep airs tonight",
                message_metadata={"type": _stamp("media_airing")},
            ),
        ]
        messages = MagicMock()
        messages.all.return_value = rows
        routines = MagicMock()
        routines.all.return_value = []
        db = MagicMock()
        db.execute = AsyncMock(side_effect=[messages, routines])

        result = await fetch_recent_other_notifications(db, uuid4(), user)

        statement = db.execute.await_args_list[0].args[0]
        asked = [
            value
            for value in statement.compile(dialect=postgresql.dialect()).params.values()
            if isinstance(value, list)
        ]
        assert [sorted(types) for types in asked] == [sorted(window_kinds())]
        assert result is not None
        assert [(row["kind"], row["created_at"]) for row in result] == [
            # Told on the person's own clock (Toronto, five hours behind UTC in December).
            ("reminder", "2026-12-15 13:00"),
            ("media_airing", "2026-12-15 12:00"),
        ]
