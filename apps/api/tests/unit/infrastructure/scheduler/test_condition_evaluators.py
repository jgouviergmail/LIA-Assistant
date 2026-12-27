"""Condition evaluators (ADR-322) — facts with a stable identity, read on the record.

What must hold:

- the registry covers EXACTLY the domain's ``CONDITION_TYPES`` (ADR-085), and
  every type reads a section the ``routine_condition`` surface declares;
- each evaluator returns FACTS keyed by what they ARE, never by how they are
  displayed: a task keeps its key when its « days until due » moves, an event
  when « 09:00 tomorrow » becomes « 09:00 », a document when it is edited
  again, a forecast when its hour shifts within the same day;
- a calendar condition honours the window it publishes (``within_hours``)
  and announces what is coming up, never what already started;
- ``evaluate_condition`` never raises, opens the accounting and the
  consultation register around the read, files a consultation only for a
  source it actually OPENED, and names why a source could not be read;
- LIA's own records are watched the same way (ADR-322 amendment 2026-12-04):
  an article, an SMS, a ticket's need, a level reached today, a birthday — each
  keyed by what it is, each read through the door that holds its feature's
  gates, and a feature switched off or a consent not given is « not configured ».
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, get_args
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import OperationalError
from structlog.testing import capture_logs

from src.core.config import settings
from src.core.constants import (
    CONTACTS_BIRTHDAYS_DIRECTORY_MAX,
    ROUTINE_BOARD_WATCH_MAX_TICKETS,
    ROUTINE_WATCH_MAX_ITEMS,
)
from src.core.exceptions import AuthorizationError, ResourceConflictError
from src.domains.briefing.awaited_mail import AwaitedMail
from src.domains.briefing.exceptions import ConnectorAccessError, ConnectorNotConfiguredError
from src.domains.briefing.schemas import (
    AgendaData,
    AgendaEventItem,
    BirthdaysData,
    DocumentItem,
    DocumentsData,
    ForecastAlert,
    ForecastAlertKind,
    HealthData,
    HealthKind,
    HealthSummaryItem,
    TaskItem,
    TasksData,
)
from src.domains.connectors.birthdays import BirthdayItem
from src.domains.health_metrics.kinds import HEALTH_KINDS, AggregationMethod
from src.domains.news.translation.schemas import NewsListedPart
from src.domains.scheduled_actions.condition_schemas import HEALTH_CONDITION_METRICS
from src.domains.scheduled_actions.models import CONDITION_TYPES
from src.domains.shared.consultation_surfaces import CONSULTATION_SURFACES
from src.domains.sms.summary import SmsExcerpt
from src.domains.workboard.summary_queries import TicketNeed
from src.infrastructure.scheduler.condition_evaluators import (
    CONDITION_EVALUATORS,
    CONDITION_SECTIONS,
    CONSULTATION_SURFACE,
    ConditionVerdict,
    _key,
    evaluate_condition,
)
from tests.helpers.news_lists import listed_article, listed_page

pytestmark = pytest.mark.unit

_MODULE = "src.infrastructure.scheduler.condition_evaluators"
_FETCHERS = "src.domains.briefing.fetchers"
_WEATHER_FETCHERS = "src.domains.briefing.weather_fetchers"
_AWAITED_MAIL = "src.domains.briefing.awaited_mail.fetch_awaited_mail"
#: The weather readers moved to their own module; every other source stays in ``fetchers``.
_WEATHER_TARGETS = frozenset({"fetch_forecast_alert", "fetch_weather"})
NOW = datetime(2026, 9, 25, 12, 0, tzinfo=UTC)


def _user() -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), language="fr", timezone="Europe/Paris")


def _task(
    title: str, *, overdue: bool, task_id: str | None, days: int = -1, due: str | None = None
) -> TaskItem:
    return TaskItem(title=title, due_date_iso=due, days_until_due=days, overdue=overdue, id=task_id)


def _event(
    title: str, start_at: datetime | None, *, event_id: str, shown: str = "14:00"
) -> AgendaEventItem:
    return AgendaEventItem(
        title=title,
        start_local=shown,
        end_local=None,
        location=None,
        id=event_id,
        start_at=start_at,
    )


@asynccontextmanager
async def _nothing(*_args: Any, **_kwargs: Any) -> AsyncIterator[list[Any]]:
    yield []


async def _evaluate(
    config: dict[str, Any],
    *,
    at: Mapping[str, Any] | None = None,
    now: datetime = NOW,
    **patches: Any,
) -> tuple[ConditionVerdict, MagicMock]:
    """Run the REAL wrapper with the register and the accounting observed.

    Args:
        config: The stored condition.
        at: Readers outside the briefing's fetchers, by their dotted path.
        now: The instant the check runs at.
        **patches: The briefing's fetchers, by name.
    """
    recorder = MagicMock()
    with (
        patch(f"{_MODULE}.record_surface_consultations", recorder),
        patch(f"{_MODULE}.out_of_turn_spend", MagicMock(side_effect=lambda *a, **k: _nothing())),
        patch(f"{_MODULE}.now_utc", return_value=now),
    ):
        for target, value in patches.items():
            module = _WEATHER_FETCHERS if target in _WEATHER_TARGETS else _FETCHERS
            patch(f"{module}.{target}", value).start()
        for target, value in (at or {}).items():
            patch(target, value).start()
        try:
            verdict = await evaluate_condition(
                _user(), config, run_id="routine_condition_test", session_id="scheduled_action_x"
            )
        finally:
            patch.stopall()
    return verdict, recorder


class TestTheRegistries:
    def test_every_condition_type_has_an_evaluator(self) -> None:
        # Both directions: a missing evaluator AND a stray one fail (ADR-085).
        assert set(CONDITION_EVALUATORS) == set(CONDITION_TYPES)

    def test_every_condition_type_reads_a_declared_section(self) -> None:
        declared = CONSULTATION_SURFACES[CONSULTATION_SURFACE].domains
        assert set(CONDITION_SECTIONS) == set(CONDITION_TYPES)
        assert set(CONDITION_SECTIONS.values()) <= set(declared)

    def test_the_surface_files_the_persons_own_standing_instruction(self) -> None:
        # Nobody schedules a check: the person asked LIA to watch, and every
        # read happens because of that instruction — what ``scheduled`` names.
        assert CONSULTATION_SURFACES[CONSULTATION_SURFACE].source == "scheduled"


class TestTasks:
    async def test_each_overdue_task_is_a_fact_of_its_own(self) -> None:
        data = TasksData(
            items=[
                _task("Facture", overdue=True, task_id="t1"),
                _task("Facture", overdue=True, task_id="t2"),
                _task("Courses", overdue=False, task_id="t3"),
            ],
            overdue_count=2,
        )
        fetch = AsyncMock(return_value=data)
        verdict, _ = await _evaluate({"type": "task_overdue"}, fetch_tasks=fetch)

        assert len(verdict.keys) == 2
        assert verdict.note_for(verdict.keys) == "Overdue tasks: Facture, Facture"
        # The newest overdue task is the one the card's oldest-first cut drops.
        assert fetch.await_args.kwargs["whole_page"] is True

    async def test_a_task_keeps_its_key_as_its_due_date_recedes(self) -> None:
        first = TasksData(
            items=[_task("Facture", overdue=True, task_id="t1", days=-1, due="2026-09-24")],
            overdue_count=1,
        )
        later = TasksData(
            items=[_task("Facture", overdue=True, task_id="t1", days=-2, due="2026-09-24")],
            overdue_count=1,
        )
        one, _ = await _evaluate(
            {"type": "task_overdue"}, fetch_tasks=AsyncMock(return_value=first)
        )
        two, _ = await _evaluate(
            {"type": "task_overdue"}, fetch_tasks=AsyncMock(return_value=later)
        )

        assert one.keys == two.keys

    async def test_a_task_overdue_again_after_a_new_due_date_is_a_new_fact(self) -> None:
        # Pushed back once, overdue again: the person has not been told about
        # THIS lateness, and the task id alone would have kept them silent.
        first = TasksData(
            items=[_task("Facture", overdue=True, task_id="t1", due="2026-09-20")],
            overdue_count=1,
        )
        again = TasksData(
            items=[_task("Facture", overdue=True, task_id="t1", due="2026-09-24")],
            overdue_count=1,
        )
        one, _ = await _evaluate(
            {"type": "task_overdue"}, fetch_tasks=AsyncMock(return_value=first)
        )
        two, _ = await _evaluate(
            {"type": "task_overdue"}, fetch_tasks=AsyncMock(return_value=again)
        )

        assert one.keys != two.keys

    async def test_no_overdue_task_is_no_fact(self) -> None:
        data = TasksData(items=[_task("Courses", overdue=False, task_id="t3")], overdue_count=0)
        verdict, _ = await _evaluate(
            {"type": "task_overdue"}, fetch_tasks=AsyncMock(return_value=data)
        )

        assert verdict.met is False
        assert verdict.error is None


class TestWeather:
    @staticmethod
    def _alert(
        kind: ForecastAlertKind, starts_at: datetime, shown: str, percent: int | None = 80
    ) -> ForecastAlert:
        return ForecastAlert(
            kind=kind, time=shown, starts_at=starts_at, precipitation_percent=percent
        )

    async def test_the_rule_read_is_the_published_one(self) -> None:
        # Horizon, strict threshold and kinds come from the settings and the
        # routine — never a figure typed in the evaluator (ADR-184).
        fetch = AsyncMock(return_value=None)
        await _evaluate(
            {"type": "weather_change", "kinds": ["snow", "rain"]}, fetch_forecast_alert=fetch
        )

        kwargs = fetch.await_args.kwargs
        rule = kwargs["rule"]
        assert rule.horizon == timedelta(hours=settings.scheduled_actions_weather_horizon_hours)
        assert (
            rule.min_precipitation_percent
            == settings.scheduled_actions_weather_min_precipitation_percent
        )
        assert rule.kinds == {ForecastAlertKind.SNOW, ForecastAlertKind.RAIN}
        assert kwargs["now"] == NOW

    async def test_no_kinds_stored_watches_every_kind(self) -> None:
        fetch = AsyncMock(return_value=None)
        await _evaluate({"type": "weather_change"}, fetch_forecast_alert=fetch)

        assert fetch.await_args.kwargs["rule"].kinds == frozenset(ForecastAlertKind)

    async def test_a_selection_of_a_shape_no_writer_produces_watches_every_kind(self) -> None:
        # Read forgivingly: « "rain" » must not become the letters r, a, i, n.
        fetch = AsyncMock(return_value=None)
        await _evaluate({"type": "weather_change", "kinds": "rain"}, fetch_forecast_alert=fetch)

        assert fetch.await_args.kwargs["rule"].kinds == frozenset(ForecastAlertKind)

    async def test_only_unknown_kinds_stored_is_never_met(self) -> None:
        # A config written by another release: nothing it names can be watched,
        # and an empty selection is not « every kind ».
        rain = self._alert(ForecastAlertKind.RAIN, NOW + timedelta(hours=1), "13:00")
        fetch = AsyncMock(return_value=rain)
        verdict, _ = await _evaluate(
            {"type": "weather_change", "kinds": ["hail"]}, fetch_forecast_alert=fetch
        )

        assert fetch.await_args.kwargs["rule"].kinds == frozenset()
        assert verdict.met is False
        assert verdict.error is None

    async def test_the_note_states_the_day_the_hour_the_chance_and_the_source(self) -> None:
        # « rain expected around 20:00 » alone let the run check TODAY at 20:00
        # and answer that nothing was changing.
        rain = self._alert(ForecastAlertKind.RAIN, NOW + timedelta(hours=2), "14:00")
        met, _ = await _evaluate(
            {"type": "weather_change", "kinds": ["rain"]},
            fetch_forecast_alert=AsyncMock(return_value=rain),
        )

        assert met.note_for(met.keys) == (
            "Weather alert: rain expected around 14:00 on 2026-09-25 (Europe/Paris), "
            "80% chance of precipitation (source: Google Weather)"
        )

    async def test_a_change_with_no_stated_chance_says_none(self) -> None:
        rain = self._alert(ForecastAlertKind.RAIN, NOW + timedelta(hours=2), "14:00", None)
        met, _ = await _evaluate(
            {"type": "weather_change"}, fetch_forecast_alert=AsyncMock(return_value=rain)
        )

        assert met.note_for(met.keys) == (
            "Weather alert: rain expected around 14:00 on 2026-09-25 (Europe/Paris) "
            "(source: Google Weather)"
        )

    async def test_the_day_is_the_persons_local_day(self) -> None:
        # 23:30 UTC is already the next day in Paris.
        late = self._alert(
            ForecastAlertKind.SNOW, datetime(2026, 9, 25, 23, 30, tzinfo=UTC), "01:30"
        )
        met, _ = await _evaluate(
            {"type": "weather_change"}, fetch_forecast_alert=AsyncMock(return_value=late)
        )

        assert "on 2026-09-26 (Europe/Paris)" in (met.note_for(met.keys) or "")

    async def test_a_forecast_moving_within_the_day_is_the_same_fact(self) -> None:
        at_three = self._alert(
            ForecastAlertKind.RAIN, datetime(2026, 9, 25, 13, 0, tzinfo=UTC), "15:00"
        )
        at_six = self._alert(
            ForecastAlertKind.RAIN, datetime(2026, 9, 25, 16, 0, tzinfo=UTC), "18:00", 60
        )
        one, _ = await _evaluate(
            {"type": "weather_change"}, fetch_forecast_alert=AsyncMock(return_value=at_three)
        )
        two, _ = await _evaluate(
            {"type": "weather_change"}, fetch_forecast_alert=AsyncMock(return_value=at_six)
        )

        assert one.keys == two.keys

    async def test_tomorrows_rain_at_the_same_hour_is_a_new_fact(self) -> None:
        # The old fingerprint read 'HH:MM' only: tomorrow's rain was deduped.
        today = self._alert(
            ForecastAlertKind.RAIN, datetime(2026, 9, 25, 13, 0, tzinfo=UTC), "15:00"
        )
        tomorrow = self._alert(
            ForecastAlertKind.RAIN, datetime(2026, 9, 26, 13, 0, tzinfo=UTC), "15:00"
        )
        one, _ = await _evaluate(
            {"type": "weather_change"}, fetch_forecast_alert=AsyncMock(return_value=today)
        )
        two, _ = await _evaluate(
            {"type": "weather_change"}, fetch_forecast_alert=AsyncMock(return_value=tomorrow)
        )

        assert one.keys != two.keys

    async def test_the_lean_forecast_read_is_the_one_used(self) -> None:
        # The card's full read would bill a city name, air quality and pollen
        # on every check — none of which a condition reads.
        full = AsyncMock()
        await _evaluate(
            {"type": "weather_change"},
            fetch_forecast_alert=AsyncMock(return_value=None),
            fetch_weather=full,
        )

        full.assert_not_awaited()


class TestMail:
    """What matches is the reader's own subject (``briefing/test_awaited_mail.py``)."""

    async def test_each_mail_awaited_is_a_fact_told_by_its_subject(self) -> None:
        fetch = AsyncMock(
            return_value=[
                AwaitedMail(identity="m1", subject="Re: devis"),
                AwaitedMail(identity="m2", subject="Re: devis"),
            ]
        )
        verdict, _ = await _evaluate(
            {"type": "mail_match", "query": " devis "}, at={_AWAITED_MAIL: fetch}
        )

        assert len(verdict.keys) == 2
        assert verdict.note_for(verdict.keys) == "Matching mails: Re: devis, Re: devis"
        assert fetch.await_args.kwargs["query"] == "devis"

    async def test_a_mail_announced_before_the_folders_were_read_stays_announced(self) -> None:
        """Its key is the one the inbox's reading gave it: an upgrade announces nothing twice."""
        fetch = AsyncMock(return_value=[AwaitedMail(identity="m1", subject="Devis")])
        verdict, _ = await _evaluate(
            {"type": "mail_match", "query": "devis"}, at={_AWAITED_MAIL: fetch}
        )

        assert list(verdict.keys) == [_key("mail", "m1")]

    async def test_no_mail_awaited_is_no_fact(self) -> None:
        verdict, _ = await _evaluate(
            {"type": "mail_match", "query": "devis"}, at={_AWAITED_MAIL: AsyncMock(return_value=[])}
        )

        assert verdict.met is False
        assert verdict.error is None


