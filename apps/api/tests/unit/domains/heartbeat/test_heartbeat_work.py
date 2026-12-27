"""The heartbeat's work: what the decision retained is worked before it is told (2026-12-26).

Off, nothing changes by a word. On, the decision knows a work follows and what was already
looked into; the subject goes to the loop (``shared/proactive_work``), and its end decides:
a message is sent, nothing is a silence remembered for a few hours, a failure tells the
fact as it stands — and in every case what was spent is billed once.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.i18n import get_language_name
from src.core.prompt_store import read_prompt_file
from src.domains.heartbeat import proactive_task as module
from src.domains.heartbeat import work as heartbeat_work
from src.domains.heartbeat.proactive_task import HeartbeatProactiveTask
from src.domains.heartbeat.prompt_lines import heartbeat_lines
from src.domains.heartbeat.prompts import build_decision_user_prompt, decision_messages
from src.domains.heartbeat.schemas import (
    HeartbeatContext,
    HeartbeatDecision,
    HeartbeatOutcome,
    HeartbeatTarget,
)
from src.domains.shared.proactive_work import WorkOutcome, WorkReading, WorkRequest
from src.infrastructure.observability.metrics_heartbeat import heartbeat_decisions_total

pytestmark = pytest.mark.unit


def _context(**fields: Any) -> HeartbeatContext:
    base: dict[str, Any] = {
        "calendar_events": [{"summary": "Dinner at the Martins", "start": "20:00", "end": "?"}]
    }
    base.update(fields)
    return HeartbeatContext(**base)


def _notify(**fields: Any) -> HeartbeatDecision:
    base: dict[str, Any] = {
        "action": "notify",
        "reason": "Dinner tonight: worth preparing a gift idea.",
        "message_draft": "Dinner at the Martins tonight at 20:00.",
        "priority": "medium",
        "sources_used": ["UPCOMING_CALENDAR_EVENTS"],
    }
    base.update(fields)
    return HeartbeatDecision(**base)


def _target(decision: HeartbeatDecision | None = None, **context: Any) -> HeartbeatTarget:
    return HeartbeatTarget(
        context=_context(**context),
        decision=decision or _notify(),
        decision_tokens_in=100,
        decision_tokens_out=20,
        decision_tokens_cache=0,
        decision_tokens_cache_write=0,
        billing_records=("decision",),  # type: ignore[arg-type]
    )


def _reading(outcome: WorkOutcome, message: str = "", **fields: Any) -> WorkReading:
    return WorkReading(
        outcome,
        message=message,
        tokens_in=300,
        tokens_out=60,
        tokens_cache=40,
        tokens_cache_write=10,
        billing_records=("work",),  # type: ignore[arg-type]
        **fields,
    )


class TestTheSwitchOffChangesNothing:
    def test_the_decision_is_asked_with_todays_words(self) -> None:
        context = _context()

        system, user = decision_messages(context, "fr")

        assert system.content == read_prompt_file("heartbeat_decision_prompt").format(
            user_language=get_language_name("fr")
        )
        assert user.content == build_decision_user_prompt(context)
        assert "LOOKED INTO" not in user.content


class TestTheDecisionKnowsAWorkFollows:
    def test_it_is_asked_with_the_work_words_and_what_was_looked_into(self) -> None:
        context = _context(
            recent_worked=[{"created_at": "2026-12-26 09:00", "subject": "Tuesday's train strike"}]
        )

        system, user = decision_messages(context, "fr", work=True)

        assert "second step" in system.content
        assert "LOOKED INTO RECENTLY" in user.content
        assert "[2026-12-26 09:00] Tuesday's train strike" in user.content

    def test_nothing_looked_into_reads_as_the_none_line(self) -> None:
        _, user = decision_messages(_context(), "fr", work=True)

        section = user.content.split("LOOKED INTO RECENTLY")[1]
        assert heartbeat_lines()["none_sent_recently"] in section


class TestNoWorkDelaysADeparture:
    def test_a_departure_advice_is_told_at_once(self) -> None:
        target = _target(_notify(sources_used=["DEPARTURE_ADVICE", "CURRENT_WEATHER"]))

        assert not heartbeat_work.work_wanted(target)

    def test_a_pass_admitted_for_the_departure_alone_runs_no_work(self) -> None:
        assert not heartbeat_work.work_wanted(_target(departure_only=True))

    def test_any_other_subject_is_worked(self) -> None:
        assert heartbeat_work.work_wanted(_target())


class TestNoSmsEvidenceReachesTheWork:
    """A loop that makes its own model calls never holds SMS evidence (ADR-107 (c))."""

    def test_a_subject_resting_on_an_sms_is_written_in_one_call(self) -> None:
        target = _target(_notify(sources_used=["SMS"]))

        assert not heartbeat_work.work_wanted(target)

    async def test_the_task_never_quotes_the_sms_section(self, profile: None) -> None:
        from src.domains.sms.summary import SmsSignal

        sms = SmsSignal.model_construct()
        target = _target()
        target.context.sms = sms

        with patch.object(HeartbeatContext, "to_prompt_context", autospec=True) as rendered:
            rendered.side_effect = lambda context: "SMS SECTION" if context.sms else "NO SMS"
            request = await heartbeat_work.work_request(
                uuid4(), target, language="fr", personality=None
            )

        assert "NO SMS" in request.task and "SMS SECTION" not in request.task
        assert target.context.sms is sms  # the decision's own context is left as it was


@pytest.fixture
def profile() -> Any:
    """The person's profile blocks and their conversation, as the message reads them."""
    with (
        patch.object(
            heartbeat_work, "profile_context", new=AsyncMock(return_value=("PSYCHE", "PORTRAIT"))
        ),
        patch.object(heartbeat_work, "conversation_for", return_value=AsyncMock(return_value=())),
    ):
        yield


