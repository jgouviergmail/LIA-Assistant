"""Every condition trigger, over successive checks, on a real PostgreSQL (ADR-322).

The unit tests prove each evaluator's facts and each executor exit against
doubles. What none of them executes is the LEDGER's life in the table: the
``condition_state`` JSONB written by one check and read back by the next, the
re-arm stored on the row, the run history the daily cap counts. A key lost in
that round trip is a trigger that fires twice, or never again — silently.

Each condition type goes through the same five checks, the executor's own
gate and repository against the real schema, only the SOURCE replaced (the
provider is not what is under test) — a health level apart, whose second fact
is another DAY and has its own test:

1. a first fact fires and is served by a run that answered;
2. the same fact seen again fires nothing, re-arms, and writes no run row;
3. a second fact fires on ITSELF alone;
4. a run that failed leaves it new, so the next check fires it again;
5. a source that cannot be read is said on the ledger, forgetting nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from datetime import timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.local_day import local_today
from src.core.time_utils import now_utc
from src.domains.briefing.exceptions import ConnectorAccessError
from src.domains.briefing.schemas import (
    AgendaData,
    AgendaEventItem,
    BirthdaysData,
    DocumentItem,
    DocumentsData,
    ForecastAlert,
    ForecastAlertKind,
    HealthData,
    HealthSummaryItem,
    MailItem,
    MailsData,
    TaskItem,
    TasksData,
)
from src.domains.connectors.birthdays import BirthdayItem
from src.domains.scheduled_actions.models import (
    CONDITION_TYPES,
    ScheduledActionRun,
    ScheduledRunOutcome,
)
from src.domains.scheduled_actions.repository import ScheduledActionRepository
from src.domains.scheduled_actions.runs import record_run
from src.domains.scheduled_actions.schemas import ConditionConfig, ScheduledActionCreate
from src.domains.scheduled_actions.service import ScheduledActionService
from src.domains.users.models import User
from src.domains.workboard.summary_queries import TicketNeed
from src.infrastructure.scheduler.page_reading import PageReading
from src.infrastructure.scheduler.scheduled_action_executor import _condition_gate, _next_trigger

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

_EVALUATORS = "src.infrastructure.scheduler.condition_evaluators"
_FETCHERS = "src.domains.briefing.fetchers"


@dataclass(frozen=True)
class _Trigger:
    """One condition type: its stored config, its fetcher, and two source states."""

    config: ConditionConfig
    fetcher: str
    first: Callable[[], Any]
    """The source holding fact A."""
    second: Callable[[], Any]
    """The source holding fact B (with A, where the source lists several)."""
    old_label: str
    """What the note names for fact A."""
    new_label: str
    """What the note names for fact B."""
    target: str | None = None
    """Where the source is replaced, when it is not in ``briefing.fetchers``."""


#: One instant for the whole module: a fact keyed on its start must see the
#: SAME start at every check, as a provider returns it.
ANCHOR = now_utc().replace(microsecond=0)


def _task(title: str, task_id: str) -> TaskItem:
    return TaskItem(
        title=title, due_date_iso="2026-09-01", days_until_due=-3, overdue=True, id=task_id
    )


def _mail(subject: str, mail_id: str) -> MailItem:
    return MailItem(
        sender_name="Alice", sender_email="alice@example.com", subject=subject,
        received_local="09:12", id=mail_id,
    )  # fmt: skip


def _event(title: str, event_id: str, in_hours: int) -> AgendaEventItem:
    return AgendaEventItem(
        title=title, start_local="14:00", end_local=None, location=None, id=event_id,
        start_at=ANCHOR + timedelta(hours=in_hours),
    )  # fmt: skip


def _page(*lines: str) -> PageReading:
    return PageReading(url="https://shop.example.org/chair", lines=lines, total=len(lines))


def _alert(kind: ForecastAlertKind, in_hours: int) -> ForecastAlert:
    return ForecastAlert(
        kind=kind, time="14:00", starts_at=ANCHOR + timedelta(hours=in_hours),
        precipitation_percent=80,
    )  # fmt: skip


def _articles(*titles: str) -> SimpleNamespace:
    """The News door's page: each article by its place in the feed."""
    return SimpleNamespace(
        items=tuple(
            SimpleNamespace(id=UUID(int=index), title=title, source_label="Le Monde")
            for index, title in enumerate(titles, start=1)
        )
    )


