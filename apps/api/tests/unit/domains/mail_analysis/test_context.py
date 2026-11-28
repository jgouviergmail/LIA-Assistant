"""What a brief reads around a mail (``mail_analysis.context``).

What must hold: what every mail of a run shares — the address book, the tasks due and the
reminders of the window — is read ONCE per run, and a day of the calendar once; every source
says what it gave (``used``, ``empty``, ``disabled`` with no connector, ``unavailable`` when a
read failed), never « none » for a source nobody could read; what is cut is said; the window is
the days a model is told of; and the run knows what it opened and what failed, for the register.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from src.core.constants import MAIL_ANALYSIS_RECORDS_PER_KIND_MAX
from src.domains.connectors.active_client import ActiveClient, ClientUnavailable
from src.domains.connectors.calendar_access import CalendarAccess
from src.domains.connectors.clients.contact_directory import ContactDirectory
from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis import context as context_module
from src.domains.mail_analysis.context import (
    ADDRESS_BOOK,
    CALENDAR,
    MAIL,
    REMINDERS,
    TASKS,
    ContextReader,
    read_context,
    read_conversation,
    records_window,
)
from src.domains.mail_analysis.sender import SENDER_SCOPE, MailSender, SenderContext
from src.domains.mail_analysis.sort import SortedMail
from src.domains.mail_analysis.sources import Section, SourceStatus
from src.domains.mail_analysis.vocabulary import MailNature, MailPriority

pytestmark = pytest.mark.unit

TOKYO = ZoneInfo("Asia/Tokyo")
MONDAY = date(2026, 11, 23)


@dataclass
class _Contacts:
    persons: list[dict[str, Any]] = field(default_factory=list)
    calls: int = 0
    cached: bool = False

    async def list_email_directory(self, max_contacts: int, **_: Any) -> ContactDirectory:
        self.calls += 1
        return ContactDirectory(persons=self.persons, truncated=False, from_cache=self.cached)


@dataclass
class _Tasks:
    items: list[dict[str, Any]] = field(default_factory=list)
    failure: Exception | None = None
    asked: list[dict[str, Any]] = field(default_factory=list)

    async def list_task_lists(self, max_results: int = 20, **_: Any) -> dict[str, Any]:
        return {"items": [{"id": "list-1", "title": "Mes tâches"}]}

    async def list_tasks(self, task_list_id: str = "@default", **kwargs: Any) -> dict[str, Any]:
        self.asked.append(kwargs)
        if self.failure is not None:
            raise self.failure
        return {"items": self.items}


@dataclass
class _Calendar:
    events: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    windows: list[tuple[str, str]] = field(default_factory=list)

    async def list_calendars(self, max_results: int = 0) -> dict[str, Any]:
        return {"items": [{"id": "main", "primary": True, "accessRole": "owner"}]}

    async def list_events_window(
        self, calendar_id: str, time_min: str, time_max: str, **_: Any
    ) -> dict[str, Any]:
        self.windows.append((time_min, time_max))
        day = datetime.fromisoformat(time_min.replace("Z", "+00:00")).astimezone(TOKYO).date()
        return {"events": self.events.get(day.isoformat(), []), "truncated": False}


def _opening(answers: dict[str, Any]) -> Any:
    @asynccontextmanager
    async def opening(category: str, user_id: Any, **_: Any) -> AsyncIterator[Any]:
        answer = answers[category]
        if isinstance(answer, Exception):
            raise answer
        yield (
            answer
            if isinstance(answer, ClientUnavailable)
            else ActiveClient(answer, ConnectorType.GOOGLE_CONTACTS, None)
        )

    return opening


def _calendar_opening(answer: Any) -> Any:
    @asynccontextmanager
    async def opening(user_id: Any, **_: Any) -> AsyncIterator[Any]:
        yield (
            answer
            if isinstance(answer, ClientUnavailable)
            else CalendarAccess(answer, "primary", ConnectorType.GOOGLE_CALENDAR)
        )

    return opening


@dataclass(frozen=True)
class _Reminder:
    id: UUID
    content: str
    trigger_at: datetime


def _reader() -> ContextReader:
    return ContextReader(uuid4(), zone=TOKYO, today=MONDAY)


def test_the_window_is_the_days_a_model_is_told_of() -> None:
    # This week, next week and the week after: the days the prompts list (``mail_block.clock``).
    assert records_window(MONDAY) == (MONDAY, date(2026, 12, 13))
    assert records_window(date(2026, 11, 26)) == (date(2026, 11, 26), date(2026, 12, 13))


class TestTheAddressBook:
    async def test_read_once_for_the_whole_run(self, monkeypatch: pytest.MonkeyPatch) -> None:
        contacts = _Contacts(
            [
                {
                    "names": [{"displayName": "Claire"}],
                    "emailAddresses": [{"value": "claire@x.example"}],
                }
            ]
        )
        monkeypatch.setattr(context_module, "open_active_client", _opening({"contacts": contacts}))
        reader = _reader()

        first, second = await reader.book(), await reader.book()

        assert contacts.calls == 1 and first is second
        assert first[0] == "used" and first[1].by_address == {"claire@x.example": "Claire"}
        assert reader.opened == {ADDRESS_BOOK} and reader.failed == set()

    async def test_a_book_its_cache_served_is_used_and_files_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # No provider was opened: a cache hit is not a consultation (ADR-263), the rule the
        # e-mail recipients' suggestions already hold this same book to.
        contacts = _Contacts(
            [
                {
                    "names": [{"displayName": "Claire"}],
                    "emailAddresses": [{"value": "claire@x.example"}],
                }
            ],
            cached=True,
        )
        monkeypatch.setattr(context_module, "open_active_client", _opening({"contacts": contacts}))
        reader = _reader()

        status, book = await reader.book()

        assert status == "used" and book.by_address == {"claire@x.example": "Claire"}
        assert reader.opened == set() and reader.failed == set()

    @pytest.mark.parametrize(
        ("answer", "status", "filed"),
        [
            # Nothing connected: nothing was opened, nothing is filed.
            (ClientUnavailable.NO_CONNECTOR, "disabled", (set(), set())),
            # A connector whose credentials are gone: asked, never answered.
            (ClientUnavailable.NO_CREDENTIALS, "unavailable", ({ADDRESS_BOOK}, {ADDRESS_BOOK})),
            (ConnectionError("down"), "unavailable", ({ADDRESS_BOOK}, {ADDRESS_BOOK})),
            (_Contacts(), "empty", ({ADDRESS_BOOK}, set())),
        ],
        ids=["no connector", "no credentials", "provider failed", "no contact"],
    )
    async def test_each_outcome_is_said_and_filed(
        self,
        monkeypatch: pytest.MonkeyPatch,
        answer: Any,
        status: str,
        filed: tuple[set[str], set[str]],
    ) -> None:
        monkeypatch.setattr(context_module, "open_active_client", _opening({"contacts": answer}))
        reader = _reader()
        assert (await reader.book())[0] == status
        assert (reader.opened, reader.failed) == filed


class TestTheTasks:
    async def test_due_in_the_window_soonest_first_the_cut_said(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        tasks = _Tasks(
            [
                {
                    "id": f"t{day}",
                    "title": f"Tâche {day}",
                    "due": f"2026-12-{day:02d}T00:00:00.000Z",
                }
                for day in range(MAIL_ANALYSIS_RECORDS_PER_KIND_MAX + 2, 0, -1)
            ]
        )
        monkeypatch.setattr(context_module, "open_active_client", _opening({"tasks": tasks}))
        reader = _reader()

        read = await reader.tasks()
        again = await reader.tasks()

        assert read is again and len(tasks.asked) == 1, "read once for the run"
        assert read.status == "used" and read.cut is True
        assert len(read.items) == MAIL_ANALYSIS_RECORDS_PER_KIND_MAX
        assert [record.when for record in read.items[:2]] == ["due 2026-12-01", "due 2026-12-02"]
        assert read.items[0].container == "list-1"
        # The tasks due up to the window's last day, the overdue included, nothing done.
        asked = tasks.asked[0]
        assert asked["due_max"].startswith("2026-12-13") and asked.get("due_min") is None
        assert asked["show_completed"] is False

    async def test_a_list_nobody_could_read_is_unavailable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        failing = _Tasks(failure=TimeoutError())
        monkeypatch.setattr(context_module, "open_active_client", _opening({"tasks": failing}))
        reader = _reader()
        assert (await reader.tasks()).status == "unavailable"
        assert TASKS in reader.failed

    async def test_no_connector_and_no_task(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            context_module,
            "open_active_client",
            _opening({"tasks": ClientUnavailable.NO_CONNECTOR}),
        )
        assert (await _reader().tasks()).status == "disabled"
        monkeypatch.setattr(context_module, "open_active_client", _opening({"tasks": _Tasks()}))
        assert (await _reader().tasks()).status == "empty"


class TestTheReminders:
    async def test_pending_in_the_window_the_cut_said(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[dict[str, Any]] = []
        rows = [
            _Reminder(uuid4(), f"Rappel {n}", datetime(2026, 11, 24, n, 0, tzinfo=UTC))
            for n in range(MAIL_ANALYSIS_RECORDS_PER_KIND_MAX + 1)
        ]

        async def pending(user_id: Any, *, before: datetime, limit: int) -> list[Any]:
            asked.append({"before": before, "limit": limit})
            return rows[:limit]

        monkeypatch.setattr(context_module, "_pending_reminders", pending)
        reader = _reader()

        read = await reader.reminders()
        await reader.reminders()

        assert len(asked) == 1 and asked[0]["limit"] == MAIL_ANALYSIS_RECORDS_PER_KIND_MAX + 1
        # The end of the window's last day, on the reader's wall.
        assert asked[0]["before"] == datetime(2026, 12, 14, tzinfo=TOKYO)
        assert read.status == "used" and read.cut is True
        assert read.items[0].when == "2026-11-24 09:00"

    async def test_a_failed_read_is_unavailable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def broken(user_id: Any, *, before: datetime, limit: int) -> list[Any]:
            raise RuntimeError("database")

        monkeypatch.setattr(context_module, "_pending_reminders", broken)
        assert (await _reader().reminders()).status == "unavailable"


class TestTheCalendar:
    async def test_a_day_is_read_once_and_its_events_carry_their_calendar(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calendar = _Calendar(
            {
                "2026-11-26": [
                    {
                        "id": "e1",
                        "summary": "Réunion budget",
                        "start": {"dateTime": "2026-11-26T05:00:00Z"},
                        "end": {"dateTime": "2026-11-26T06:00:00Z"},
                    }
                ]
            }
        )
        monkeypatch.setattr(context_module, "open_active_calendar", _calendar_opening(calendar))
        reader = _reader()

        first = await reader.events((date(2026, 11, 26),))
        both = await reader.events((date(2026, 11, 26), date(2026, 11, 27)))

        assert len(calendar.windows) == 2, "each day read once"
        assert first.status == "used" and first.items[0].when == "2026-11-26 14:00–15:00"
        assert first.items[0].container == "main"
        assert both.status == "used" and len(both.items) == 1

    async def test_no_day_reads_nothing_and_no_calendar_is_disabled(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            context_module,
            "open_active_calendar",
            _calendar_opening(ClientUnavailable.NO_CONNECTOR),
        )
        reader = _reader()
        assert (await reader.events(())).status == "empty"
        assert reader.opened == set()
        assert (await reader.events((date(2026, 11, 26),))).status == "disabled"


def _sorted(start: datetime | None) -> SortedMail:
    return SortedMail(
        nature=MailNature.ACTION,
        priority=MailPriority.NORMAL,
        summary="",
        deadline=None,
        needs=(),
        items=(),
        event_start=start,
        event_on=start.date() if start is not None else None,
        event_was=None,
        bill=None,
        amount_refused=False,
        copy_settled=False,
        pay_settled=False,
        start_refused=False,
    )


class TestTheConversation:
    @pytest.mark.parametrize(
        ("status", "failed"), [("used", False), ("empty", False), ("unavailable", True)]
    )
    async def test_read_once_and_filed_as_a_read_of_the_mailbox(
        self, monkeypatch: pytest.MonkeyPatch, status: SourceStatus, failed: bool
    ) -> None:
        asked: list[str] = []

        async def thread(mailbox: Any, mail: Any, zone: Any) -> Section[str]:
            asked.append(str(mail["id"]))
            return Section(status)

        monkeypatch.setattr(context_module, "read_thread", thread)
        reader = _reader()

        read = await read_conversation(reader, object(), {"id": "m-1", "threadId": "th-1"})

        assert read.status == status and asked == ["m-1"]
        # A conversation the mailbox could not give is the mailbox's failure, said as such.
        assert MAIL in reader.opened and (MAIL in reader.failed) is failed


class TestOneMailsContext:
    async def test_its_sender_its_conversation_and_its_day_are_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        contacts = _Contacts(
            [{"names": [{"displayName": "Claire"}], "emailAddresses": [{"value": "c@x.example"}]}]
        )
        tasks = _Tasks([{"id": "t1", "title": "Envoyer", "due": "2026-11-25T00:00:00.000Z"}])
        calendar = _Calendar({"2026-11-26": []})
        monkeypatch.setattr(
            context_module, "open_active_client", _opening({"contacts": contacts, "tasks": tasks})
        )
        monkeypatch.setattr(context_module, "open_active_calendar", _calendar_opening(calendar))

        async def no_reminder(user_id: Any, *, before: datetime, limit: int) -> list[Any]:
            return []

        asked: list[tuple[MailSender, str]] = []

        async def sender(user_id: Any, who: MailSender, book_status: str) -> SenderContext:
            asked.append((who, book_status))
            return SenderContext("used", who, {"person": "Claire"}, unavailable=("memories",))

        monkeypatch.setattr(context_module, "_pending_reminders", no_reminder)
        monkeypatch.setattr(context_module, "read_sender", sender)
        reader = _reader()
        mail = {"from": "Claire <C@x.example>", "threadId": "th-1"}
        said = Section("used", ("2026-11-20 18:05 Claire: Jeudi 14 h ?",))

        known = await read_context(
            reader,
            mail,
            _sorted(datetime(2026, 11, 26, 14)),
            thread=said,
            own_address="me@x.example",
        )

        assert asked == [(MailSender("contact", "Claire"), "used")]
        assert len(calendar.windows) == 1, "the appointment's day alone"
        assert (known.events.status, known.tasks.status, known.reminders.status) == (
            "empty",
            "used",
            "empty",
        )
        assert known.briefable
        # The conversation read before the sort is the brief's: handed over, never read again.
        assert known.thread is said
        overview = {section.value for section in SENDER_SCOPE.sections}
        assert reader.opened == {ADDRESS_BOOK, CALENDAR, TASKS, REMINDERS} | overview
        assert reader.failed == {"memories"}

    async def test_tasks_and_reminders_alone_never_call_for_a_brief(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        tasks = _Tasks([{"id": "t1", "title": "Envoyer", "due": "2026-11-25T00:00:00.000Z"}])
        monkeypatch.setattr(
            context_module,
            "open_active_client",
            _opening({"contacts": _Contacts(), "tasks": tasks}),
        )

        async def one_reminder(user_id: Any, *, before: datetime, limit: int) -> list[Any]:
            return [_Reminder(uuid4(), "Appeler", datetime(2026, 11, 24, tzinfo=UTC))]

        monkeypatch.setattr(context_module, "_pending_reminders", one_reminder)

        known = await read_context(
            _reader(),
            {"from": "x@y.example"},
            _sorted(None),
            thread=Section("empty"),
            own_address="me@x.example",
        )

        assert (known.tasks.status, known.reminders.status) == ("used", "used")
        assert (known.sender.status, known.events.status) == ("empty", "empty")
        assert not known.briefable


def test_every_section_a_run_files_is_declared_by_its_surface() -> None:
    """The register keeps only what the surface declares: a name it does not know is lost."""
    from src.domains.shared.consultation_surfaces import CONSULTATION_SURFACES

    declared = set(CONSULTATION_SURFACES["mail_analysis"].domains)
    filed = {ADDRESS_BOOK, CALENDAR, TASKS, REMINDERS, MAIL}
    filed |= {section.value for section in SENDER_SCOPE.sections}
    assert filed == declared


async def test_a_contact_writing_twice_in_a_run_is_read_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reads: list[str] = []

    async def sender(user_id: Any, who: MailSender, book_status: str) -> SenderContext:
        reads.append(who.name)
        return SenderContext("used", who, {"person": who.name})

    monkeypatch.setattr(context_module, "read_sender", sender)
    reader = _reader()

    first = await reader.sender(MailSender("contact", "Claire"), "used")
    again = await reader.sender(MailSender("contact", "Claire"), "used")
    other = await reader.sender(MailSender("contact", "Paul"), "used")
    await reader.sender(MailSender("unknown"), "used")

    assert reads == ["Claire", "Paul", ""] and first is again and other is not first