class TestWhatTheWorkIsGiven:
    async def test_the_prompt_gets_every_value_it_names(self, profile: None) -> None:
        from src.domains.agents.prompts.prompt_loader import load_prompt

        request = await heartbeat_work.work_request(
            uuid4(), _target(), language="fr", personality="Warm and dry."
        )

        rendered = load_prompt("heartbeat_work_prompt").format(
            current_datetime="Sat 26 Dec 2026, 09:00 (Europe/Paris)",
            tool_groups="",
            **request.prompt_values,
        )
        assert "Warm and dry." in rendered
        assert "PSYCHE" in rendered and "PORTRAIT" in rendered
        assert get_language_name("fr") in rendered

    async def test_the_task_carries_the_subject_and_everything_read(self, profile: None) -> None:
        request = await heartbeat_work.work_request(
            uuid4(), _target(), language="fr", personality=None
        )

        assert "Dinner tonight: worth preparing a gift idea." in request.task
        assert "Dinner at the Martins tonight at 20:00." in request.task
        assert "Dinner at the Martins (20:00" in request.task
        assert request.slot == "heartbeat_message"
        assert request.prompt_name == "heartbeat_work_prompt"
        assert request.reminder == heartbeat_lines()["work_reminder"]
        assert request.max_rounds == settings.heartbeat_work_max_rounds
        assert request.bound_seconds >= settings.heartbeat_work_timeout_seconds
        assert request.spend_task_type == "heartbeat"


class TestHowAWorkEnds:
    @staticmethod
    async def _settle(reading: WorkReading | None) -> tuple[Any, AsyncMock]:
        async def _worker(request: WorkRequest) -> WorkReading:
            assert reading is not None
            return reading

        remember = AsyncMock()
        with (
            patch.object(
                heartbeat_work,
                "proactive_worker",
                return_value=None if reading is None else _worker,
            ),
            patch.object(heartbeat_work, "work_request", new=AsyncMock(return_value=None)),
            patch.object(heartbeat_work, "remember_worked", new=remember),
        ):
            settled = await heartbeat_work.work_on(
                uuid4(), _target(), language="fr", personality=None
            )
        return settled, remember

    async def test_a_message_is_sent_with_what_the_work_cost(self) -> None:
        settled, remember = await self._settle(_reading(WorkOutcome.MESSAGE, "The prepared one."))

        assert settled.outcome is HeartbeatOutcome.NOTIFY
        assert settled.target.prepared_message == "The prepared one."
        assert settled.target.decision_tokens_in == 400
        assert settled.target.decision_tokens_out == 80
        assert settled.target.decision_tokens_cache == 40
        assert settled.target.decision_tokens_cache_write == 10
        assert settled.target.billing_records == ("decision", "work")
        remember.assert_not_awaited()

    async def test_nothing_worth_telling_is_a_silence_remembered_and_billed(self) -> None:
        settled, remember = await self._settle(_reading(WorkOutcome.NOTHING))

        assert settled.outcome is HeartbeatOutcome.NOTHING_PREPARED
        assert settled.target is None
        assert settled.spent.decision_tokens_in == 400
        assert settled.spent.billing_records == ("decision", "work")
        assert remember.await_args.args[1] == "Dinner tonight: worth preparing a gift idea."

    async def test_a_failed_work_tells_the_fact_as_it_stands_and_bills_the_work(self) -> None:
        settled, remember = await self._settle(_reading(WorkOutcome.FAILED, failure="timeout"))

        assert settled.outcome is HeartbeatOutcome.NOTIFY
        assert settled.target.prepared_message is None
        assert settled.target.decision_tokens_in == 400
        remember.assert_not_awaited()

    async def test_a_request_that_cannot_be_built_tells_the_fact_as_it_stands(self) -> None:
        async def _worker(request: WorkRequest) -> WorkReading:
            raise AssertionError("never asked")

        with (
            patch.object(heartbeat_work, "proactive_worker", return_value=_worker),
            patch.object(
                heartbeat_work, "work_request", new=AsyncMock(side_effect=KeyError("placeholder"))
            ),
        ):
            settled = await heartbeat_work.work_on(
                uuid4(), _target(), language="fr", personality=None
            )

        assert settled.outcome is HeartbeatOutcome.NOTIFY
        assert settled.target is not None and settled.target.prepared_message is None

    async def test_without_a_worker_the_fact_is_told_as_before(self) -> None:
        settled, _ = await self._settle(None)

        assert settled.outcome is HeartbeatOutcome.NOTIFY
        assert settled.target.prepared_message is None
        assert settled.target.decision_tokens_in == 100