def _received(*senders: str) -> SimpleNamespace:
    """The SMS door's signal: each message by its sender."""
    return SimpleNamespace(
        messages=[
            SimpleNamespace(id=UUID(int=index), display_name=sender, sender=sender)
            for index, sender in enumerate(senders, start=1)
        ]
    )


def _need(index: int, *, waiting: bool = False, late: bool = False) -> TicketNeed:
    return TicketNeed(
        ticket_id=UUID(int=index),
        title=f"Ticket {index}",
        due_at=ANCHOR - timedelta(days=1) if late else None,
        waiting=waiting,
        late=late,
    )


def _birthdays(*people: tuple[str, int]) -> BirthdaysData:
    return BirthdaysData(
        items=[
            BirthdayItem(
                contact_name=name, date_iso="--01-01", days_until=days, contact_id=f"people/{name}"
            )
            for name, days in people
        ]
    )


def _steps(today: float) -> HealthData:
    return HealthData(
        items=[
            HealthSummaryItem(
                kind="steps", value_today=today, value_avg_window=None, unit="steps",
                window_days=14, days_with_data=1,
            )  # fmt: skip
        ]
    )


TRIGGERS: dict[str, _Trigger] = {
    "task_overdue": _Trigger(
        config=ConditionConfig(type="task_overdue"),
        fetcher="fetch_tasks",
        first=lambda: TasksData(items=[_task("Invoice", "t1")], overdue_count=1),
        second=lambda: TasksData(
            items=[_task("Invoice", "t1"), _task("Tax return", "t2")], overdue_count=2
        ),
        old_label="Invoice",
        new_label="Tax return",
    ),
    "mail_match": _Trigger(
        config=ConditionConfig(type="mail_match", query="quote"),
        fetcher="fetch_mails",
        first=lambda: MailsData(items=[_mail("Quote 1", "m1")], total_unread_today=1),
        second=lambda: MailsData(
            items=[_mail("Quote 1", "m1"), _mail("Quote 2", "m2")], total_unread_today=2
        ),
        old_label="Quote 1",
        new_label="Quote 2",
    ),
    "document_added": _Trigger(
        config=ConditionConfig(type="document_added"),
        fetcher="fetch_documents",
        first=lambda: DocumentsData(items=[DocumentItem(name="Plan", modified_local="x", id="d1")]),
        second=lambda: DocumentsData(
            items=[
                DocumentItem(name="Plan", modified_local="y", id="d1"),
                DocumentItem(name="Budget", modified_local="y", id="d2"),
            ]
        ),
        old_label="Plan",
        new_label="Budget",
    ),
    "calendar_event": _Trigger(
        config=ConditionConfig(type="calendar_event", within_hours=4),
        fetcher="fetch_agenda",
        first=lambda: AgendaData(events=[_event("Standup", "e1", 1)]),
        second=lambda: AgendaData(events=[_event("Standup", "e1", 1), _event("Review", "e2", 2)]),
        old_label="Standup",
        new_label="Review (14:00)",
    ),
    "weather_change": _Trigger(
        config=ConditionConfig(type="weather_change"),
        fetcher="fetch_forecast_alert",
        target="src.domains.briefing.weather_fetchers.fetch_forecast_alert",
        first=lambda: _alert(ForecastAlertKind.RAIN, 1),
        second=lambda: _alert(ForecastAlertKind.SNOW, 2),
        old_label="rain expected",
        new_label="snow expected around 14:00",
    ),
    # ADR-387: a public page, read by the system — each line a fact.
    "page_change": _Trigger(
        config=ConditionConfig(type="page_change", url="https://shop.example.org/chair"),
        fetcher="read_page",
        target=f"{_EVALUATORS}.read_page",
        first=lambda: _page("Prix : 349,99 €"),
        second=lambda: _page("Prix : 349,99 €", "Plus que 2 en stock"),
        old_label="Prix : 349,99 €",
        new_label="Plus que 2 en stock",
    ),
    # ADR-322 amendment 2026-12-04: what LIA keeps itself, and the contact book.
    "news_match": _Trigger(
        config=ConditionConfig(type="news_match", query="climat"),
        fetcher="fetch_news_matches",
        target="src.domains.briefing.news_card.fetch_news_matches",
        first=lambda: _articles("Accord sur le climat"),
        second=lambda: _articles("Accord sur le climat", "Climat : la COP s'ouvre"),
        old_label="Accord sur le climat",
        new_label="Climat : la COP s'ouvre",
    ),
    "sms_received": _Trigger(
        config=ConditionConfig(type="sms_received"),
        fetcher="read_sms_signal",
        target="src.domains.sms.summary.read_sms_signal",
        first=lambda: _received("Marie"),
        second=lambda: _received("Marie", "MaBanque"),
        old_label="Marie",
        new_label="MaBanque",
    ),
    "ticket_needs_me": _Trigger(
        config=ConditionConfig(type="ticket_needs_me"),
        fetcher="fetch_board_needs",
        target="src.domains.briefing.workboard_card.fetch_board_needs",
        first=lambda: [_need(1, waiting=True)],
        second=lambda: [_need(1, waiting=True), _need(2, late=True)],
        old_label="Ticket 1",
        new_label="Ticket 2 (late since",
    ),
    "birthday_upcoming": _Trigger(
        config=ConditionConfig(type="birthday_upcoming", within_days=7),
        fetcher="fetch_birthdays",
        first=lambda: _birthdays(("Paul", 2)),
        second=lambda: _birthdays(("Paul", 2), ("Marie", 5)),
        old_label="Paul",
        new_label="Marie (in 5 day(s)",
    ),
}

