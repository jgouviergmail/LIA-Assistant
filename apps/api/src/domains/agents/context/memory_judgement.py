"""What a turn keeps of its memory judge (plan 2026-12-22, lot C).

A turn may build its memory profile several times — the router-entry prefetch, the ReAct
setup, the response's completion with the people the turn designates. The judge that
selects the person's facts for the message is asked ONCE: this holder, carried by the
run's context (``LiaRuntimeContext.memory_judgement``), keeps the usage's switch as the
turn first read it, what the judge kept, and whether the turn already asked.

Types only. Who asks, reads and files is ``agents/services/memory_selection``.

The holder is a plain class, like ``TurnEngine``: the run context is resolved by Pydantic
for every tool's schema, which treats a plain class as an opaque value and would walk a
dataclass's fields — and their imports — instead.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.domains.llm_config.jev_settings import JevSnapshot
    from src.domains.memories.models import Memory

__all__ = ["JudgedFact", "TurnMemoryJudgement"]


@dataclass(frozen=True, slots=True)
class JudgedFact:
    """One fact the judge kept for the turn's message.

    Attributes:
        memory: The fact, read without its vectors.
        similarity: Its similarity to the message, as the candidates' read ranked it.
        probability: The judge's probability that it is a fact to have in mind.
    """

    memory: Memory
    similarity: float
    probability: float


class TurnMemoryJudgement:
    """One turn's memory judge: its switch, its answer, and whether the turn asked.

    Live and shared, never copied: every profile the turn builds, a derived sub-agent's
    included, reads the same holder.

    Attributes:
        snapshot: The usage's switch and thresholds, read once by the turn; None before.
        kept: What the judge kept for the turn, most probable first; None while no
            judgement was read (never asked, or the request failed).
        asked: Whether the turn's judgement ran to its end — read, failed, cancelled, or
            with nothing to ask: it is not run again.
        pending: While a build of the turn is asking, what the other builds wait on;
            None otherwise.
    """

    __slots__ = ("asked", "kept", "pending", "snapshot")

    def __init__(self) -> None:
        """Start with nothing read and nothing asked."""
        self.snapshot: JevSnapshot | None = None
        self.kept: tuple[JudgedFact, ...] | None = None
        self.asked: bool = False
        self.pending: asyncio.Future[None] | None = None

    def __repr__(self) -> str:
        """Counts and flags only: a fact's words never reach a log through a repr."""
        kept = None if self.kept is None else len(self.kept)
        return (
            f"TurnMemoryJudgement(read={self.snapshot is not None}, kept={kept}, "
            f"asked={self.asked})"
        )