class TestDocuments:
    async def test_editing_a_document_again_is_not_a_new_fact(self) -> None:
        first = DocumentsData(items=[DocumentItem(name="Budget", modified_local="10:02", id="d1")])
        edited = DocumentsData(items=[DocumentItem(name="Budget", modified_local="10:12", id="d1")])
        one, _ = await _evaluate(
            {"type": "document_added"}, fetch_documents=AsyncMock(return_value=first)
        )
        two, _ = await _evaluate(
            {"type": "document_added"}, fetch_documents=AsyncMock(return_value=edited)
        )

        assert one.keys == two.keys
        assert one.note_for(one.keys) == "Recent documents: Budget"


class TestCalendar:
    async def test_the_published_window_is_the_window_read(self) -> None:
        fetch = AsyncMock(return_value=AgendaData(events=[]))
        await _evaluate({"type": "calendar_event", "within_hours": 6}, fetch_agenda=fetch)
        await _evaluate({"type": "calendar_event"}, fetch_agenda=fetch)

        windows = [call.kwargs["lookahead_hours"] for call in fetch.await_args_list]
        assert windows == [6, 4]

    async def test_an_event_that_already_started_is_not_coming_up(self) -> None:
        agenda = AgendaData(
            events=[
                _event("Standup", NOW - timedelta(minutes=10), event_id="e1"),
                _event("Comité", NOW + timedelta(hours=2), event_id="e2"),
            ]
        )
        verdict, _ = await _evaluate(
            {"type": "calendar_event"}, fetch_agenda=AsyncMock(return_value=agenda)
        )

        assert verdict.note_for(verdict.keys) == "Upcoming events: Comité (14:00)"

    async def test_the_title_filter_is_optional(self) -> None:
        agenda = AgendaData(
            events=[_event("Comité produit", NOW + timedelta(hours=1), event_id="e1")]
        )
        fetch = AsyncMock(return_value=agenda)
        any_event, _ = await _evaluate({"type": "calendar_event"}, fetch_agenda=fetch)
        matching, _ = await _evaluate(
            {"type": "calendar_event", "query": "comité"}, fetch_agenda=fetch
        )
        miss, _ = await _evaluate(
            {"type": "calendar_event", "query": "dentiste"}, fetch_agenda=fetch
        )

        assert any_event.met and matching.met
        assert miss.met is False

    async def test_midnight_rewording_the_start_does_not_make_it_new(self) -> None:
        start = NOW + timedelta(hours=3)
        before = AgendaData(events=[_event("Vol", start, event_id="e1", shown="09:00 demain")])
        after = AgendaData(events=[_event("Vol", start, event_id="e1", shown="09:00")])
        one, _ = await _evaluate(
            {"type": "calendar_event"}, fetch_agenda=AsyncMock(return_value=before)
        )
        two, _ = await _evaluate(
            {"type": "calendar_event"}, fetch_agenda=AsyncMock(return_value=after)
        )

        assert one.keys == two.keys

    async def test_an_event_with_no_readable_start_is_never_keyed_on_its_display(self) -> None:
        before = AgendaData(events=[_event("Vol", None, event_id="e1", shown="09:00 demain")])
        after = AgendaData(events=[_event("Vol", None, event_id="e1", shown="09:00")])
        one, _ = await _evaluate(
            {"type": "calendar_event"}, fetch_agenda=AsyncMock(return_value=before)
        )
        two, _ = await _evaluate(
            {"type": "calendar_event"}, fetch_agenda=AsyncMock(return_value=after)
        )

        assert one.keys == two.keys


