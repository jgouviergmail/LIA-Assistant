"""The contract « Terminé quand… » of a ticket, as rules (lot 29b).

The owner writes when a ticket is done, one criterion per line. After a run that
ran to its end, a check reads what the ticket holds — the answers LIA filed on it
and the acts the register holds for its runs — and reports criterion by criterion
what it found. What that report DECIDES is written here, and nowhere else:

- **every criterion met** — the contract is kept: the ticket waits for the
  owner's validation, or closes when its owner asked for that (Q3);
- **a criterion still missing** — one more automatic pass while the cycle has one
  left (Q4: two, on top of the run cap), else the ticket waits for validation
  with what is missing said;
- **a criterion only the person can unblock** — the ticket waits for them, with
  the question;
- **no judgement** — a check that failed, was refused a ceiling, or answered
  something that does not cover every criterion exactly once: « not verified »,
  never a guess in either direction.

The model never decides any of this: it reports findings, and a partial report
is read as no report at all. The criteria are always the owner's words — the
verdict carries THEIR text, never the judge's rewording of it.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from src.core.constants import (
    WORKBOARD_CONTRACT_NOTE_MAX_CHARS,
    WORKBOARD_CONTRACT_QUESTION_MAX_CHARS,
)
from src.domains.workboard.constants import TicketStatus

#: A list marker the owner may type before a criterion: a dash, a star, a bullet,
#: or a number followed by a full stop or a parenthesis — always followed by a
#: space, so « 1.5 kg » or « 2025 budget » stay whole.
_MARKER = re.compile(r"^(?:[-*•–—]+|\d{1,2}[.)])(?:\s+|$)")


class CriterionStatus(str, Enum):
    """What the check found for one criterion."""

    MET = "met"
    MISSING = "missing"
    #: Only the person can unblock it: a choice, an access, an answer.
    BLOCKED = "blocked"


class ContractOutcome(str, Enum):
    """What a check decided for the whole contract."""

    MET = "met"
    #: A criterion is missing and the cycle still has a pass: LIA runs again.
    RETRY = "retry"
    #: A criterion is missing and no pass is left: the owner validates.
    UNMET = "unmet"
    BLOCKED = "blocked"
    UNVERIFIED = "unverified"


class UnverifiedReason(str, Enum):
    """Why a check could not judge — said, never guessed past."""

    JUDGE_FAILED = "judge_failed"
    QUOTA = "quota"
    #: The ticket's record could not be read — the runs that ran it, what LIA
    #: filed on it, the register of its acts: an act may have happened unseen.
    RECORD_UNREADABLE = "record_unreadable"
    #: The report did not cover every criterion exactly once.
    MALFORMED = "malformed"
    #: The owner rewrote the contract while the run was in flight: what was judged
    #: is not what they ask now.
    CHANGED = "changed"


@dataclass(frozen=True)
class Finding:
    """One line of the check's report, as the model wrote it.

    Attributes:
        number: The criterion's number, 1-based, as the check was shown them.
        status: What it says it found — checked against the vocabulary here.
        evidence: What proves it, or what is missing; cut to a bound.
    """

    number: int
    status: str
    evidence: str


@dataclass(frozen=True)
class CriterionVerdict:
    """One criterion and what the check found for it."""

    text: str
    status: CriterionStatus
    evidence: str = ""


@dataclass(frozen=True)
class ContractVerdict:
    """What a check decided, as the ticket keeps it.

    Attributes:
        outcome: The decision.
        criteria: Each criterion judged, in the owner's order; empty when nothing
            could be judged.
        question: What the person must answer, on a blocker.
        reason: Why nothing could be judged, on ``unverified``.
        passes: Automatic passes this cycle has used once this verdict is kept:
            one more on a retry, none once the cycle has ended.
        run_id: The run it judged.
    """

    outcome: ContractOutcome
    criteria: tuple[CriterionVerdict, ...] = field(default_factory=tuple)
    question: str = ""
    reason: UnverifiedReason | None = None
    passes: int = 0
    run_id: str = ""

    def to_payload(self) -> dict[str, Any]:
        """The JSON the ticket's ``contract_verdict`` column stores."""
        return {
            "outcome": self.outcome.value,
            "criteria": [
                {"text": c.text, "status": c.status.value, "evidence": c.evidence}
                for c in self.criteria
            ],
            "question": self.question,
            "reason": self.reason.value if self.reason is not None else None,
            "passes": self.passes,
            "run_id": self.run_id,
        }

    @classmethod
    def from_payload(cls, payload: object) -> ContractVerdict | None:
        """The verdict a stored payload holds, or None when it holds none it can read.

        Args:
            payload: The column's value.

        Returns:
            The verdict, or None for no verdict and for an unreadable one — a
            reader of a stale shape must never be the reason a ticket breaks.
        """
        if not isinstance(payload, dict):
            return None
        try:
            reason = payload.get("reason")
            return cls(
                outcome=ContractOutcome(payload["outcome"]),
                criteria=tuple(
                    CriterionVerdict(
                        text=str(item["text"]),
                        status=CriterionStatus(item["status"]),
                        evidence=str(item.get("evidence") or ""),
                    )
                    for item in payload.get("criteria") or ()
                ),
                question=str(payload.get("question") or ""),
                reason=UnverifiedReason(reason) if reason is not None else None,
                passes=int(payload.get("passes") or 0),
                run_id=str(payload.get("run_id") or ""),
            )
        except KeyError, TypeError, ValueError:
            return None


