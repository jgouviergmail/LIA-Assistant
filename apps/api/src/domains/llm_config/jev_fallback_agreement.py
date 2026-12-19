"""An answer JEV gave and LIA did not apply, compared with what the existing processing decides.

When a usage hands a decision back — its gate refused the answer, or another answer or
another gate of the same call held the whole call back — the existing processing decides
in its place. Whether it decided what the unapplied answer would have applied is the fact
that tells an administrator if a threshold could move: the judgement statistics count how
many answers a level would let through, this counts how many of those the existing
processing confirmed. Each answer is counted at its own score: a precision by score, not
what the call would then have applied (ADR-374 amendment 2026-12-15).

A consumer builds an ``UnappliedAnswer`` when, and only when, an answer of a gate
declared ``compared`` was not applied; whoever runs the existing processing calls
``compare_with_fallback`` once it has decided. Nothing is filed when it did not decide
(a failure, a timeout, a question back to the person): an unknown decision is no
disagreement. The compared terms stay in memory; a flag and a bucket are counted.
"""

from collections.abc import Hashable
from dataclasses import dataclass

from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_statistics_sink import record_fallback_agreement


@dataclass(frozen=True)
class UnappliedAnswer:
    """What JEV answered and LIA did not apply, in the consumer's own terms.

    Attributes:
        usage: The usage the answer belongs to.
        gate_key: The gate that judged it, declared ``compared`` in ``jev_gates``.
        score: The answer's score, as the gate read it.
        answer: What the answer would have applied — a flag, a reference — in the terms
            the existing processing's decision is compared in.
    """

    usage: JevUsage
    gate_key: str
    score: float
    answer: Hashable


def compare_with_fallback(unapplied: UnappliedAnswer | None, decided: Hashable) -> None:
    """File whether the existing processing decided what an unapplied answer would have.

    Args:
        unapplied: The answer that was not applied; ``None`` when there is none to
            compare (JEV concluded, was off, failed, or abstained), which files nothing.
        decided: What the existing processing decided, in the answer's own terms.
    """
    if unapplied is not None:
        record_fallback_agreement(
            unapplied.usage, unapplied.gate_key, unapplied.score, unapplied.answer == decided
        )