class TestTheRecord:
    """Accounted, recorded, and never a crash."""

    async def test_an_opened_source_is_one_consultation_under_the_routine_surface(self) -> None:
        data = TasksData(items=[], overdue_count=0)
        _, recorder = await _evaluate(
            {"type": "task_overdue"}, fetch_tasks=AsyncMock(return_value=data)
        )

        recorder.assert_called_once()
        kwargs = recorder.call_args.kwargs
        assert kwargs["surface"] == CONSULTATION_SURFACE
        assert list(kwargs["opened"]) == ["tasks"]
        assert list(kwargs["failed"]) == []

    async def test_a_source_that_refused_is_named_as_failed(self) -> None:
        refusal = AsyncMock(side_effect=ConnectorAccessError("email", "network", "down"))
        with capture_logs() as logs:
            verdict, recorder = await _evaluate(
                {"type": "mail_match", "query": "devis"}, at={_AWAITED_MAIL: refusal}
            )

        assert verdict.error == "unavailable"
        assert verdict.met is False
        assert list(recorder.call_args.kwargs["failed"]) == ["mails"]
        # The source's own answer, in its bounded vocabulary: no traceback for it.
        (failure,) = [log for log in logs if log["event"] == "routine_condition_evaluation_failed"]
        assert (failure["log_level"], failure["error_code"]) == ("warning", "network")
        assert "exc_info" not in failure

    async def test_a_source_nobody_connected_was_never_opened(self) -> None:
        # No connector: nothing was asked, so nothing is filed — and the person
        # is told what to fix rather than « unavailable ».
        missing = AsyncMock(side_effect=ConnectorNotConfiguredError("tasks"))
        verdict, recorder = await _evaluate({"type": "task_overdue"}, fetch_tasks=missing)

        assert verdict.error == "not_configured"
        recorder.assert_not_called()

    async def test_an_unexpected_failure_never_escapes_and_says_where_it_broke(self) -> None:
        """Not a source's answer: the check itself broke. Logged like a source's
        refusal, a ``TypeError`` kept every page watch from reading anything from
        v6.0.0 on, its owner told « the source did not answer » (found
        2026-11-30 by reproducing the read, the log naming no place)."""
        crash = AsyncMock(side_effect=TypeError("A checked URL requires PinnedAsyncClient"))
        with capture_logs() as logs:
            verdict, recorder = await _evaluate({"type": "task_overdue"}, fetch_tasks=crash)

        assert verdict.error == "unavailable"
        assert list(recorder.call_args.kwargs["failed"]) == ["tasks"]
        (failure,) = [
            log for log in logs if log["event"] == "routine_condition_evaluation_unexpected_error"
        ]
        assert (failure["log_level"], failure["error_type"]) == ("error", "TypeError")
        assert failure["exc_info"] is True
        assert not [log for log in logs if log["event"] == "routine_condition_evaluation_failed"]

    async def test_an_unknown_stored_type_reads_nothing(self) -> None:
        verdict, recorder = await _evaluate({"type": "moon_phase"})

        assert verdict.error == "unavailable"
        recorder.assert_not_called()

    async def test_the_read_is_accounted_on_the_routines_own_run(self) -> None:
        spend = MagicMock(side_effect=lambda *a, **k: _nothing())
        with (
            patch(f"{_MODULE}.record_surface_consultations", MagicMock()),
            patch(f"{_MODULE}.out_of_turn_spend", spend),
            patch(
                f"{_FETCHERS}.fetch_tasks",
                AsyncMock(return_value=TasksData(items=[], overdue_count=0)),
            ),
        ):
            user = _user()
            await evaluate_condition(
                user,
                {"type": "task_overdue"},
                run_id="routine_condition_r1",
                session_id="scheduled_action_r",
            )

        spend.assert_called_once_with("routine_condition_r1", user.id, "scheduled_action_r")


