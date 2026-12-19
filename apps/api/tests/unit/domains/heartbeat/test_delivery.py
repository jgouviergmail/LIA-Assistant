"""What a heartbeat notification tells its transport, beyond its words.

Every heartbeat push was titled « Proactive notification » and lived a day on an
offline device, whatever it said (measured 2026-12-08): a departure, a birthday
and a thought about the weather looked the same on a lock screen, and « leave by
13:30 » could light up a phone switched on at 19:00.

Two facts are now derived from the decision, by the code and never by the model:

- a **title** that says what the notification is about — the most time-critical
  source it cites;
- **how long it stays true** — the start of the event a departure advice is for,
  the last start among the calendar events shown — and whether the person
  should see it now.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, get_args
from zoneinfo import ZoneInfo

import pytest

from src.core.i18n_proactive import ProactiveMessages
from src.domains.heartbeat import delivery
from src.domains.heartbeat.delivery import HeartbeatNature, delivery_traits, nature_of, title_of
from src.domains.heartbeat.schemas import (
    HeartbeatContext,
    HeartbeatDecision,
    HeartbeatSourceLabel,
    HeartbeatTarget,
)
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit

ZONE = ZoneInfo("Asia/Tokyo")
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=ZONE)
LANGUAGES = ("fr", "en", "es", "de", "it", "zh-CN")


def _target(*sources: str, priority: str = "medium", **context: Any) -> HeartbeatTarget:
    return HeartbeatTarget(
        context=HeartbeatContext(user_local_time=NOW, **context),
        decision=HeartbeatDecision(
            action="notify",
            reason="worth saying",
            message_draft="A draft.",
            priority=priority,  # type: ignore[arg-type]
            sources_used=list(sources),  # type: ignore[arg-type]
        ),
    )


def _event(starts_in: int) -> dict[str, Any]:
    return {
        "summary": "Event",
        "start_raw": {"dateTime": (NOW + timedelta(minutes=starts_in)).isoformat()},
    }


class TestTheNature:
    @pytest.mark.parametrize(
        ("sources", "nature"),
        [
            (["CURRENT_WEATHER", "DEPARTURE_ADVICE"], HeartbeatNature.DEPARTURE),
            # A departure is ABOUT an event: both are cited, the departure titles it.
            (["UPCOMING_CALENDAR_EVENTS", "DEPARTURE_ADVICE"], HeartbeatNature.DEPARTURE),
            (["USER_MEMORIES", "UPCOMING_CALENDAR_EVENTS"], HeartbeatNature.AGENDA),
            (["WEATHER_CHANGES"], HeartbeatNature.WEATHER),
            (["UPCOMING_BIRTHDAYS", "USER_MEMORIES"], HeartbeatNature.BIRTHDAY),
            # Serendipity is « for you », and anything dated beside it still titles.
            (["TONIGHT_ON_SCREENS"], HeartbeatNature.FOR_YOU),
            (["NEWS_FEED", "USER_INTERESTS"], HeartbeatNature.FOR_YOU),
            (["NEWS_FEED", "UNREAD_EMAILS"], HeartbeatNature.MAIL),
            ([], HeartbeatNature.GENERAL),
        ],
    )
    def test_the_most_time_critical_source_cited_names_it(
        self, sources: list[str], nature: HeartbeatNature
    ) -> None:
        assert nature_of(sources) is nature

    def test_every_source_a_decision_may_cite_has_a_nature(self) -> None:
        declared = {label for label, _ in delivery.NATURE_OF_SOURCE}

        assert declared == set(get_args(HeartbeatSourceLabel))

    def test_a_source_left_out_stops_the_boot(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Left to a fallback, a new source would be titled « general » for ever."""
        monkeypatch.setattr(delivery, "NATURE_OF_SOURCE", delivery.NATURE_OF_SOURCE[1:])

        with pytest.raises(StartupCompletenessError):
            delivery.assert_delivery_registry_complete()

    def test_the_registry_step_of_the_boot_runs_the_assert(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Imported first by the scheduler step, whose handler logs a RuntimeError
        and carries on, an incomplete registry would not stop the boot (ADR-263)."""
        import ast
        import inspect

        from src.infrastructure.startup import registries

        monkeypatch.setattr(delivery, "NATURE_OF_SOURCE", delivery.NATURE_OF_SOURCE[1:])
        with pytest.raises(StartupCompletenessError):
            registries._validate_heartbeat_delivery()

        called = {
            node.func.id
            for node in ast.walk(ast.parse(inspect.getsource(registries)))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        assert "_validate_heartbeat_delivery" in called

    def test_a_nature_with_no_title_stops_the_boot(self, monkeypatch: pytest.MonkeyPatch) -> None:
        titles = dict(ProactiveMessages._HEARTBEAT_TITLES)
        titles.pop(HeartbeatNature.WEATHER.value)
        monkeypatch.setattr(ProactiveMessages, "_HEARTBEAT_TITLES", titles)

        with pytest.raises(StartupCompletenessError):
            delivery.assert_delivery_registry_complete()


class TestTheTitle:
    @pytest.mark.parametrize("language", LANGUAGES)
    def test_it_says_what_the_notification_is_about_in_six_languages(self, language: str) -> None:
        titles = {
            nature: title_of(nature, language)
            for nature in HeartbeatNature
            if nature is not HeartbeatNature.GENERAL
        }

        assert all(titles.values())
        generic = ProactiveMessages.notification_title("heartbeat", language)
        assert generic not in titles.values()

    def test_a_notification_about_nothing_in_particular_keeps_the_task_s_title(self) -> None:
        assert title_of(HeartbeatNature.GENERAL, "fr") is None

    def test_a_raw_locale_is_read_like_its_canonical_code(self) -> None:
        assert title_of(HeartbeatNature.WEATHER, "zh") == title_of(HeartbeatNature.WEATHER, "zh-CN")


class TestHowLongItStaysTrue:
    def test_a_departure_advice_ends_when_its_event_starts(self) -> None:
        starts = NOW + timedelta(minutes=80)
        target = _target(
            "DEPARTURE_ADVICE",
            "UPCOMING_CALENDAR_EVENTS",
            departure_advice={"event_start_at": starts.isoformat()},
            calendar_events=[_event(80), _event(400)],
        )

        assert delivery_traits(target).expires_at == starts

    def test_a_calendar_notification_ends_with_the_last_event_shown(self) -> None:
        """Which event it is about is the model's: the last start bounds them all."""
        target = _target("UPCOMING_CALENDAR_EVENTS", calendar_events=[_event(40), _event(300)])

        assert delivery_traits(target).expires_at == NOW + timedelta(minutes=300)

    def test_a_notification_that_names_no_instant_keeps_the_usual_lifetime(self) -> None:
        target = _target("USER_INTERESTS", calendar_events=[_event(40)])

        assert delivery_traits(target).expires_at is None

    @pytest.mark.parametrize(("priority", "urgent"), [("high", True), ("medium", False)])
    def test_a_high_priority_is_what_the_person_should_see_now(
        self, priority: str, urgent: bool
    ) -> None:
        assert delivery_traits(_target("PENDING_TASKS", priority=priority)).urgent is urgent

    def test_an_instant_given_in_utc_is_the_same_instant(self) -> None:
        starts = (NOW + timedelta(minutes=80)).astimezone(UTC)
        target = _target(
            "DEPARTURE_ADVICE", departure_advice={"event_start_at": starts.isoformat()}
        )

        assert delivery_traits(target).expires_at == NOW + timedelta(minutes=80)


class TestTheTaskSaysBoth:
    """The task's own result carries them, so the runner can hand them on."""

    async def test_the_result_is_titled_by_its_nature_and_bounded_by_its_instant(self) -> None:
        from unittest.mock import AsyncMock, MagicMock, patch
        from uuid import uuid4

        from src.domains.heartbeat.proactive_task import HeartbeatProactiveTask

        starts = NOW + timedelta(minutes=80)
        target = _target(
            "DEPARTURE_ADVICE",
            priority="high",
            departure_advice={"event_start_at": starts.isoformat()},
        )
        with (
            patch(
                "src.domains.heartbeat.proactive_task.generate_heartbeat_message",
                new=AsyncMock(return_value=("Leave by 13:30.", 3, 5, 0, 0, ())),
            ),
            patch.object(
                HeartbeatProactiveTask, "_get_user_personality", new=AsyncMock(return_value=None)
            ),
            patch(
                "src.core.llm_config_helper.get_llm_config_for_agent",
                return_value=MagicMock(model="test-model"),
            ),
        ):
            result = await HeartbeatProactiveTask().generate_content(uuid4(), target, "de")

        assert result.title == title_of(HeartbeatNature.DEPARTURE, "de")
        assert result.delivery is not None
        assert (result.delivery.expires_at, result.delivery.urgent) == (starts, True)
