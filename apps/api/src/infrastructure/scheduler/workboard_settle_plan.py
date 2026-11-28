"""What a finished run writes on its ticket, decided from what it produced (ADR-276).

PURE, and apart from the sweep that runs it: the branch table the whole feature is
judged on, callable with a value and enumerable in a test. The runner settles what
this decides; the contract check (lot 29b) may then move the plan — never the
other way round, so a run with no contract settles exactly as it always did.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.core.config import settings
from src.core.constants import WORKBOARD_RUN_ERROR_MAX_CHARS
from src.core.i18n_workboard import WorkboardMessages
from src.domains.agents.effects.confirmation import readable_tool_name
from src.domains.workboard.constants import RunError, RunOutcome, TicketStatus
from src.infrastructure.scheduler.out_of_turn_run import (
    RunOutcome as StreamOutcome,
)
from src.infrastructure.scheduler.out_of_turn_run import RunResult, TurnInterrupt


@dataclass(frozen=True)
class SettlePlan:
    """What a finished run writes on its ticket.

    Attributes:
        status: The column the ticket lands in.
        outcome: A :class:`RunOutcome` value.
        comment: What LIA says on the ticket, or None when there is nothing
            honest to say.
        error: A typed code and a bounded message, on failure.
        pending_action: The draft the person must confirm on the ticket, when
            the run stopped on one (lot 7); None clears whatever was there.
        notify: Whether the settle tells anyone: an automatic pass toward the
            contract does not, the cycle's end does (lot 29b).
        contract_verdict: The check of the ticket's contract to store, or None
            to leave the column as it is (lot 29b).
    """

    status: str
    outcome: str
    comment: str | None
    error: str | None
    pending_action: dict[str, Any] | None = None
    notify: bool = True
    contract_verdict: dict[str, Any] | None = None


def plan_settle(result: RunResult, *, language: str, timezone: str) -> SettlePlan:
    """Decide what a finished run writes, from what it actually produced.

    PURE, and separated from the writing on purpose: this is the branch table
    the whole feature is judged on, and a table you can call with a value is a
    table you can enumerate in a test.

    Five outcomes, and the third one is the reason this is not a two-line
    function: **an answer with no text is not an answer.** A run that streamed
    nothing would otherwise file an empty comment and move the ticket to « en
    validation », telling the person something was done (ADR-275's doctrine —
    a produced-nothing is a refusal, never a success with a shorter body).

    Args:
        result: What the pipeline returned.
        language: The holder's language — the comment is theirs to read.
        timezone: The holder's zone — a draft's dates are previewed in it.

    Returns:
        The status, the outcome, the comment and the error to store.
    """
    if result.interrupt is not None and result.interrupt.draft is not None:
        return _confirming_plan(result.interrupt, language=language, timezone=timezone)
    if result.outcome is StreamOutcome.WAITING:
        capability = readable_tool_name(result.refusals[0][0]) if result.refusals else None
        sentence = WorkboardMessages.waiting(language, capability)
        # A question the turn asked (a clarification) is quoted after the
        # sentence that says the run stopped: it is what the person must
        # answer, in LIA's own words.
        question = result.interrupt.question if result.interrupt is not None else ""
        # What it managed before stopping is kept: the person reads ONE
        # comment about this run, and dropping the work to keep the
        # question would hide what was already done.
        parts = [part for part in (result.text.strip(), sentence, question) if part]
        return SettlePlan(
            status=TicketStatus.WAITING.value,
            outcome=RunOutcome.WAITING.value,
            comment="\n\n".join(parts),
            error=None,
        )
    if result.outcome is StreamOutcome.SUCCESS and result.text.strip():
        return SettlePlan(
            status=TicketStatus.VALIDATING.value,
            outcome=RunOutcome.SUCCESS.value,
            comment=result.text.strip(),
            error=None,
        )
    # A failure leaves the ticket where the run found it — « en cours », with a
    # code the board renders — and nothing retries it: the person decides, with
    # « Lancer maintenant ». An automatic retry of a permanent failure is how a
    # ticket burns its ten runs overnight.
    code = RunError.EMPTY_ANSWER if result.outcome is StreamOutcome.SUCCESS else RunError.RUN_FAILED
    detail = (result.error or "").strip()
    message = f"{code.value}: {detail}" if detail else code.value
    return SettlePlan(
        status=TicketStatus.IN_PROGRESS.value,
        outcome=RunOutcome.FAILED.value,
        comment=None,
        error=message[:WORKBOARD_RUN_ERROR_MAX_CHARS],
    )


def _confirming_plan(interrupt: TurnInterrupt, *, language: str, timezone: str) -> SettlePlan:
    """What a run writes when it built an action the person must confirm.

    The comment is EXACTLY what the chat showed — the card the renderer wrote
    and the question the model asked, one stream (lot 14) — followed by how to
    answer on the ticket. Nothing is rendered a second time here: until lot 14
    the question already carried the model's card and this appended the
    renderer's preview to it, so the e-mail was read twice on the ticket. The
    draft itself travels on the row, so the answer can be matched to exactly
    what was shown (ADR-092).

    Args:
        interrupt: The draft critique the turn stopped on.
        language: The holder's language.
        timezone: The holder's zone — unused since the card comes with the
            question, kept so every settle plan takes the same arguments.

    Returns:
        The plan: « à confirmer », outcome ``confirming``, the draft stored.
    """
    del timezone
    draft = interrupt.draft or {}
    batch = draft.get("batch") or []
    return SettlePlan(
        status=TicketStatus.CONFIRMING.value,
        outcome=RunOutcome.CONFIRMING.value,
        comment=_bounded_confirming_comment(language, question=interrupt.question),
        error=None,
        pending_action={
            "draft_id": draft.get("draft_id"),
            "draft_type": draft.get("draft_type"),
            "draft_content": draft.get("draft_content") or {},
            "tool_name": draft.get("tool_name"),
            "question": interrupt.question,
            "approved": False,
            **({"batch": batch} if batch else {}),
        },
    )


def _bounded_confirming_comment(language: str, *, question: str) -> str:
    """The confirmation comment, cut to the column's cap from the QUESTION.

    The settle cuts every comment to ``workboard_comment_max_chars`` from the
    end — and the end of this one is the sentence that says how to answer. A
    long card (an email body) must therefore lose its tail, never the
    instruction.

    Args:
        language: The holder's language.
        question: What LIA asked — the card and the question, as streamed.

    Returns:
        A comment that fits the cap with the instruction in place.
    """
    cap = settings.workboard_comment_max_chars
    comment = WorkboardMessages.confirming(language, question=question)
    if len(comment) <= cap:
        return comment
    room = cap - len(WorkboardMessages.confirming(language, question="")) - 3
    shortened = question[: room - 1].rstrip() + "…" if room > 1 else ""
    return WorkboardMessages.confirming(language, question=shortened)


#: Columns a run lands in when the next move is the PERSON's. The ticket goes
#: back to its owner there: a question nobody is holding is a question nobody
#: answers.
HANDED_BACK_STATUSES: frozenset[str] = frozenset(
    {TicketStatus.WAITING.value, TicketStatus.CONFIRMING.value, TicketStatus.VALIDATING.value}
)

#: Outcomes of a run that stopped on a QUESTION the person answers on the
#: ticket — the thread's own record of it is dropped, so the chat stays free.
STOPPED_ON_A_QUESTION: frozenset[str] = frozenset(
    {RunOutcome.WAITING.value, RunOutcome.CONFIRMING.value}
)