class TestAWatchedPage:
    """ADR-387: each line of a public page is a fact — and another site's words."""

    URL = "https://shop.example.org/chair"

    async def _page(
        self, config: dict[str, Any], answer: Any
    ) -> tuple[ConditionVerdict, MagicMock, AsyncMock]:
        from src.infrastructure.scheduler.page_reading import PageReading

        read = (
            AsyncMock(side_effect=answer)
            if isinstance(answer, Exception)
            else AsyncMock(return_value=PageReading(url=self.URL, lines=answer, total=len(answer)))
        )
        with patch(f"{_MODULE}.read_page", read):
            verdict, recorder = await _evaluate(config)
        return verdict, recorder, read

    async def test_each_line_is_a_fact_keyed_by_what_it_says(self) -> None:
        config = {"type": "page_change", "url": self.URL, "contains": "€"}
        lines = ("Prix : 349,99 €", "Livraison 9,90 €")

        verdict, recorder, read = await self._page(config, lines)
        again, _, _ = await self._page(config, lines)

        read.assert_awaited_once_with(self.URL, contains="€")
        assert [fact.label for fact in verdict.facts] == list(lines)
        assert len(set(verdict.keys)) == 2
        assert again.keys == verdict.keys
        assert list(recorder.call_args.kwargs["opened"]) == ["page"]

    async def test_the_run_is_shown_the_new_lines_alone_as_another_sites_words(self) -> None:
        verdict, _, _ = await self._page(
            {"type": "page_change", "url": self.URL}, ("Prix : 349,99 €", "En stock")
        )

        note = verdict.note_for([verdict.keys[1]], first=False)

        assert note is not None
        assert "the 1 line(s) that follow appeared on it since it was last reported" in note
        assert "En stock" in note and "Prix" not in note
        assert f'source="{self.URL}" type="watched_page"' in note

    async def test_a_first_reading_is_told_as_such(self) -> None:
        verdict, _, _ = await self._page({"type": "page_change", "url": self.URL}, ("En stock",))

        note = verdict.note_for(verdict.keys, first=True)

        assert note is not None and "there is no earlier reading to compare with" in note

    async def test_a_page_longer_than_what_is_watched_is_said_to_the_run(self) -> None:
        """The reading's total reaches the note: a cut is stated, never silent."""
        from src.infrastructure.scheduler.page_reading import PageReading

        reading = PageReading(url=self.URL, lines=("En stock", "Prix : 349,99 €"), total=39)
        with patch(f"{_MODULE}.read_page", AsyncMock(return_value=reading)):
            verdict, _recorder = await _evaluate({"type": "page_change", "url": self.URL})

        note = verdict.note_for(verdict.keys, first=True)

        assert note is not None
        assert "Only the first 2 line(s) of this page are watched; it holds 37 more" in note

    async def test_an_address_leading_to_no_public_page_is_not_configured(self) -> None:
        from src.infrastructure.scheduler.page_reading import PageNotPublicError

        verdict, recorder, _ = await self._page(
            {"type": "page_change", "url": self.URL}, PageNotPublicError()
        )

        assert verdict.error == "not_configured"
        recorder.assert_not_called()

    @pytest.mark.parametrize("error_code", ["http_error", "unstable"])
    async def test_a_page_that_could_not_be_read_is_unavailable_and_filed_as_failed(
        self, error_code: str
    ) -> None:
        from src.infrastructure.scheduler.page_reading import PageUnreadableError

        with capture_logs() as logs:
            verdict, recorder, _ = await self._page(
                {"type": "page_change", "url": self.URL}, PageUnreadableError(error_code)
            )

        assert verdict.error == "unavailable"
        assert list(recorder.call_args.kwargs["failed"]) == ["page"]
        # How the page refused is said, in its bounded vocabulary: the log is its one reader.
        (failure,) = [log for log in logs if log["event"] == "routine_condition_evaluation_failed"]
        assert (failure["log_level"], failure["error_code"]) == ("warning", error_code)
        assert "exc_info" not in failure

    def test_another_condition_keeps_its_one_line_note(self) -> None:
        from src.infrastructure.scheduler.condition_evaluators import ConditionFact

        verdict = ConditionVerdict(
            facts=(ConditionFact(key="k", label="Facture"),), note_prefix="Matching mails: "
        )

        assert verdict.note_for(["k"], first=True) == "Matching mails: Facture"