def criteria_of(done_when: str | None) -> tuple[str, ...]:
    """The criteria the owner wrote: one per non-empty line, list markers dropped.

    Args:
        done_when: The ticket's « Terminé quand… », or None.

    Returns:
        The criteria in the owner's order; empty when the ticket has no contract.
    """
    if not done_when:
        return ()
    criteria = (_MARKER.sub("", line.strip(), count=1).strip() for line in done_when.splitlines())
    return tuple(criterion for criterion in criteria if criterion)


def unverified(reason: UnverifiedReason, *, run_id: str) -> ContractVerdict:
    """The verdict of a check that could not judge.

    Args:
        reason: Why.
        run_id: The run it was to judge.

    Returns:
        An ``unverified`` verdict that ends the cycle.
    """
    return ContractVerdict(outcome=ContractOutcome.UNVERIFIED, reason=reason, run_id=run_id)


def _cut(text: str, limit: int) -> str:
    """A judge's words, trimmed and cut to a bound with a mark."""
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _judged(findings: Sequence[Finding], count: int) -> tuple[CriterionStatus, ...] | None:
    """Each criterion's status, when the report covers each exactly once."""
    statuses: dict[int, CriterionStatus] = {}
    for finding in findings:
        if not 1 <= finding.number <= count or finding.number in statuses:
            return None
        try:
            statuses[finding.number] = CriterionStatus(finding.status)
        except ValueError:
            return None
    if len(statuses) != count:
        return None
    return tuple(statuses[number] for number in range(1, count + 1))


def decide(
    findings: Sequence[Finding],
    *,
    question: str,
    criteria: tuple[str, ...],
    passes: int,
    max_passes: int,
    runs_left: int,
    run_id: str,
) -> ContractVerdict:
    """What a check's report decides for the contract.

    Args:
        findings: The report, one finding per criterion.
        question: What the check would ask the person, on a blocker.
        criteria: The owner's criteria the check was shown, in order.
        passes: Automatic passes this cycle already used.
        max_passes: How many it may use (``WORKBOARD_CONTRACT_MAX_PASSES``).
        runs_left: Runs the ticket may still have in its life.
        run_id: The run judged.

    Returns:
        The verdict to keep on the ticket.
    """
    statuses = _judged(findings, len(criteria))
    asked = _cut(question, WORKBOARD_CONTRACT_QUESTION_MAX_CHARS)
    if statuses is None or (CriterionStatus.BLOCKED in statuses and not asked):
        return unverified(UnverifiedReason.MALFORMED, run_id=run_id)
    evidence = {finding.number: finding.evidence for finding in findings}
    judged = tuple(
        CriterionVerdict(
            text=text,
            status=status,
            evidence=_cut(evidence[number], WORKBOARD_CONTRACT_NOTE_MAX_CHARS),
        )
        for number, (text, status) in enumerate(zip(criteria, statuses, strict=True), start=1)
    )
    if CriterionStatus.BLOCKED in statuses:
        return ContractVerdict(
            outcome=ContractOutcome.BLOCKED, criteria=judged, question=asked, run_id=run_id
        )
    if CriterionStatus.MISSING not in statuses:
        return ContractVerdict(outcome=ContractOutcome.MET, criteria=judged, run_id=run_id)
    if passes < max_passes and runs_left > 0:
        return ContractVerdict(
            outcome=ContractOutcome.RETRY, criteria=judged, passes=passes + 1, run_id=run_id
        )
    return ContractVerdict(outcome=ContractOutcome.UNMET, criteria=judged, run_id=run_id)


#: The column each decision lands the ticket in; a kept contract may close it.
_COLUMNS: dict[ContractOutcome, TicketStatus] = {
    ContractOutcome.MET: TicketStatus.VALIDATING,
    ContractOutcome.RETRY: TicketStatus.TODO,
    ContractOutcome.UNMET: TicketStatus.VALIDATING,
    ContractOutcome.BLOCKED: TicketStatus.WAITING,
    ContractOutcome.UNVERIFIED: TicketStatus.VALIDATING,
}


def column_for(verdict: ContractVerdict, *, close_when_met: bool) -> str:
    """The column a judged run lands its ticket in.

    Args:
        verdict: The decision.
        close_when_met: The owner's choice for THIS ticket: close it once its
            contract is kept, rather than wait for their validation.

    Returns:
        The status to write.
    """
    if verdict.outcome is ContractOutcome.MET and close_when_met:
        return TicketStatus.DONE.value
    return _COLUMNS[verdict.outcome].value


def pending_retry(payload: object, criteria: tuple[str, ...]) -> ContractVerdict | None:
    """The automatic pass a stored verdict still asks for, on these very criteria.

    A cycle runs from a person putting the ticket to work to a decision that ends
    it; only a pending retry belongs to it, and only for the criteria it judged —
    a contract the owner rewrote since starts a cycle of its own, and a verdict on
    other words must never steer the run.

    Args:
        payload: The ticket's stored verdict.
        criteria: The ticket's criteria now.

    Returns:
        The pending retry, or None when the cycle is fresh.
    """
    verdict = ContractVerdict.from_payload(payload)
    if verdict is None or verdict.outcome is not ContractOutcome.RETRY:
        return None
    if tuple(criterion.text for criterion in verdict.criteria) != criteria:
        return None
    return verdict


def passes_used(payload: object, criteria: tuple[str, ...]) -> int:
    """Automatic passes the ticket's current cycle has already used.

    Args:
        payload: The ticket's stored verdict.
        criteria: The ticket's criteria now.

    Returns:
        The passes used, 0 when the cycle is fresh.
    """
    verdict = pending_retry(payload, criteria)
    return 0 if verdict is None else verdict.passes