#: A level reached is ONE fact a day: its second fact is another day, in its own test.
_STEPS_GOAL = _Trigger(
    config=ConditionConfig(type="health_threshold", metric="steps", direction="above", value=10000),
    fetcher="fetch_health",
    first=lambda: _steps(10432),
    second=lambda: _steps(15000),
    old_label="steps is 10432",
    new_label="steps is 15000",
)


async def test_every_condition_type_lives_its_ledger_on_a_real_server() -> None:
    """A type added without its checks here would never meet the table it writes."""
    assert set(TRIGGERS) | {_STEPS_GOAL.config.type} == CONDITION_TYPES


@asynccontextmanager
async def _nothing(*_args: Any, **_kwargs: Any) -> Any:
    yield None


@contextmanager
def _source(trigger: _Trigger, answer: Callable[[], Any] | Exception) -> Iterator[None]:
    """The source answers; the accounting and the register are the unit tests' concern.

    Both write through their OWN sessions on the application's engine, which
    this test's transaction cannot see or roll back.
    """
    fetch = (
        AsyncMock(side_effect=answer)
        if isinstance(answer, Exception)
        else AsyncMock(side_effect=lambda *_args, **_kwargs: answer())
    )
    with (
        patch(trigger.target or f"{_FETCHERS}.{trigger.fetcher}", fetch),
        patch(f"{_EVALUATORS}.out_of_turn_spend", MagicMock(side_effect=_nothing)),
        patch(f"{_EVALUATORS}.record_surface_consultations"),
        # The SMS door is asked only where the deployment keeps SMS at all.
        patch.object(settings, "sms_enabled", True),
    ):
        yield


async def _routine(session: AsyncSession, trigger: _Trigger) -> tuple[UUID, UUID]:
    user = User(
        email=f"ticks_{uuid4().hex}@example.com",
        hashed_password="x",
        is_active=True,
        timezone="Europe/Paris",
        language="fr",
    )
    session.add(user)
    await session.flush()
    action = await ScheduledActionService(session).create(
        UUID(str(user.id)),
        ScheduledActionCreate(
            title="Watch", action_prompt="tell me", trigger_kind="condition",
            condition_config=trigger.config,
        ),
        "Europe/Paris",
    )  # fmt: skip
    await session.commit()
    return UUID(str(user.id)), action.id


async def _check(
    session: AsyncSession, trigger: _Trigger, action_id: UUID, user_id: UUID, answer: Any
) -> Any:
    """One tick's gate, on the row as the table holds it."""
    repo = ScheduledActionRepository(session)
    action = await repo.get_by_id(action_id)
    assert action is not None
    await session.refresh(action)
    with _source(trigger, answer):
        return action, await _condition_gate(
            session, repo, action, user_id, started_at=now_utc(), due_at=action.next_trigger_at
        )


async def _serve(session: AsyncSession, action: Any, gate: Any, *, succeeded: bool) -> None:
    """What the executor writes once the run answered — or failed."""
    repo = ScheduledActionRepository(session)
    due_at = action.next_trigger_at
    if succeeded:
        await repo.mark_execution_success(
            action, _next_trigger(action, due_at), condition_state=gate.served_state
        )
    else:
        await repo.mark_execution_failure(
            action, "boom", _next_trigger(action, due_at), max_consecutive_failures=99,
            condition_state=gate.unserved_state,
        )  # fmt: skip
    await record_run(
        session, action, due_at=due_at, started_at=now_utc(),
        outcome=ScheduledRunOutcome.SUCCESS if succeeded else ScheduledRunOutcome.FAILURE,
        attempts=1, error=None if succeeded else "boom",
    )  # fmt: skip
    await session.commit()