def _counted(outcome: HeartbeatOutcome) -> float:
    return float(
        heartbeat_decisions_total.labels(trigger="tick", outcome=outcome.value)._value.get()
    )


class TestTheSelectionCountsOnceAndBillsTheWork:
    @staticmethod
    async def _select(
        monkeypatch: pytest.MonkeyPatch, settled: heartbeat_work.WorkSettlement
    ) -> tuple[Any, AsyncMock, AsyncMock]:
        monkeypatch.setattr(settings, "heartbeat_work_enabled", True)

        @asynccontextmanager
        async def _db() -> Any:
            account = SimpleNamespace(id=uuid4(), language="fr", last_login=None)
            yield SimpleNamespace(get=AsyncMock(return_value=account))

        decision = (_notify(), 100, 20, 0, 0, ("decision",))
        skip = AsyncMock()
        work = AsyncMock(return_value=settled)
        with (
            patch.object(module, "get_db_context", _db),
            patch.object(module, "last_seen_at", AsyncMock(return_value=None)),
            patch.object(module.ContextAggregator, "aggregate", AsyncMock(return_value=_context())),
            patch.object(module, "get_heartbeat_decision", AsyncMock(return_value=decision)),
            patch.object(module, "recent_worked", AsyncMock(return_value=[])),
            patch.object(module.heartbeat_work, "work_on", work),
            patch.object(
                HeartbeatProactiveTask, "_get_user_personality", AsyncMock(return_value=None)
            ),
            patch.object(HeartbeatProactiveTask, "_track_skip_tokens", skip),
        ):
            target = await HeartbeatProactiveTask().select_target(uuid4())
        return target, skip, work

    async def test_a_worked_message_is_counted_once_as_a_notification(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        worked = _target()
        worked.prepared_message = "Prepared."
        before = _counted(HeartbeatOutcome.NOTIFY)

        target, skip, work = await self._select(
            monkeypatch, heartbeat_work.WorkSettlement(worked, HeartbeatOutcome.NOTIFY, worked)
        )

        assert target is worked
        assert _counted(HeartbeatOutcome.NOTIFY) == before + 1
        skip.assert_not_awaited()
        work.assert_awaited_once()

    async def test_nothing_prepared_is_a_silence_counted_once_with_the_work_billed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        spent = _target()
        spent.decision_tokens_in = 400
        before_nothing = _counted(HeartbeatOutcome.NOTHING_PREPARED)
        before_notify = _counted(HeartbeatOutcome.NOTIFY)

        target, skip, _ = await self._select(
            monkeypatch,
            heartbeat_work.WorkSettlement(None, HeartbeatOutcome.NOTHING_PREPARED, spent),
        )

        assert target is None
        assert _counted(HeartbeatOutcome.NOTHING_PREPARED) == before_nothing + 1
        assert _counted(HeartbeatOutcome.NOTIFY) == before_notify
        assert skip.await_args.args[1] == 400

    async def test_the_switch_off_runs_no_work(self, monkeypatch: pytest.MonkeyPatch) -> None:
        target, _, work = await self._select(
            monkeypatch, heartbeat_work.WorkSettlement(None, HeartbeatOutcome.NOTIFY, _target())
        )
        monkeypatch.setattr(settings, "heartbeat_work_enabled", False)

        @asynccontextmanager
        async def _db() -> Any:
            account = SimpleNamespace(id=uuid4(), language="fr", last_login=None)
            yield SimpleNamespace(get=AsyncMock(return_value=account))

        decision = (_notify(), 100, 20, 0, 0, ())
        work_off = AsyncMock()
        with (
            patch.object(module, "get_db_context", _db),
            patch.object(module, "last_seen_at", AsyncMock(return_value=None)),
            patch.object(module.ContextAggregator, "aggregate", AsyncMock(return_value=_context())),
            patch.object(module, "get_heartbeat_decision", AsyncMock(return_value=decision)),
            patch.object(module.heartbeat_work, "work_on", work_off),
        ):
            told = await HeartbeatProactiveTask().select_target(uuid4())

        assert told is not None and told.prepared_message is None
        work_off.assert_not_awaited()


class TestTheMessageWorkedIsTheMessageSent:
    async def test_no_second_writing_and_the_cost_is_the_selections(self) -> None:
        target = _target()
        target.prepared_message = "The prepared one."
        record = SimpleNamespace(model_name="the work's model")
        target.billing_records = (record,)  # type: ignore[assignment]
        writer = AsyncMock()

        with (
            patch.object(module, "generate_heartbeat_message", writer),
            patch.object(
                HeartbeatProactiveTask, "_get_user_personality", AsyncMock(return_value=None)
            ),
        ):
            result = await HeartbeatProactiveTask().generate_content(uuid4(), target, "fr")

        writer.assert_not_awaited()
        assert result.success and result.content == "The prepared one."
        assert (result.tokens_in, result.tokens_out) == (100, 20)
        assert result.billing_records == (record,)
        assert result.model_name == "the work's model"
