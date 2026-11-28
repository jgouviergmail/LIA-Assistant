"""The check of a ticket's contract, between a run and its settle (lot 29b).

A run that ran to its end — an answer, no question, no draft — on a ticket whose
owner wrote « Terminé quand… » is checked before it settles. What the check
DECIDES is the contract's rule (``domains/workboard/contract.py``); what is
written here is how it is reached, and five properties hold:

- **the evidence is what the TICKET holds.** The acts of every run that ran it
  and every answer LIA filed on it, never the checked run alone: a ticket is
  carried by several runs — its passes, a run that stopped on a question and the
  one that resumed — and a point an earlier one kept would read as missing, which
  sends LIA back to do an act twice.
- **nothing is held across the call.** The ticket's record and the register are
  read on short sessions of their own, closed before the model is asked; the
  accounting persists after the answer, in a transaction of its own (ADR-304).
- **the check bills the ticket's own run.** Its tokens are filed under the run's
  id and the holder's account (``out_of_turn_spend``), so what the ticket says it
  cost includes what checking it cost; the turn filed the run's decision, and
  the check joins it (``DECISION_FILERS``).
- **it is bounded.** One call of its slot and the work around it
  (``run_bound_seconds``); the reaper's patience includes that bound, so a live
  claim is never taken back in the middle of its check.
- **a check that cannot judge says so.** The record unreadable, a ceiling, a
  model failure or a timeout: « not verified », never a guess — and a record
  that could not say what happened never sends LIA back to do it again.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import (
    WORKBOARD_CONTRACT_EARLIER_ANSWERS_MAX,
    WORKBOARD_CONTRACT_JUDGE_LLM_TYPE,
    WORKBOARD_RUN_SESSION_PREFIX,
)
from src.core.exceptions_domains import UsageLimitExceededError
from src.core.i18n_workboard import WorkboardMessages
from src.core.llm_config_helper import run_bound_seconds
from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.domains.agents.effects.turn_summary import read_runs_effects, succeeded_effect_sentences
from src.domains.usage_limits.enforcement import spend_blocked
from src.domains.workboard.constants import RunOutcome, TicketStatus
from src.domains.workboard.contract import (
    ContractOutcome,
    ContractVerdict,
    CriterionStatus,
    UnverifiedReason,
    column_for,
    criteria_of,
    decide,
    passes_used,
    unverified,
)
from src.domains.workboard.contract_judge import judge_contract
from src.domains.workboard.record_queries import read_ticket_record
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from src.infrastructure.observability.metrics_workboard import workboard_contract_checks_total
from src.infrastructure.proactive.tracking import out_of_turn_spend
from src.infrastructure.scheduler.workboard_settle_plan import SettlePlan, plan_settle

if TYPE_CHECKING:
    from src.domains.workboard.models import WorkboardTicket
    from src.domains.workboard.repository import WorkboardRepository
    from src.infrastructure.scheduler.out_of_turn_run import RunResult

logger = structlog.get_logger(__name__)

#: The sentence each decision files on the ticket, by the contract's outcome.
_DECISIONS: dict[ContractOutcome, str] = {
    ContractOutcome.MET: "met",
    ContractOutcome.RETRY: "retry",
    ContractOutcome.UNMET: "unmet",
    ContractOutcome.BLOCKED: "blocked",
    ContractOutcome.UNVERIFIED: "unverified",
}


@dataclass(frozen=True)
class ContractRun:
    """A claimed ticket's contract, as its check and its settle need it.

    Attributes:
        criteria: The owner's points, in order.
        close_when_met: The owner's choice: a kept contract closes the ticket.
        passes: Automatic passes the current cycle already used.
        runs_left: Runs the ticket may still have once this one is counted.
    """

    criteria: tuple[str, ...]
    close_when_met: bool
    passes: int
    runs_left: int


def contract_run_of(ticket: WorkboardTicket) -> ContractRun | None:
    """The contract a claimed ticket carries, or None when its owner wrote none.

    Args:
        ticket: The row the claim returned — its run already counted.

    Returns:
        What the check and the settle need.
    """
    criteria = criteria_of(ticket.done_when)
    if not criteria:
        return None
    return ContractRun(
        criteria=criteria,
        close_when_met=bool(ticket.close_when_met),
        passes=passes_used(ticket.contract_verdict, criteria),
        runs_left=max(0, settings.workboard_max_runs_per_ticket - ticket.run_count),
    )


def contract_check_bound_seconds() -> float:
    """How long one check may last: one call of its slot, and the work around it."""
    return run_bound_seconds(0.0, WORKBOARD_CONTRACT_JUDGE_LLM_TYPE)


async def check_contract(
    contract: ContractRun | None,
    result: RunResult,
    *,
    ticket_id: UUID,
    run_id: str,
    holder_id: UUID,
    language: str,
    timezone: str,
) -> ContractVerdict | None:
    """Check a run against its ticket's contract, when there is one to check.

    Only a run that ran to its end is checked — the plan the settle would write
    says so, once, for every reader: a question, a draft or a failure is decided
    by the person or the run cap, never by a check of what was not finished.

    Args:
        contract: The ticket's contract, or None.
        result: What the turn produced.
        ticket_id: The ticket.
        run_id: The run, the key its check bills under.
        holder_id: The account the run executed on.
        language: The holder's language.
        timezone: The holder's zone, for the plan.

    Returns:
        The verdict, or None when nothing was checked.
    """
    answer = _answer_to_check(contract, result, language=language, timezone=timezone)
    if contract is None or answer is None:
        return None
    verdict = await _judged(
        contract,
        answer=answer,
        ticket_id=ticket_id,
        run_id=run_id,
        holder_id=holder_id,
        language=language,
    )
    reason = verdict.reason.value if verdict.reason is not None else "judged"
    workboard_contract_checks_total.labels(outcome=verdict.outcome.value, reason=reason).inc()
    logger.info(
        "workboard_contract_checked",
        ticket_id=str(ticket_id),
        run_id=run_id,
        outcome=verdict.outcome.value,
        reason=reason,
        criteria=len(contract.criteria),
        met=sum(c.status is CriterionStatus.MET for c in verdict.criteria),
        passes=verdict.passes,
    )
    return verdict


def _answer_to_check(
    contract: ContractRun | None, result: RunResult, *, language: str, timezone: str
) -> str | None:
    """The answer a check reads for this run, or None when the run is not checked.

    The plan the settle would write says whether the run ran to its end, once, for
    every reader. The answer is the comment the ticket will keep: the person
    validates what they can read, so that is what is judged.
    """
    if contract is None:
        return None
    plan = plan_settle(result, language=language, timezone=timezone)
    if plan.outcome != RunOutcome.SUCCESS.value or not plan.comment:
        return None
    return markdown_to_plain_text(plan.comment)[: settings.workboard_comment_max_chars]


def cut_check(
    contract: ContractRun | None,
    result: RunResult,
    *,
    run_id: str,
    language: str,
    timezone: str,
) -> ContractVerdict | None:
    """What a check cut before its answer leaves on a run that was to be checked.

    A cancellation — a worker stopping — may cut the check, never the fact that
    the turn is over: the run is still filed as it ran, its contract said « not
    verified ».

    Args:
        contract: The ticket's contract, or None.
        result: What the turn produced.
        run_id: The run.
        language: The holder's language.
        timezone: The holder's zone, for the plan.

    Returns:
        « Not verified », or None when the run was not one a check reads.
    """
    if _answer_to_check(contract, result, language=language, timezone=timezone) is None:
        return None
    logger.warning("workboard_contract_check_cut", run_id=run_id)
    return unverified(UnverifiedReason.JUDGE_FAILED, run_id=run_id)


async def _judged(
    contract: ContractRun,
    *,
    answer: str,
    ticket_id: UUID,
    run_id: str,
    holder_id: UUID,
    language: str,
) -> ContractVerdict:
    """The check itself, every way it can fail said as « not verified »."""
    try:
        async with get_db_context() as db:
            record = await read_ticket_record(
                db,
                ticket_id,
                max_runs=settings.workboard_max_runs_per_ticket,
                max_answers=WORKBOARD_CONTRACT_EARLIER_ANSWERS_MAX,
            )
        # The checked run started, so the history names it; listed here all the
        # same, once, so its acts are read whatever that history holds.
        run_ids = list(dict.fromkeys([*record.run_ids, run_id]))
        acts = succeeded_effect_sentences(await read_runs_effects(run_ids), language)
    except Exception as error:  # noqa: BLE001 — an unread record is « not verified »
        logger.warning(
            "workboard_contract_record_unreadable", run_id=run_id, error_type=type(error).__name__
        )
        return unverified(UnverifiedReason.RECORD_UNREADABLE, run_id=run_id)
    if await spend_blocked(holder_id):
        logger.info("workboard_contract_check_skipped", run_id=run_id, reason="quota")
        return unverified(UnverifiedReason.QUOTA, run_id=run_id)
    try:
        async with out_of_turn_spend(
            run_id, holder_id, f"{WORKBOARD_RUN_SESSION_PREFIX}{ticket_id}"
        ) as tracker:
            async with asyncio.timeout(contract_check_bound_seconds()):
                findings, question = await judge_contract(
                    criteria=contract.criteria,
                    answers=[*record.answers, answer],
                    answers_left_out=record.answers_left_out,
                    acts=acts,
                    language=language,
                    user_id=holder_id,
                    tokens=TokenTrackingCallback(tracker, run_id),
                )
    except UsageLimitExceededError:
        logger.info("workboard_contract_check_skipped", run_id=run_id, reason="quota")
        return unverified(UnverifiedReason.QUOTA, run_id=run_id)
    except Exception as error:  # noqa: BLE001 — a failed check is « not verified »
        logger.warning(
            "workboard_contract_check_failed", run_id=run_id, error_type=type(error).__name__
        )
        return unverified(UnverifiedReason.JUDGE_FAILED, run_id=run_id)
    return decide(
        findings,
        question=question,
        criteria=contract.criteria,
        passes=contract.passes,
        max_passes=settings.workboard_contract_max_passes,
        runs_left=contract.runs_left,
        run_id=run_id,
    )


async def agreed_contract(
    repository: WorkboardRepository,
    ticket_id: UUID,
    contract: ContractRun,
    verdict: ContractVerdict,
) -> tuple[ContractRun, ContractVerdict | None]:
    """What the settle may act on: the contract in force now, and the verdict if it is about it.

    The owner may rewrite « Terminé quand… », or change their choice to close a
    kept one, while LIA works. The check judged the words of the claim, so a
    contract they rewrote was judged by nobody — and must not close the ticket on
    what they no longer ask. Their latest choice, on the other hand, is the one
    that decides. Reads the row under a lock, so an edit cannot land in between.

    Args:
        repository: The settle's repository: the row is locked in its transaction.
        ticket_id: The ticket.
        contract: The contract the claim carried.
        verdict: What the check decided about it.

    Returns:
        The contract as it stands, and the verdict — None when the ticket no longer
        has a contract, « not verified » when it was rewritten.
    """
    terms = await repository.lock_contract_terms(ticket_id)
    if terms is None:
        return contract, None
    done_when, close_when_met = terms
    criteria = criteria_of(done_when)
    if not criteria:
        return contract, None
    if criteria != contract.criteria:
        logger.info("workboard_contract_changed_mid_run", ticket_id=str(ticket_id))
        return contract, unverified(UnverifiedReason.CHANGED, run_id=verdict.run_id)
    return replace(contract, close_when_met=close_when_met), verdict


def contract_history(plan: SettlePlan) -> dict[str, object]:
    """What a run's history entry says of the contract, as bounded facts.

    « LIA a terminé » alone would hide why a ticket went back to work, or who
    closed it: the entry carries the check's decision, and that the decision
    closed the ticket when its owner asked for that.

    Args:
        plan: What the settle wrote.

    Returns:
        ``contract`` (a :class:`ContractOutcome` value) and ``closed``; empty for
        a run nobody checked.
    """
    verdict = plan.contract_verdict
    if not verdict:
        return {}
    facts: dict[str, object] = {"contract": verdict["outcome"]}
    if plan.status == TicketStatus.DONE.value:
        facts["closed"] = True
    return facts


def _tail(verdict: ContractVerdict, contract: ContractRun, *, language: str) -> str:
    """What the comment says about the contract, after LIA's own answer."""
    decision = _DECISIONS[verdict.outcome]
    if verdict.outcome is ContractOutcome.MET and contract.close_when_met:
        decision = "met_closed"
    sentence = WorkboardMessages.contract(
        language,
        decision,
        met=sum(c.status is CriterionStatus.MET for c in verdict.criteria),
        total=len(contract.criteria),
        pass_number=verdict.passes,
        max_passes=settings.workboard_contract_max_passes,
    )
    if verdict.outcome is ContractOutcome.UNMET:
        missing = [c.text for c in verdict.criteria if c.status is not CriterionStatus.MET]
        return "\n".join([sentence, *(f"- {text}" for text in missing)])
    if verdict.outcome is ContractOutcome.BLOCKED:
        return f"{sentence}\n{verdict.question}"
    return sentence