_NEWS_MATCHES = "src.domains.briefing.news_card.fetch_news_matches"
_SMS_SIGNAL = "src.domains.sms.summary.read_sms_signal"
_BOARD_NEEDS = "src.domains.briefing.workboard_card.fetch_board_needs"


def _news(
    *articles: tuple[str | None, str], to_check: tuple[NewsListedPart, ...] = ()
) -> AsyncMock:
    """The News door answering these (title, source) articles, with the parts in doubt."""
    return AsyncMock(
        return_value=listed_page(
            *(
                listed_article(title, source, figures_to_check=to_check, identity=UUID(int=index))
                for index, (title, source) in enumerate(articles, start=1)
            )
        )
    )


class TestNews:
    async def test_each_matching_article_is_a_fact_named_by_its_title(self) -> None:
        door = _news(("Accord sur le climat", "Le Monde"), (None, "Reuters"))
        verdict, recorder = await _evaluate(
            {"type": "news_match", "query": " climat "}, at={_NEWS_MATCHES: door}
        )

        assert len(set(verdict.keys)) == 2
        # An article whose title is not prepared yet is named by its publication.
        assert verdict.note_for(verdict.keys) == "New articles: Accord sur le climat, Reuters"
        asked = door.await_args.kwargs
        assert (asked["search"], asked["limit"]) == ("climat", ROUTINE_WATCH_MAX_ITEMS)
        assert asked["language"] == "fr"
        assert list(recorder.call_args.kwargs["opened"]) == ["news"]

    async def test_a_title_whose_figure_is_in_doubt_is_noted_as_such(self) -> None:
        config = {"type": "news_match", "query": "climat"}
        title = ("Climat : 12 000 mesures", "Reuters")
        doubtful, _ = await _evaluate(config, at={_NEWS_MATCHES: _news(title, to_check=("title",))})
        # The note tells the title alone: a doubt in the lead concerns nothing it says.
        lead, _ = await _evaluate(config, at={_NEWS_MATCHES: _news(title, to_check=("preview",))})

        note = doubtful.note_for(doubtful.keys)
        assert note is not None
        assert note.startswith("New articles: Climat : 12 000 mesures (")
        assert "not verified" in note
        assert lead.note_for(lead.keys) == "New articles: Climat : 12 000 mesures"
        # The doubt is no new fact: a watch that told the article does not tell it again.
        assert doubtful.keys == lead.keys

    async def test_an_article_keeps_its_key_whatever_its_title_becomes(self) -> None:
        config = {"type": "news_match", "query": "climat"}
        before, _ = await _evaluate(config, at={_NEWS_MATCHES: _news((None, "Reuters"))})
        after, _ = await _evaluate(
            config, at={_NEWS_MATCHES: _news(("Climat : un accord", "Reuters"))}
        )
        assert before.keys == after.keys

    async def test_news_switched_off_or_without_a_source_was_never_opened(self) -> None:
        closed = AsyncMock(side_effect=ConnectorNotConfiguredError("news"))
        verdict, recorder = await _evaluate(
            {"type": "news_match", "query": "climat"}, at={_NEWS_MATCHES: closed}
        )
        assert verdict.error == "not_configured"
        recorder.assert_not_called()