async def _ledger(session: AsyncSession, action_id: UUID) -> dict[str, Any]:
    """The ledger as PostgreSQL stores it — no identity map in between."""
    row = (
        await session.execute(
            text("SELECT condition_state FROM scheduled_actions WHERE id = :id"), {"id": action_id}
        )
    ).one()
    return dict(row.condition_state or {})


async def _runs(session: AsyncSession, action_id: UUID) -> int:
    return int(
        (
            await session.execute(
                select(func.count())
                .select_from(ScheduledActionRun)
                .where(ScheduledActionRun.scheduled_action_id == action_id)
            )
        ).scalar_one()
    )


@pytest.mark.parametrize("condition_type", sorted(TRIGGERS))
async def test_a_trigger_fires_once_per_fact_across_checks(
    async_session: AsyncSession, condition_type: str
) -> None:
    trigger = TRIGGERS[condition_type]
    user_id, action_id = await _routine(async_session, trigger)

    # 1. The first fact fires, and a run that answered serves it.
    action, gate = await _check(async_session, trigger, action_id, user_id, trigger.first)
    assert gate is not None
    await _serve(async_session, action, gate, succeeded=True)
    first = await _ledger(async_session, action_id)
    assert len(first["seen"]) == 1
    assert first["last_fired_at"] is not None
    assert await _runs(async_session, action_id) == 1

    # 2. Seen again: nothing fires, the routine is re-armed, no run row.
    action, gate = await _check(async_session, trigger, action_id, user_id, trigger.first)
    assert gate is None
    again = await _ledger(async_session, action_id)
    assert again["seen"] == first["seen"]
    assert again["last_fired_at"] == first["last_fired_at"]
    assert action.next_trigger_at is not None and action.next_trigger_at > now_utc()
    assert await _runs(async_session, action_id) == 1

    # 3. A second fact fires on itself alone — and the run fails.
    action, gate = await _check(async_session, trigger, action_id, user_id, trigger.second)
    assert gate is not None
    assert gate.note is not None
    assert trigger.new_label in gate.note
    assert trigger.old_label not in gate.note
    await _serve(async_session, action, gate, succeeded=False)
    assert (await _ledger(async_session, action_id))["seen"] == first["seen"]

    # 4. Unserved, it is still new at the next check.
    action, gate = await _check(async_session, trigger, action_id, user_id, trigger.second)
    assert gate is not None
    assert gate.note is not None
    assert trigger.new_label in gate.note
    await _serve(async_session, action, gate, succeeded=True)
    served = await _ledger(async_session, action_id)
    assert len(served["seen"]) == 2
    assert await _runs(async_session, action_id) == 3

    # 5. An unreadable source is said on the ledger and forgets nothing.
    down = ConnectorAccessError("source", "network", "down")
    action, gate = await _check(async_session, trigger, action_id, user_id, down)
    assert gate is None
    broken = await _ledger(async_session, action_id)
    assert broken["last_check_error"] == "unavailable"
    assert broken["seen"] == served["seen"]


async def test_a_network_failure_of_the_forecast_reads_as_unavailable(
    async_session: AsyncSession,
) -> None:
    # Not an exception the fetcher already classified: the raw transport error.
    trigger = TRIGGERS["weather_change"]
    user_id, action_id = await _routine(async_session, trigger)

    _action, gate = await _check(
        async_session, trigger, action_id, user_id, httpx.ConnectError("down")
    )

    assert gate is None
    assert (await _ledger(async_session, action_id))["last_check_error"] == "unavailable"


#: How a page note says nothing from the page was ever told (``page_watch_lines``).
_FIRST_REPORT = "nothing from it was reported before"