def settle_with_contract(
    plan: SettlePlan,
    verdict: ContractVerdict | None,
    contract: ContractRun | None,
    *,
    language: str,
) -> SettlePlan:
    """The settle a checked run writes: its column, its comment, its verdict.

    PURE. The column is the contract's (:func:`column_for`); a blocker waits for
    the person the way a run's own question does, so it notifies them alike; an
    automatic pass tells nobody — the cycle's end does. The comment keeps the
    contract's sentence whole and cuts LIA's answer first, as the confirmation
    comment does: the settle cuts every comment from its END.

    Args:
        plan: What the run alone would have written.
        verdict: The check's decision, or None when nothing was checked.
        contract: The ticket's contract.
        language: The holder's language.

    Returns:
        The plan to settle.
    """
    if verdict is None or contract is None:
        return plan
    tail = _tail(verdict, contract, language=language)
    answer = markdown_to_plain_text(plan.comment or "")
    room = settings.workboard_comment_max_chars - len(tail) - 2
    if len(answer) > room:
        answer = answer[: room - 1].rstrip() + "…" if room > 1 else ""
    blocked = verdict.outcome is ContractOutcome.BLOCKED
    return replace(
        plan,
        status=column_for(verdict, close_when_met=contract.close_when_met),
        outcome=RunOutcome.WAITING.value if blocked else plan.outcome,
        comment="\n\n".join(part for part in (answer, tail) if part),
        notify=verdict.outcome is not ContractOutcome.RETRY,
        contract_verdict=verdict.to_payload(),
    )