def _sms(display_name: str, sender: str, body: str, *, index: int) -> SmsExcerpt:
    return SmsExcerpt(
        id=UUID(int=index),
        sender=sender,
        display_name=display_name,
        identity_source="contact",
        received_at=NOW,
        date_kind="received",
        body_excerpt=body,
        body_truncated=False,
    )


_MESSAGES = [
    _sms("Marie", "+33600000001", "On se voit demain ?", index=1),
    _sms("", "MaBanque", "Votre carte est disponible en agence", index=2),
]


def _signal(messages: list[SmsExcerpt] | None = None) -> AsyncMock:
    return AsyncMock(
        return_value=SimpleNamespace(messages=_MESSAGES if messages is None else messages)
    )


class TestSms:
    @pytest.fixture(autouse=True)
    def _sms_on(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "sms_enabled", True)

    async def test_each_received_sms_is_a_fact_named_by_its_sender_never_its_words(self) -> None:
        read = _signal()
        verdict, recorder = await _evaluate({"type": "sms_received"}, at={_SMS_SIGNAL: read})

        note = verdict.note_for(verdict.keys)
        assert note == "New SMS from: Marie, MaBanque"
        # The words stay in the store: the run reads them through its own tools.
        assert "carte" not in note and "demain" not in note
        # No filter given: every SMS of the window is watched.
        assert read.await_args.kwargs == {"limit": ROUTINE_WATCH_MAX_ITEMS, "matching": None}
        assert list(recorder.call_args.kwargs["opened"]) == ["sms"]

    async def test_the_filter_is_judged_behind_the_door_where_the_text_is_whole(self) -> None:
        # The check holds an excerpt at most: a word past it would never match here.
        read = _signal([_MESSAGES[1]])
        verdict, _ = await _evaluate(
            {"type": "sms_received", "query": "  carte "}, at={_SMS_SIGNAL: read}
        )
        assert read.await_args.kwargs["matching"] == "carte"
        assert verdict.note_for(verdict.keys) == "New SMS from: MaBanque"

    async def test_sms_the_assistant_may_not_read_were_never_opened(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        refused = AsyncMock(side_effect=AuthorizationError())
        verdict, recorder = await _evaluate({"type": "sms_received"}, at={_SMS_SIGNAL: refused})
        assert verdict.error == "not_configured"
        recorder.assert_not_called()

        # The deployment keeps no SMS at all: nothing is even asked.
        monkeypatch.setattr(settings, "sms_enabled", False)
        read = _signal()
        verdict, _ = await _evaluate({"type": "sms_received"}, at={_SMS_SIGNAL: read})
        assert verdict.error == "not_configured"
        read.assert_not_awaited()

    @pytest.mark.parametrize(
        "failure",
        [
            # An SMS arriving while they are read, a directory that does not answer in
            # time, the store refusing its statement.
            ResourceConflictError("sms"),
            TimeoutError(),
            OperationalError("select", {}, Exception("statement timeout")),
        ],
    )
    async def test_a_read_that_could_not_end_is_read_again_at_the_next_check(
        self, failure: Exception
    ) -> None:
        with capture_logs() as logs:
            verdict, recorder = await _evaluate(
                {"type": "sms_received"}, at={_SMS_SIGNAL: AsyncMock(side_effect=failure)}
            )

        assert verdict.error == "unavailable"
        assert list(recorder.call_args.kwargs["failed"]) == ["sms"]
        # A source's own answer, never a defect of the check: no traceback for it.
        assert [log["event"] for log in logs if log["log_level"] == "error"] == []

    async def test_a_directory_that_never_answers_is_cut_at_the_doors_own_bound(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "sms_identity_timeout_seconds", 0.01)

        async def never(*_args: Any, **_kwargs: Any) -> None:
            await asyncio.Event().wait()

        verdict, _ = await _evaluate({"type": "sms_received"}, at={_SMS_SIGNAL: never})
        assert verdict.error == "unavailable"


def _health(steps: float | None = None, heart_rate: float | None = None) -> AsyncMock:
    measures: list[tuple[HealthKind, float | None, str]] = [
        ("steps", steps, "steps"),
        ("heart_rate", heart_rate, "bpm"),
    ]
    return AsyncMock(
        return_value=HealthData(
            items=[
                HealthSummaryItem(
                    kind=kind,
                    value_today=value,
                    value_avg_window=None,
                    unit=unit,
                    window_days=14,
                    days_with_data=0,
                )
                for kind, value, unit in measures
            ]
        )
    )


_STEPS_GOAL = {"type": "health_threshold", "metric": "steps", "direction": "above", "value": 10000}


class TestHealth:
    async def test_a_level_reached_today_is_one_fact_for_the_whole_day(self) -> None:
        reached, recorder = await _evaluate(dict(_STEPS_GOAL), fetch_health=_health(steps=10432))
        later, _ = await _evaluate(
            dict(_STEPS_GOAL), fetch_health=_health(steps=14000), now=NOW + timedelta(hours=5)
        )

        assert reached.note_for(reached.keys) == (
            "Health measure: steps is 10432 steps today (2026-09-25), above the level of 10000"
        )
        # More steps the same day is the same goal reached: told once.
        assert reached.keys == later.keys
        assert list(recorder.call_args.kwargs["opened"]) == ["health"]

    async def test_the_same_level_reached_tomorrow_is_told_again(self) -> None:
        today, _ = await _evaluate(dict(_STEPS_GOAL), fetch_health=_health(steps=10432))
        tomorrow, _ = await _evaluate(
            dict(_STEPS_GOAL), fetch_health=_health(steps=10432), now=NOW + timedelta(days=1)
        )
        assert today.keys != tomorrow.keys

    async def test_the_day_is_the_persons_local_day(self) -> None:
        # 23:30 UTC on the 25th is already the 26th in Paris.
        late, _ = await _evaluate(
            dict(_STEPS_GOAL),
            fetch_health=_health(steps=10432),
            now=datetime(2026, 9, 25, 23, 30, tzinfo=UTC),
        )
        assert "(2026-09-26)" in (late.note_for(late.keys) or "")

    async def test_a_read_crossing_midnight_never_spends_the_new_days_key(self) -> None:
        # 21:59:59 UTC is 23:59:59 in Paris; the read answers after midnight.
        before = datetime(2026, 9, 25, 21, 59, 59, tzinfo=UTC)
        read = _health(steps=10432)
        clock = MagicMock(
            side_effect=lambda: before if not read.await_count else before + timedelta(seconds=2)
        )
        crossing, _ = await _evaluate(
            dict(_STEPS_GOAL), fetch_health=read, at={f"{_MODULE}.now_utc": clock}
        )
        next_day, _ = await _evaluate(
            dict(_STEPS_GOAL),
            fetch_health=_health(steps=10432),
            now=before + timedelta(minutes=10),
        )
        # Filed under the day that ended: the new day's own level is still to be told.
        assert "(2026-09-25)" in (crossing.note_for(crossing.keys) or "")
        assert crossing.keys != next_day.keys

    @pytest.mark.parametrize(
        ("measures", "config"),
        [
            # Not there yet, no sample today, and a measure nobody recorded.
            ({"steps": 9999}, _STEPS_GOAL),
            ({"steps": None}, _STEPS_GOAL),
            ({"heart_rate": 80}, {**_STEPS_GOAL, "metric": "sleep"}),
        ],
    )
    async def test_a_level_not_reached_is_no_fact(
        self, measures: dict[str, float | None], config: dict[str, Any]
    ) -> None:
        verdict, _ = await _evaluate(dict(config), fetch_health=_health(**measures))
        assert (verdict.met, verdict.error) == (False, None)

    async def test_an_average_may_be_watched_at_or_below_a_level(self) -> None:
        resting = {"type": "health_threshold", "metric": "heart_rate", "direction": "below"}
        low, _ = await _evaluate({**resting, "value": 55}, fetch_health=_health(heart_rate=55))
        high, _ = await _evaluate({**resting, "value": 55}, fetch_health=_health(heart_rate=56))
        assert (low.met, high.met) == (True, False)

    async def test_a_number_is_written_as_a_person_writes_it(self) -> None:
        # Never an exponent for a large level, never an idle decimal for a whole one.
        large, _ = await _evaluate(
            {**_STEPS_GOAL, "value": 1_000_000}, fetch_health=_health(steps=1_250_000.0)
        )
        fine, _ = await _evaluate(
            {
                "type": "health_threshold",
                "metric": "heart_rate",
                "direction": "above",
                "value": 61.5,
            },
            fetch_health=_health(heart_rate=61.75),
        )
        assert "steps is 1250000 steps" in (large.note_for(large.keys) or "")
        assert "the level of 1000000" in (large.note_for(large.keys) or "")
        assert "heart_rate is 61.75 bpm" in (fine.note_for(fine.keys) or "")
        assert "the level of 61.5" in (fine.note_for(fine.keys) or "")

    def test_each_measure_is_watched_the_ways_its_aggregation_allows(self) -> None:
        # The routine's table restates nothing the health kinds own: it is held to them.
        assert set(HEALTH_CONDITION_METRICS) == set(get_args(HealthKind))
        for metric, ways in HEALTH_CONDITION_METRICS.items():
            summed = HEALTH_KINDS[metric].aggregation_method is AggregationMethod.SUM
            # A total only grows through the day: « below » would hold from midnight.
            assert ("below" in ways) is not summed, metric
            assert "above" in ways


def _need(
    index: int, *, waiting: bool = False, late: bool = False, due_at: datetime | None = None
) -> TicketNeed:
    return TicketNeed(
        ticket_id=UUID(int=index),
        title=f"Ticket {index}",
        due_at=due_at,
        waiting=waiting,
        late=late,
    )


def _board(*needs: TicketNeed) -> AsyncMock:
    return AsyncMock(return_value=list(needs))


#: 22:30 UTC on the 24th is already the 25th in Paris.
_DUE = datetime(2026, 9, 24, 22, 30, tzinfo=UTC)


class TestWorkboard:
    async def test_each_reason_a_ticket_needs_the_person_is_a_fact(self) -> None:
        board = _board(_need(1, waiting=True), _need(2, late=True, due_at=_DUE))
        verdict, recorder = await _evaluate({"type": "ticket_needs_me"}, at={_BOARD_NEEDS: board})

        assert verdict.note_for(verdict.keys) == (
            "Tickets needing you: Ticket 1 (waiting on you), Ticket 2 (late since 2026-09-25)"
        )
        # The whole board, never a page of it: its ledger is a snapshot.
        assert board.await_args.kwargs["limit"] == ROUTINE_BOARD_WATCH_MAX_TICKETS
        assert list(recorder.call_args.kwargs["opened"]) == ["workboard"]

    async def test_a_late_ticket_lia_asks_about_has_a_new_need_and_keeps_the_one_it_had(
        self,
    ) -> None:
        async def keys(need: TicketNeed) -> set[str]:
            verdict, _ = await _evaluate(
                {"type": "ticket_needs_me"}, at={_BOARD_NEEDS: _board(need)}
            )
            return set(verdict.keys)

        late = await keys(_need(1, late=True, due_at=_DUE))
        both = await keys(_need(1, late=True, waiting=True, due_at=_DUE))
        # The question is news; the lateness, already told, is not told again.
        assert len(late) == 1 and len(both) == 2 and late < both
        # Answered, the ticket is back to what it was: nothing new.
        assert await keys(_need(1, late=True, due_at=_DUE)) == late
        # A late ticket stays the same need whatever its due date is moved to in the past.
        assert await keys(_need(1, late=True, due_at=_DUE - timedelta(days=3))) == late

    async def test_a_workboard_switched_off_was_never_opened(self) -> None:
        off = AsyncMock(side_effect=ConnectorNotConfiguredError("workboard"))
        verdict, recorder = await _evaluate({"type": "ticket_needs_me"}, at={_BOARD_NEEDS: off})
        assert verdict.error == "not_configured"
        recorder.assert_not_called()


def _birthday(name: str, days_until: int, *, contact_id: str | None = None) -> BirthdayItem:
    return BirthdayItem(
        contact_name=name, date_iso="--01-01", days_until=days_until, contact_id=contact_id
    )


class TestBirthdays:
    async def test_each_birthday_inside_the_window_is_a_fact_with_its_day(self) -> None:
        book = AsyncMock(
            return_value=BirthdaysData(
                items=[_birthday("Paul", 0), _birthday("Marie Dupont", 2, contact_id="people/1")]
            )
        )
        verdict, recorder = await _evaluate(
            {"type": "birthday_upcoming", "within_days": 2}, fetch_birthdays=book
        )

        assert verdict.note_for(verdict.keys) == (
            "Birthdays: Paul (today, 2026-09-25), Marie Dupont (in 2 day(s), 2026-09-27)"
        )
        # The routine's own window, read whole: never the dashboard card's few.
        assert book.await_args.kwargs["horizon_days"] == 2
        assert book.await_args.kwargs["max_items"] == CONTACTS_BIRTHDAYS_DIRECTORY_MAX
        assert list(recorder.call_args.kwargs["opened"]) == ["birthdays"]

    async def test_no_window_given_watches_the_day_itself(self) -> None:
        book = AsyncMock(return_value=BirthdaysData(items=[_birthday("Paul", 0)]))
        verdict, _ = await _evaluate({"type": "birthday_upcoming"}, fetch_birthdays=book)
        assert book.await_args.kwargs["horizon_days"] == 0
        assert verdict.met is True

    async def test_a_birthday_coming_closer_is_the_same_fact_and_next_years_is_not(self) -> None:
        async def keys(days_until: int, now: datetime) -> list[str]:
            book = AsyncMock(
                return_value=BirthdaysData(
                    items=[_birthday("Marie", days_until, contact_id="people/1")]
                )
            )
            verdict, _ = await _evaluate(
                {"type": "birthday_upcoming", "within_days": 7}, fetch_birthdays=book, now=now
            )
            return verdict.keys

        # A New Year's Day birthday, first seen from the year before.
        eve = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
        in_two_days = await keys(2, eve)
        # Closer, then on the day — in another calendar year: the same birthday, already told.
        assert await keys(1, eve + timedelta(days=1)) == in_two_days
        assert await keys(0, eve + timedelta(days=2)) == in_two_days
        assert await keys(2, eve + timedelta(days=365)) != in_two_days

    async def test_a_contact_book_nobody_connected_was_never_opened(self) -> None:
        missing = AsyncMock(side_effect=ConnectorNotConfiguredError("contacts"))
        verdict, recorder = await _evaluate({"type": "birthday_upcoming"}, fetch_birthdays=missing)
        assert verdict.error == "not_configured"
        recorder.assert_not_called()
