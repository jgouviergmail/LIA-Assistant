"""The inbox analysis' runs and sweep, their boundaries replaced (the read, the analysis, registers).

What is proven: a run that opened something records it in the consultation register and files
ONE act — answered, interrupted or failed as it went —; a run that opened nothing records and
files nothing; the person's open panel is told when what it shows changed, and only then; the analysis is handed the run's own accounting; the sweep serves every person
once per pass and again only those with more to do, within its share of the interval; a
switched-off capability serves no one; one person's failure never stops the others.
"""

from __future__ import annotations

import itertools
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from src.domains.agents.effects import decision_recorder
from src.domains.agents.effects.models import DecisionOutcome
from src.domains.mail_analysis.executor import Analysed
from src.domains.mail_analysis.preferences_repository import DuePerson
from src.domains.mail_analysis.sync import SyncOutcome, SyncRefused
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from src.infrastructure.scheduler import mail_analysis_runs as runs

pytestmark = pytest.mark.unit


def _read(new: int = 0, *, more: bool = False) -> SyncOutcome:
    return SyncOutcome(
        read=new,
        added=new,
        answered=0,
        left=0,
        returned=0,
        other_mailboxes=0,
        unreadable=0,
        complete=True,
        more_to_read=more,
    )


class _Tracker:
    """The run's accounting: what the analysis commits through."""

    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


class _Run:
    """One run's boundaries: what it read, what it analysed, what it told the registers."""

    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *,
        synced: SyncOutcome | SyncRefused | None,
        analysed: Analysed,
    ) -> None:
        self.tracker = _Tracker()
        self.sync = AsyncMock(return_value=synced)
        self.analyse = AsyncMock(return_value=analysed)
        self.recorded = MagicMock()
        self.filed = AsyncMock()
        self.published = AsyncMock(return_value=True)

        @asynccontextmanager
        async def collector(_run_id: str) -> AsyncIterator[None]:
            yield

        @asynccontextmanager
        async def spend(_run_id: str, _user_id: UUID, _route: str) -> AsyncIterator[_Tracker]:
            yield self.tracker

        monkeypatch.setattr(runs, "sync_inbox", self.sync)
        monkeypatch.setattr(runs, "analyse_due", self.analyse)
        monkeypatch.setattr(runs, "consultation_collector", collector)
        monkeypatch.setattr(runs, "out_of_turn_spend", spend)
        monkeypatch.setattr(runs, "record_surface_consultations", self.recorded)
        monkeypatch.setattr(runs, "publish_to_user", self.published)
        monkeypatch.setattr(decision_recorder, "record_decision_once", self.filed)

    @property
    def outcome(self) -> DecisionOutcome:
        (decision,), _kwargs = self.filed.await_args
        return decision.outcome  # type: ignore[no-any-return]


@pytest.mark.asyncio
async def test_a_run_that_read_and_analysed_records_its_reads_and_files_one_act(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    analysed = Analysed(
        claimed=2,
        sorted=2,
        briefed=1,
        opened=frozenset({"mail", "calendar"}),
        unread=frozenset({"calendar"}),
    )
    run = _Run(monkeypatch, synced=_read(3), analysed=analysed)
    person = uuid4()

    outcome = await runs.run_mail_analysis(person)

    assert outcome.label == "analysed" and outcome.done_something
    (kwargs,) = [call.kwargs for call in run.recorded.call_args_list]
    assert (kwargs["surface"], kwargs["user_id"], kwargs["opened"], kwargs["failed"]) == (
        runs.RUN_SURFACE,
        person,
        ["calendar", "mail"],
        ["calendar"],
    )
    assert kwargs["run_id"].startswith(f"{runs.RUN_ROUTE}_")
    # ONE act, under the very run the consultations were filed under.
    assert run.filed.await_count == 1 and run.outcome is DecisionOutcome.ANSWERED
    (decision,), _ = run.filed.await_args
    assert (decision.run_id, decision.user_id, decision.route) == (
        kwargs["run_id"],
        person,
        runs.RUN_ROUTE,
    )
    # The analysis is handed THIS run's accounting: its handler and its commit.
    handed = run.analyse.await_args.kwargs
    assert isinstance(handed["tokens"], TokenTrackingCallback)
    assert handed["tokens"].tracker is run.tracker
    await handed["spent"]()
    assert run.tracker.commits == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "synced",
    [_read(0), SyncRefused(code="provider_unavailable"), None],
    ids=["nothing new", "refused", "not read"],
)
async def test_a_run_that_opened_nothing_records_and_files_nothing(
    monkeypatch: pytest.MonkeyPatch, synced: SyncOutcome | SyncRefused | None
) -> None:
    run = _Run(monkeypatch, synced=synced, analysed=Analysed())

    outcome = await runs.run_mail_analysis(uuid4())

    assert outcome.synced == synced and not outcome.done_something
    assert run.recorded.call_count == 0 and run.filed.await_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("analysed", "filed"),
    [
        (
            Analysed(claimed=1, stopped="ceiling", opened=frozenset({"mail"})),
            DecisionOutcome.INTERRUPTED,
        ),
        (
            Analysed(
                claimed=1,
                sort_failed=1,
                opened=frozenset({"mail"}),
            ),
            DecisionOutcome.FAILED,
        ),
    ],
    ids=["stopped by a ceiling", "nothing came of it"],
)
async def test_a_run_that_opened_mail_and_analysed_none_says_why(
    monkeypatch: pytest.MonkeyPatch, analysed: Analysed, filed: DecisionOutcome
) -> None:
    run = _Run(monkeypatch, synced=None, analysed=analysed)

    await runs.run_mail_analysis(uuid4(), read_due=False)

    assert run.sync.await_count == 0, "a read not due is not made"
    assert run.outcome is filed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("synced", "analysed", "said"),
    [
        (_read(2), Analysed(), True),
        (replace(_read(0), left=1), Analysed(), True),
        (None, Analysed(claimed=1, sorted=1, opened=frozenset({"mail"})), True),
        (None, Analysed(claimed=1, gone=1), True),
        (None, Analysed(claimed=1, sort_failed=1, opened=frozenset({"mail"})), True),
        # The panel shows its read — when it was made, or why it was not: a read asked by the
        # person's « Refresh » that finds nothing new still ends the « reading » the panel
        # shows (measured 2026-11-24: it stayed until the page was reloaded).
        (_read(0), Analysed(), True),
        (SyncRefused(code="reconnect_required"), Analysed(), True),
        (None, Analysed(claimed=1, stopped="ceiling"), False),
        (None, Analysed(), False),
    ],
    ids=[
        "rows added",
        "a mail gone",
        "a mail analysed",
        "a mail gone at its analysis",
        "an analysis failed",
        "a read with nothing new",
        "a refused read",
        "stopped before anything",
        "nothing read, nothing analysed",
    ],
)
async def test_the_open_panel_is_told_when_what_it_shows_changed(
    monkeypatch: pytest.MonkeyPatch,
    synced: SyncOutcome | SyncRefused | None,
    analysed: Analysed,
    said: bool,
) -> None:
    run = _Run(monkeypatch, synced=synced, analysed=analysed)
    person = uuid4()

    await runs.run_mail_analysis(person)

    assert [call.args for call in run.published.await_args_list] == (
        [(person, {"type": runs.MAIL_ANALYSIS_SIGNAL})] if said else []
    )