async def test_a_watched_page_tells_a_line_that_comes_back(async_session: AsyncSession) -> None:
    """ADR-387: the ledger of a page is a snapshot — « back in stock » is news again."""
    trigger = TRIGGERS["page_change"]
    user_id, action_id = await _routine(async_session, trigger)

    def shown() -> PageReading:
        return _page("Chaise Oslo", "En stock")

    def sold_out() -> PageReading:
        return _page("Chaise Oslo")

    # The first reading is told as such, every line in it.
    action, gate = await _check(async_session, trigger, action_id, user_id, shown)
    assert gate is not None and gate.note is not None
    assert _FIRST_REPORT in gate.note
    assert "Chaise Oslo" in gate.note and "En stock" in gate.note
    await _serve(async_session, action, gate, succeeded=True)
    first = await _ledger(async_session, action_id)
    assert first["last_fired_at"] is not None

    # The stock line leaves: nothing new, nothing runs — and the line is forgotten.
    action, gate = await _check(async_session, trigger, action_id, user_id, sold_out)
    assert gate is None
    assert len((await _ledger(async_session, action_id))["seen"]) == 1

    # It comes back: news again, on itself alone, and no longer a first reading.
    action, gate = await _check(async_session, trigger, action_id, user_id, shown)
    assert gate is not None and gate.note is not None
    assert "the 1 line(s) that follow appeared on it since it was last reported" in gate.note
    assert "En stock" in gate.note and "Chaise Oslo" not in gate.note


async def test_a_first_report_whose_run_failed_is_retried_as_a_first_report(
    async_session: AsyncSession,
) -> None:
    """ADR-387: nothing was told, so the next run is told nothing was told — never « news »."""
    trigger = TRIGGERS["page_change"]
    user_id, action_id = await _routine(async_session, trigger)

    action, gate = await _check(async_session, trigger, action_id, user_id, trigger.first)
    assert gate is not None and gate.note is not None
    assert _FIRST_REPORT in gate.note
    await _serve(async_session, action, gate, succeeded=False)

    action, gate = await _check(async_session, trigger, action_id, user_id, trigger.first)
    assert gate is not None and gate.note is not None
    assert _FIRST_REPORT in gate.note
    assert "appeared" not in gate.note


async def test_a_line_matching_a_filter_at_last_is_a_first_report(
    async_session: AsyncSession,
) -> None:
    """Read, filtered to nothing, then a matching line: still nothing was ever told."""
    trigger = TRIGGERS["page_change"]
    user_id, action_id = await _routine(async_session, trigger)

    def nothing() -> PageReading:
        return _page()

    _action, gate = await _check(async_session, trigger, action_id, user_id, nothing)
    assert gate is None

    _action, gate = await _check(async_session, trigger, action_id, user_id, trigger.first)
    assert gate is not None and gate.note is not None
    assert _FIRST_REPORT in gate.note


async def test_a_health_level_is_told_once_a_day(async_session: AsyncSession) -> None:
    """ADR-322 amendment 2026-12-04: reached today, told once; reached tomorrow, told again."""
    user_id, action_id = await _routine(async_session, _STEPS_GOAL)

    action, gate = await _check(async_session, _STEPS_GOAL, action_id, user_id, _STEPS_GOAL.first)
    assert gate is not None and gate.note is not None
    assert _STEPS_GOAL.old_label in gate.note
    await _serve(async_session, action, gate, succeeded=True)

    # More steps the same day: the same goal, already told.
    _action, gate = await _check(async_session, _STEPS_GOAL, action_id, user_id, _STEPS_GOAL.second)
    assert gate is None
    assert len((await _ledger(async_session, action_id))["seen"]) == 1

    # The next day reaches it too: a new fact, filed under the person's own day.
    tomorrow = now_utc() + timedelta(days=1)
    with patch(f"{_EVALUATORS}.now_utc", return_value=tomorrow):
        _action, gate = await _check(
            async_session, _STEPS_GOAL, action_id, user_id, _STEPS_GOAL.second
        )
    assert gate is not None and gate.note is not None
    assert _STEPS_GOAL.new_label in gate.note
    assert local_today(tomorrow, ZoneInfo("Europe/Paris")).isoformat() in gate.note


async def test_a_ticket_that_needs_the_person_again_is_told_again(
    async_session: AsyncSession,
) -> None:
    """A board is read as it stands: a question answered, then asked again, is news again."""
    trigger = TRIGGERS["ticket_needs_me"]
    user_id, action_id = await _routine(async_session, trigger)

    action, gate = await _check(async_session, trigger, action_id, user_id, trigger.first)
    assert gate is not None and gate.note is not None
    assert "Ticket 1 (waiting on you)" in gate.note
    await _serve(async_session, action, gate, succeeded=True)

    # Answered: the ticket leaves the set, nothing runs — and its need is forgotten.
    _action, gate = await _check(async_session, trigger, action_id, user_id, lambda: [])
    assert gate is None
    assert (await _ledger(async_session, action_id))["seen"] == []

    # LIA asks again: a need the person was never told of.
    _action, gate = await _check(async_session, trigger, action_id, user_id, trigger.first)
    assert gate is not None and gate.note is not None
    assert "Ticket 1 (waiting on you)" in gate.note
