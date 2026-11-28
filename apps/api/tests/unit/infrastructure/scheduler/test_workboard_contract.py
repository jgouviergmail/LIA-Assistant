"""The check of a ticket's contract between its run and its settle (lot 29b).

Only a run that ran to its end is checked, on what the TICKET holds — the acts of
every run that ran it, every answer LIA filed on it; every way the check can fail
reads as « not verified », never as a judgement; what the check decides moves the
settle — its column, its comment, its notification and its stored verdict.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.config import settings
from src.core.constants import WORKBOARD_CONTRACT_EARLIER_ANSWERS_MAX
from src.core.exceptions_domains import UsageLimitExceededError
from src.domains.workboard.constants import RunOutcome, TicketStatus
from src.domains.workboard.contract import (
    ContractOutcome,
    ContractVerdict,
    CriterionStatus,
    CriterionVerdict,
    Finding,
    UnverifiedReason,
)
from src.domains.workboard.record_queries import TicketRecord
from src.infrastructure.scheduler.out_of_turn_run import RunOutcome as StreamOutcome
from src.infrastructure.scheduler.out_of_turn_run import RunResult
from src.infrastructure.scheduler.workboard_contract import (
    ContractRun,
    agreed_contract,
    check_contract,
    contract_run_of,
    settle_with_contract,
)
from src.infrastructure.scheduler.workboard_settle_plan import SettlePlan

pytestmark = pytest.mark.unit

MODULE = "src.infrastructure.scheduler.workboard_contract"
CRITERIA = ("The venue is booked", "Paul has the guest list")
CONTRACT = ContractRun(criteria=CRITERIA, close_when_met=False, passes=0, runs_left=5)
HOLDER = uuid.uuid4()
TICKET = uuid.uuid4()


@dataclass
class _Env:
    record: Any = field(
        default_factory=lambda: AsyncMock(
            return_value=TicketRecord(run_ids=["run-1"], answers=[], answers_left_out=0)
        )
    )
    effects: Any = field(default_factory=lambda: AsyncMock(return_value=[]))
    blocked: Any = field(default_factory=lambda: AsyncMock(return_value=False))
    judge: Any = field(
        default_factory=lambda: AsyncMock(
            return_value=([Finding(1, "met", "Booked"), Finding(2, "met", "Sent")], "")
        )
    )
    spends: list[tuple[str, uuid.UUID, str]] = field(default_factory=list)


@pytest.fixture
def env() -> Iterator[_Env]:
    state = _Env()

    @asynccontextmanager
    async def spend(run_id: str, user_id: uuid.UUID, session_id: str) -> AsyncIterator[Any]:
        state.spends.append((run_id, user_id, session_id))
        yield MagicMock()

    @asynccontextmanager
    async def session() -> AsyncIterator[Any]:
        yield MagicMock()

    with (
        patch(f"{MODULE}.get_db_context", session),
        patch(f"{MODULE}.read_ticket_record", state.record),
        patch(f"{MODULE}.read_runs_effects", state.effects),
        patch(f"{MODULE}.spend_blocked", state.blocked),
        patch(f"{MODULE}.judge_contract", state.judge),
        patch(f"{MODULE}.out_of_turn_spend", spend),
        patch(f"{MODULE}.TokenTrackingCallback"),
    ):
        yield state


async def _check(result: RunResult, contract: ContractRun | None = CONTRACT) -> Any:
    return await check_contract(
        contract,
        result,
        ticket_id=TICKET,
        run_id="run-1",
        holder_id=HOLDER,
        language="fr",
        timezone="Europe/Paris",
    )


FINISHED = RunResult(outcome=StreamOutcome.SUCCESS, text="I booked **Salle Rameau**.")


class TestOnlyAFinishedRunIsChecked:
    async def test_a_ticket_with_no_contract_checks_nothing(self, env: _Env) -> None:
        assert await _check(FINISHED, contract=None) is None
        env.judge.assert_not_awaited()

    @pytest.mark.parametrize(
        "result",
        [
            RunResult(outcome=StreamOutcome.WAITING),
            RunResult(outcome=StreamOutcome.FAILED, error="boom"),
            RunResult(outcome=StreamOutcome.SUCCESS, text="   "),
        ],
    )
    async def test_a_run_that_did_not_finish_is_not_judged(
        self, env: _Env, result: RunResult
    ) -> None:
        assert await _check(result) is None
        env.record.assert_not_awaited()
        env.effects.assert_not_awaited()
        env.judge.assert_not_awaited()


class TestTheCheck:
    async def test_it_judges_the_comment_the_ticket_will_keep(self, env: _Env) -> None:
        verdict = await _check(FINISHED)

        assert verdict is not None and verdict.outcome is ContractOutcome.MET
        kwargs = env.judge.await_args.kwargs
        assert kwargs["criteria"] == CRITERIA
        assert kwargs["user_id"] == HOLDER
        # The flattened comment, as the person reads it: no Markdown markers.
        assert len(kwargs["answers"]) == 1
        assert "**" not in kwargs["answers"][0] and "Salle Rameau" in kwargs["answers"][0]

    async def test_the_evidence_is_what_the_ticket_holds(self, env: _Env) -> None:
        """A point an earlier pass kept is still kept: the acts of every run that
        ran the ticket and every answer LIA filed on it are read, never the latest
        run alone — which would find it « missing » and send LIA to do it twice."""
        env.record.return_value = TicketRecord(
            run_ids=["run-0"], answers=["I wrote to Paul."], answers_left_out=2
        )

        await _check(FINISHED)

        assert env.record.await_args.args[1] == TICKET
        assert env.record.await_args.kwargs == {
            "max_runs": settings.workboard_max_runs_per_ticket,
            "max_answers": WORKBOARD_CONTRACT_EARLIER_ANSWERS_MAX,
        }
        assert env.effects.await_args.args[0] == ["run-0", "run-1"]
        kwargs = env.judge.await_args.kwargs
        assert kwargs["answers"][0] == "I wrote to Paul."
        assert "Salle Rameau" in kwargs["answers"][1], "the checked run's answer comes last"
        assert kwargs["answers_left_out"] == 2

    async def test_the_checked_run_is_read_once(self, env: _Env) -> None:
        env.record.return_value = TicketRecord(
            run_ids=["run-0", "run-1"], answers=[], answers_left_out=0
        )

        await _check(FINISHED)

        assert env.effects.await_args.args[0] == ["run-0", "run-1"]

    async def test_it_bills_the_tickets_own_run_and_holder(self, env: _Env) -> None:
        await _check(FINISHED)

        assert env.spends == [("run-1", HOLDER, f"workboard_ticket_{TICKET}")]

    async def test_the_acts_are_the_registers_succeeded_ones(self, env: _Env) -> None:
        env.effects.return_value = [
            {"label_key": "k", "values": {}, "status": "succeeded", "tool_name": "send_email_tool"},
            {"label_key": "k", "values": {}, "status": "failed", "tool_name": "send_email_tool"},
        ]
        with patch(f"{MODULE}.succeeded_effect_sentences", return_value=["Mail sent"]) as said:
            await _check(FINISHED)

        assert said.call_args.args[0] == env.effects.return_value
        assert env.judge.await_args.kwargs["acts"] == ["Mail sent"]

    async def test_no_session_is_open_when_the_model_is_asked(self) -> None:
        """The record is read on a short session, closed before the call (ADR-304)."""
        open_sessions = 0
        seen: list[int] = []

        @asynccontextmanager
        async def session() -> AsyncIterator[Any]:
            nonlocal open_sessions
            open_sessions += 1
            try:
                yield MagicMock()
            finally:
                open_sessions -= 1

        @asynccontextmanager
        async def spend(*_: Any) -> AsyncIterator[Any]:
            yield MagicMock()

        async def judge(**_: Any) -> Any:
            seen.append(open_sessions)
            return [Finding(1, "met", ""), Finding(2, "met", "")], ""

        with (
            patch(f"{MODULE}.get_db_context", session),
            patch(
                f"{MODULE}.read_ticket_record",
                AsyncMock(return_value=TicketRecord([], [], 0)),
            ),
            patch(f"{MODULE}.read_runs_effects", AsyncMock(return_value=[])),
            patch(f"{MODULE}.spend_blocked", AsyncMock(return_value=False)),
            patch(f"{MODULE}.judge_contract", judge),
            patch(f"{MODULE}.out_of_turn_spend", spend),
            patch(f"{MODULE}.TokenTrackingCallback"),
        ):
            await _check(FINISHED)

        assert seen == [0]

    async def test_a_gap_within_reach_buys_a_pass(self, env: _Env) -> None:
        env.judge.return_value = ([Finding(1, "met", ""), Finding(2, "missing", "No mail")], "")

        verdict = await _check(FINISHED)

        assert verdict is not None and verdict.outcome is ContractOutcome.RETRY
        assert verdict.passes == 1

    async def test_a_cycle_out_of_passes_is_unmet(self, env: _Env) -> None:
        env.judge.return_value = ([Finding(1, "met", ""), Finding(2, "missing", "")], "")
        spent = ContractRun(
            criteria=CRITERIA,
            close_when_met=False,
            passes=settings.workboard_contract_max_passes,
            runs_left=5,
        )

        verdict = await _check(FINISHED, contract=spent)

        assert verdict is not None and verdict.outcome is ContractOutcome.UNMET


class TestACheckThatCannotJudgeSaysSo:
    async def test_an_unread_register_never_sends_lia_back(self, env: _Env) -> None:
        """No act read could mean an act unseen: a retry could do it twice."""
        env.effects.side_effect = RuntimeError("no database")

        verdict = await _check(FINISHED)

        assert verdict is not None and verdict.outcome is ContractOutcome.UNVERIFIED
        assert verdict.reason is UnverifiedReason.RECORD_UNREADABLE
        env.judge.assert_not_awaited()

    async def test_an_unread_ticket_never_sends_lia_back_either(self, env: _Env) -> None:
        """An earlier run unseen is an act unseen."""
        env.record.side_effect = RuntimeError("no database")

        verdict = await _check(FINISHED)

        assert verdict is not None and verdict.reason is UnverifiedReason.RECORD_UNREADABLE
        env.effects.assert_not_awaited()
        env.judge.assert_not_awaited()

    async def test_a_ceiling_asked_first_skips_the_call(self, env: _Env) -> None:
        env.blocked.return_value = True

        verdict = await _check(FINISHED)

        assert verdict is not None and verdict.reason is UnverifiedReason.QUOTA
        env.judge.assert_not_awaited()
        assert env.spends == []

    async def test_a_ceiling_at_the_door(self, env: _Env) -> None:
        env.judge.side_effect = UsageLimitExceededError(user_id=str(HOLDER))

        verdict = await _check(FINISHED)

        assert verdict is not None and verdict.reason is UnverifiedReason.QUOTA

    async def test_a_model_failure(self, env: _Env) -> None:
        env.judge.side_effect = RuntimeError("provider down")

        verdict = await _check(FINISHED)

        assert verdict is not None and verdict.reason is UnverifiedReason.JUDGE_FAILED

    async def test_a_check_past_its_bound(self, env: _Env) -> None:
        async def slow(**_: Any) -> Any:
            await asyncio.sleep(5)

        env.judge.side_effect = slow
        with patch(f"{MODULE}.contract_check_bound_seconds", return_value=0.05):
            verdict = await _check(FINISHED)

        assert verdict is not None and verdict.reason is UnverifiedReason.JUDGE_FAILED

    async def test_a_cancellation_is_never_swallowed(self, env: _Env) -> None:
        env.judge.side_effect = asyncio.CancelledError()

        with pytest.raises(asyncio.CancelledError):
            await _check(FINISHED)


def _plan(comment: str = "Booked Salle Rameau.") -> SettlePlan:
    return SettlePlan(
        status=TicketStatus.VALIDATING.value,
        outcome=RunOutcome.SUCCESS.value,
        comment=comment,
        error=None,
    )


def _verdict(outcome: ContractOutcome, statuses: tuple[str, ...], **extra: Any) -> ContractVerdict:
    return ContractVerdict(
        outcome=outcome,
        criteria=tuple(
            CriterionVerdict(text, CriterionStatus(status), "")
            for text, status in zip(CRITERIA, statuses, strict=True)
        ),
        run_id="run-1",
        **extra,
    )


class TestWhatTheVerdictMovesInTheSettle:
    def test_no_check_settles_as_ever(self) -> None:
        plan = _plan()
        assert settle_with_contract(plan, None, CONTRACT, language="fr") is plan

    def test_a_kept_contract_waits_for_validation(self) -> None:
        verdict = _verdict(ContractOutcome.MET, ("met", "met"))
        plan = settle_with_contract(_plan(), verdict, CONTRACT, language="fr")

        assert plan.status == TicketStatus.VALIDATING.value
        assert plan.comment is not None
        assert plan.comment.startswith("Booked Salle Rameau.\n\n")
        assert "2/2" in plan.comment
        assert plan.notify is True
        assert ContractVerdict.from_payload(plan.contract_verdict) == verdict

    def test_a_kept_contract_closes_when_its_owner_asked(self) -> None:
        closing = ContractRun(criteria=CRITERIA, close_when_met=True, passes=0, runs_left=5)
        plan = settle_with_contract(
            _plan(), _verdict(ContractOutcome.MET, ("met", "met")), closing, language="fr"
        )
        assert plan.status == TicketStatus.DONE.value

    def test_a_pass_goes_back_to_work_and_tells_nobody(self) -> None:
        verdict = _verdict(ContractOutcome.RETRY, ("met", "missing"), passes=1)
        plan = settle_with_contract(_plan(), verdict, CONTRACT, language="fr")

        assert plan.status == TicketStatus.TODO.value
        assert plan.notify is False

    def test_an_unmet_contract_names_what_is_missing(self) -> None:
        verdict = _verdict(ContractOutcome.UNMET, ("met", "missing"))
        plan = settle_with_contract(_plan(), verdict, CONTRACT, language="fr")

        assert plan.status == TicketStatus.VALIDATING.value
        assert plan.comment is not None
        assert plan.comment.endswith("\n- Paul has the guest list")

    def test_a_blocker_waits_for_the_person_with_the_question(self) -> None:
        verdict = _verdict(
            ContractOutcome.BLOCKED, ("blocked", "met"), question="Which date, 14 or 21?"
        )
        plan = settle_with_contract(_plan(), verdict, CONTRACT, language="fr")

        assert plan.status == TicketStatus.WAITING.value
        assert plan.outcome == RunOutcome.WAITING.value
        assert plan.comment is not None and plan.comment.endswith("Which date, 14 or 21?")
        assert plan.notify is True

    def test_not_verified_is_said(self) -> None:
        verdict = ContractVerdict(
            outcome=ContractOutcome.UNVERIFIED, reason=UnverifiedReason.QUOTA, run_id="run-1"
        )
        plan = settle_with_contract(_plan(), verdict, CONTRACT, language="en")

        assert plan.status == TicketStatus.VALIDATING.value
        assert plan.comment is not None and "could not check" in plan.comment

    def test_a_long_answer_is_cut_so_the_contract_is_still_said(self) -> None:
        verdict = _verdict(ContractOutcome.UNMET, ("missing", "missing"))
        long = "word " * settings.workboard_comment_max_chars
        plan = settle_with_contract(_plan(long), verdict, CONTRACT, language="fr")

        assert plan.comment is not None
        assert len(plan.comment) <= settings.workboard_comment_max_chars
        assert plan.comment.endswith("- The venue is booked\n- Paul has the guest list")


class TestTheContractIsRereadBeforeItDecides:
    """The owner may rewrite « Terminé quand… » while LIA is running: the check
    judged the words of the claim, and the settle acts on the ones in force now."""

    @staticmethod
    def _repository(terms: tuple[str | None, bool] | None) -> Any:
        repository = MagicMock()
        repository.lock_contract_terms = AsyncMock(return_value=terms)
        return repository

    @staticmethod
    def _met() -> ContractVerdict:
        return _verdict(ContractOutcome.MET, ("met", "met"))

    async def test_the_same_words_keep_the_verdict_and_todays_choice(self) -> None:
        words = "\n".join(f"- {criterion}" for criterion in CRITERIA)
        contract, verdict = await agreed_contract(
            self._repository((words, True)), TICKET, CONTRACT, self._met()
        )
        assert verdict is not None and verdict.outcome is ContractOutcome.MET
        assert contract.close_when_met is True, "the owner's latest choice decides"

    async def test_rewritten_words_are_judged_by_nobody(self) -> None:
        contract, verdict = await agreed_contract(
            self._repository(("- The venue is booked", False)), TICKET, CONTRACT, self._met()
        )
        assert verdict is not None
        assert verdict.outcome is ContractOutcome.UNVERIFIED
        assert verdict.reason is UnverifiedReason.CHANGED

    @pytest.mark.parametrize("words", [None, "", "   "])
    async def test_a_contract_withdrawn_mid_run_is_no_contract(self, words: str | None) -> None:
        _contract, verdict = await agreed_contract(
            self._repository((words, False)), TICKET, CONTRACT, self._met()
        )
        assert verdict is None

    async def test_a_ticket_deleted_mid_run_is_no_contract(self) -> None:
        _contract, verdict = await agreed_contract(
            self._repository(None), TICKET, CONTRACT, self._met()
        )
        assert verdict is None


class TestTheContractAClaimCarries:
    def _ticket(self, **values: Any) -> Any:
        ticket = MagicMock()
        ticket.done_when = "- The venue is booked\n- Paul has the guest list"
        ticket.close_when_met = False
        ticket.contract_verdict = None
        ticket.run_count = 3
        for name, value in values.items():
            setattr(ticket, name, value)
        return ticket

    def test_no_words_no_contract(self) -> None:
        assert contract_run_of(self._ticket(done_when=None)) is None

    def test_what_the_check_needs(self) -> None:
        pending = _verdict(ContractOutcome.RETRY, ("met", "missing"), passes=1).to_payload()
        contract = contract_run_of(self._ticket(contract_verdict=pending, close_when_met=True))

        assert contract == ContractRun(
            criteria=CRITERIA,
            close_when_met=True,
            passes=1,
            runs_left=settings.workboard_max_runs_per_ticket - 3,
        )

    def test_no_run_left_is_none_left(self) -> None:
        contract = contract_run_of(self._ticket(run_count=settings.workboard_max_runs_per_ticket))
        assert contract is not None and contract.runs_left == 0