@pytest.mark.asyncio
async def test_a_signal_that_cannot_leave_never_breaks_the_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = _Run(monkeypatch, synced=_read(1), analysed=Analysed())
    run.published.side_effect = ConnectionError

    outcome = await runs.run_mail_analysis(uuid4())

    assert outcome.read_mail


@pytest.mark.asyncio
async def test_a_refused_read_is_counted_by_its_code(monkeypatch: pytest.MonkeyPatch) -> None:
    _Run(monkeypatch, synced=SyncRefused(code="reconnect_required"), analysed=Analysed())
    counted = MagicMock()
    monkeypatch.setattr(runs, "mail_analysis_reads_total", counted)

    outcome = await runs.run_mail_analysis(uuid4())

    assert outcome.label == "mailbox"
    counted.labels.assert_called_once_with(outcome="reconnect_required")


class _Sweep:
    """The sweep's boundaries: the pages of people due, and each person's run."""

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, pages: list[list[DuePerson]], more: dict[UUID, int]
    ) -> None:
        self.pages = pages
        self.more = more
        self.served: list[tuple[UUID, bool]] = []
        sweep = self

        class Preferences:
            def __init__(self, _db: object) -> None:
                pass

            async def due_people(self, *, after: UUID | None, **_kwargs: Any) -> list[DuePerson]:
                return sweep.pages.pop(0) if sweep.pages else []

        @asynccontextmanager
        async def session() -> AsyncIterator[object]:
            yield object()

        async def run(user_id: UUID, *, read_due: bool = True) -> runs.RunOutcome:
            sweep.served.append((user_id, read_due))
            if user_id in failing:
                raise RuntimeError("a defect")
            left = sweep.more.get(user_id, 0)
            sweep.more[user_id] = max(left - 1, 0)
            synced = _read(1, more=left > 0)
            return runs.RunOutcome(synced, Analysed())

        failing: set[UUID] = set()
        self.failing = failing
        monkeypatch.setattr(runs, "MailAnalysisPreferencesRepository", Preferences)
        monkeypatch.setattr(runs, "get_db_context", session)
        monkeypatch.setattr(runs, "run_mail_analysis", run)
        monkeypatch.setattr(runs, "_available", AsyncMock(return_value=True))


@pytest.mark.asyncio
async def test_the_sweep_serves_everyone_once_then_again_those_with_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    whole, quick, broken = uuid4(), uuid4(), uuid4()
    sweep = _Sweep(
        monkeypatch,
        pages=[[DuePerson(whole, True), DuePerson(broken, False)], [DuePerson(quick, True)]],
        more={whole: 2},
    )
    sweep.failing.add(broken)

    await runs.run_mail_analysis_sweep()

    # Every person once in the first pass (a failure stops nobody else), then the one whose
    # read left mails — read again, until it has none.
    assert sweep.served == [
        (whole, True),
        (broken, False),
        (quick, True),
        (whole, True),
        (whole, True),
    ]


@pytest.mark.asyncio
async def test_the_sweep_stops_serving_again_when_its_share_of_the_interval_is_spent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, second = uuid4(), uuid4()
    sweep = _Sweep(
        monkeypatch,
        pages=[[DuePerson(first, True), DuePerson(second, True)]],
        more={first: 10_000, second: 10_000},
    )
    # The deadline is read, the first pass serves everyone, the second pass starts within
    # the share, serves one person, and finds the share spent before the next.
    readings = itertools.chain([0.0, 1.0, 2.0], itertools.repeat(10_000.0))
    monkeypatch.setattr(runs, "_monotonic", lambda: next(readings))

    await runs.run_mail_analysis_sweep()

    assert [user_id for user_id, _ in sweep.served] == [first, second, first]


@pytest.mark.asyncio
async def test_a_switched_off_capability_serves_no_one(monkeypatch: pytest.MonkeyPatch) -> None:
    sweep = _Sweep(monkeypatch, pages=[[DuePerson(uuid4(), True)]], more={})
    monkeypatch.setattr(runs, "_available", AsyncMock(return_value=False))

    await runs.run_mail_analysis_sweep()

    assert sweep.served == []
