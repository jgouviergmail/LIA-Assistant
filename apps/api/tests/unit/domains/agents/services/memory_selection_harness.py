"""The doubles the memory-selection tests share (plan 2026-12-22, lot C).

The decision provider faked at the items door, the account's facts, the books a consumer
files, and the turn's carrier: used by the consumer's own tests and by the tests of its
wiring in the memory profile.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.services import memory_selection
from src.domains.agents.services.memory_selection import judged_additions
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import JevSnapshot
from src.domains.memories.models import Memory
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import NoulAnswer

OWNER = uuid4()


def fact(
    content: str, *, weight: int = 0, category: str = "personal", pinned: bool = True
) -> Memory:
    return Memory(
        id=uuid4(),
        user_id=OWNER,
        category=category,
        pinned=pinned,
        importance=0.9,
        created_at=datetime(2026, 1, 15, tzinfo=UTC),
        last_accessed_at=None,
        usage_count=0,
        invalidated_at=None,
        content=content,
        emotional_weight=weight,
        trigger_topic="",
    )


ON = JevSnapshot(requested=True, readiness="ready")
OFF = JevSnapshot(requested=False, readiness="ready")
VECTOR = [0.1] * 4
MESSAGE = "What should I bring to my sister on Sunday?"
#: A sentence of full-width characters: an alphabet where a character is about a token.
LONG_FACT = "他的姐姐住在里昂，自二〇一九年起在医院担任夜班护士，每周三休息。" * 19

type Hits = list[tuple[Memory, float]]


class Judge:
    """The decision provider, faked at the items door: it answers each fact by its words."""

    def __init__(
        self,
        answers: dict[str, float] | None = None,
        *,
        outcome: str = "success",
        error: BaseException | None = None,
        drop: int = 0,
        gate_open: asyncio.Event | None = None,
    ) -> None:
        self.answers = answers or {}
        self.outcome = outcome
        self.error = error
        self.drop = drop
        self.gate_open = gate_open
        self.asked: list[dict[str, Any]] = []

    async def __call__(
        self, usage: JevUsage, snapshot: JevSnapshot, **kwargs: Any
    ) -> DecisionAttempt:
        self.asked.append({"usage": usage, "snapshot": snapshot, **kwargs})
        if self.gate_open is not None:
            await self.gate_open.wait()
        if self.error is not None:
            raise self.error
        if self.outcome != "success":
            return DecisionAttempt(outcome=self.outcome)
        held = kwargs["state"]["memories"]
        nouls = {
            f"q_{key}": NoulAnswer(type="noul", noul=self.answers.get(words, 0.0))
            for key, words in held.items()
        }
        for key in list(nouls)[len(nouls) - self.drop :]:
            del nouls[key]
        return DecisionAttempt(outcome="success", nouls=nouls)

    def words_asked(self, call: int = 0) -> list[str]:
        """The facts one request held, in the order of its keys."""
        return list(self.asked[call]["state"]["memories"].values())


class SelectionStage:
    """The account's facts, the judge and the books, faked; the turn's carrier when asked."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, facts: Hits, judge: Judge) -> None:
        self.facts = facts
        self.judge = judge
        self.events: list[str] = []
        self.limits: list[int] = []
        self.actions: list[dict[str, Any]] = []
        self.outcomes: list[tuple[JevUsage, str]] = []
        #: What was counted for the day: (tally, amount), in the order it was filed.
        self.tallies: list[tuple[str, int]] = []
        self.candidates_error: Exception | None = None
        self.probabilities: dict[str, float] = {}
        self._monkeypatch = monkeypatch
        monkeypatch.setattr(memory_selection, "nearest_facts", self._nearest)
        monkeypatch.setattr(memory_selection, "ask_items", self._ask)
        monkeypatch.setattr(memory_selection, "record_action", self._record)
        monkeypatch.setattr(memory_selection, "count_jev_outcome", self._count)
        monkeypatch.setattr(memory_selection, "count_jev_tally", self._tally)
        monkeypatch.setattr(memory_selection, "ambient_run_id", lambda: "turn-run")
        monkeypatch.setattr(memory_selection, "runtime_context_if_running", lambda: None)

    def switch(self, snapshot: JevSnapshot) -> AsyncMock:
        """Set what the turn reads of the switch; the read itself is recorded."""

        async def read(usage: JevUsage) -> JevSnapshot:
            self.events.append("switch read")
            return snapshot

        reader = AsyncMock(side_effect=read)
        self._monkeypatch.setattr(memory_selection, "load_jev_snapshot", reader)
        return reader

    def in_a_turn(self) -> LiaRuntimeContext:
        """Run what follows inside one turn: one carrier for every call."""
        context = LiaRuntimeContext(user_id=OWNER, thread_id="thread", conversation_id="talk")
        self._monkeypatch.setattr(memory_selection, "runtime_context_if_running", lambda: context)
        return context

    async def _nearest(self, user_id: UUID, embedding: list[float], *, limit: int) -> Hits:
        self.events.append("candidates read")
        self.limits.append(limit)
        if self.candidates_error is not None:
            raise self.candidates_error
        return list(self.facts[:limit])

    async def _ask(self, usage: JevUsage, snapshot: JevSnapshot, **kwargs: Any) -> DecisionAttempt:
        self.events.append("judge asked")
        return await self.judge(usage, snapshot, **kwargs)

    async def _record(self, user_id: UUID, diagnostic: Any, **kwargs: Any) -> None:
        self.actions.append(kwargs)

    def _count(self, usage: JevUsage, outcome: str) -> None:
        self.outcomes.append((usage, outcome))

    def _tally(self, usage: JevUsage, tally: str, amount: int = 1) -> None:
        self.tallies.append((tally, amount))

    async def add(self, snapshot: JevSnapshot, served: Hits, *, room: int = 10) -> Hits:
        """What the judge adds, as the ``(fact, score)`` pairs a profile takes."""
        added = await judged_additions(
            snapshot, user_id=OWNER, message=MESSAGE, embedding=VECTOR, served=served, room=room
        )
        self.probabilities = {fact.memory.content: fact.probability for fact in added}
        return [(fact.memory, fact.similarity) for fact in added]


def words(pairs: Sequence[tuple[Memory, float]]) -> list[str]:
    return [memory.content for memory, _similarity in pairs]


SISTER = fact("Her sister Camille lives in Lyon")
CELLO = fact("She plays the cello on Thursdays")
COFFEE = fact("She takes her coffee black")
HIKE = fact("She hikes in the Vercors every summer")


def account() -> Hits:
    """Four facts, nearest first."""
    return [(COFFEE, 0.81), (SISTER, 0.55), (CELLO, 0.31), (HIKE, 0.12)]
