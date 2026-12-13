"""Every rule the person dictated is read at every turn (ADR-415).

A directive used to reach a turn only when it resembled the message: most were never
read. The profile now carries every active one, whatever the message, while the
semantic search keeps choosing among FACTS alone. A directive is its text: it carries
no emotional label, drives no emotional state and is never counted as a recalled
memory. A lookup answers its question and reads no standing directive; a set of
directives past its budget falls back to the search, and says so.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import ExitStack, asynccontextmanager
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.agents.middleware import memory_injection
from src.domains.memories.emotional_state import EmotionalState
from src.domains.memories.models import Memory
from src.domains.memories.protection import FACT_CATEGORIES
from src.domains.memories.repository import MemoryRepository

pytestmark = pytest.mark.unit

OWNER = uuid4()
_VECTOR = [0.1] * 4

type Hits = list[tuple[Memory, float]]


def _memory(
    content: str,
    category: str = "preference",
    *,
    emotional_weight: int = 0,
    usage_nuance: str = "",
) -> Memory:
    return Memory(
        id=uuid4(),
        user_id=OWNER,
        category=category,
        pinned=True,
        importance=0.9,
        created_at=datetime(2026, 1, 15, tzinfo=UTC),
        last_accessed_at=None,
        usage_count=0,
        invalidated_at=None,
        content=content,
        emotional_weight=emotional_weight,
        trigger_topic="",
        usage_nuance=usage_nuance,
    )


COFFEE = _memory("I take my coffee black")
SHORT = _memory("Answer me in short sentences", "procedural")
INFORMAL = _memory(
    "Speak to me informally",
    "procedural",
    emotional_weight=-8,
    usage_nuance="A hint the extraction once wrote",
)


class _Stage:
    """The database, the consent and the reads, stubbed; what each was asked is kept."""

    def __init__(
        self,
        semantic: Hits,
        directives: Sequence[Memory],
        *,
        recent: Sequence[Memory] = (),
    ) -> None:
        self.search = AsyncMock(return_value=list(semantic))
        # What the repository answers: the rows, their exact count and total size.
        self.directives = AsyncMock(
            return_value=(
                list(directives),
                len(directives),
                sum(len(directive.content) for directive in directives),
            )
        )
        self.recent = AsyncMock(return_value=list(recent))
        self.lookup = AsyncMock(return_value=[])
        self.track = AsyncMock()

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        yield AsyncMock(spec=AsyncSession)

    @asynccontextmanager
    async def staged(self) -> AsyncIterator[None]:
        with ExitStack() as stack:
            for target, replacement in (
                ("src.infrastructure.database.session.get_db_context", self._session),
                (
                    "src.domains.users.extraction_consent.snapshot_extraction_consent",
                    AsyncMock(return_value=1),
                ),
                ("src.domains.memories.search.search_memories", self.lookup),
                ("src.domains.memories.search.embed_lookup", AsyncMock(return_value=_VECTOR)),
            ):
                stack.enter_context(patch(target, replacement))
            for name, double in (
                ("search_by_relevance", self.search),
                ("read_directives", self.directives),
                ("get_recent_for_user", self.recent),
            ):
                stack.enter_context(patch.object(MemoryRepository, name, double))
            stack.enter_context(patch.object(memory_injection, "track_memory_usage", self.track))
            yield

    async def build(
        self,
        *,
        vector: list[float] | None = _VECTOR,
        subjects: Sequence[str] = (),
    ) -> tuple[str | None, EmotionalState]:
        async with self.staged():
            profile, state, _debug = await memory_injection.build_psychological_profile(
                str(OWNER), "What is on my agenda on Friday?", vector, subjects=subjects
            )
        return profile, state


async def test_every_directive_is_in_the_profile_whatever_the_message() -> None:
    stage = _Stage([(COFFEE, 0.72)], [SHORT, INFORMAL])

    profile, _state = await stage.build()

    assert profile is not None
    assert "Answer me in short sentences" in profile and "Speak to me informally" in profile
    assert "coffee black" in profile


async def test_the_search_then_chooses_among_facts_alone() -> None:
    stage = _Stage([(COFFEE, 0.72)], [SHORT])

    await stage.build(subjects=("my brother",))

    assert stage.search.await_args.kwargs["categories"] == FACT_CATEGORIES
    assert stage.lookup.await_args.kwargs["categories"] == FACT_CATEGORIES


async def test_the_recency_fallback_serves_facts_alone_too() -> None:
    stage = _Stage([], [SHORT], recent=[COFFEE])

    profile, _state = await stage.build(vector=None)

    assert stage.recent.await_args.kwargs["categories"] == FACT_CATEGORIES
    assert profile is not None and profile.count("Answer me in short sentences") == 1


async def test_directives_alone_make_a_profile() -> None:
    stage = _Stage([], [SHORT])

    profile, state = await stage.build()

    assert profile is not None and "Answer me in short sentences" in profile
    assert state is EmotionalState.NEUTRAL


async def test_a_directive_is_its_text_with_the_day_it_was_given() -> None:
    stage = _Stage([], [INFORMAL])

    profile, _state = await stage.build()

    assert profile is not None
    assert "- Speak to me informally (2026-01-15)" in profile.splitlines()
    assert "hint the extraction once wrote" not in profile
    assert "[TRAUMA/DOULEUR]" not in profile and "OBLIGATION" not in profile


async def test_a_directive_drives_no_emotional_state_and_is_never_counted_as_recalled() -> None:
    stage = _Stage([(COFFEE, 0.9)], [INFORMAL])

    _profile, state = await stage.build()

    assert state is EmotionalState.NEUTRAL
    counted = [memory for memory, _score in stage.track.await_args.args[1]]
    assert counted == [COFFEE]


async def test_a_set_past_its_budget_falls_back_to_the_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "memory_directives_max_chars", 30)
    stage = _Stage([(COFFEE, 0.72), (SHORT, 0.71)], [SHORT, INFORMAL])

    profile, _state = await stage.build()

    assert stage.search.await_args.kwargs["categories"] is None
    assert profile is not None
    assert "Answer me in short sentences" in profile
    assert "Speak to me informally" not in profile


async def test_a_lookup_reads_no_standing_directive() -> None:
    stage = _Stage([(COFFEE, 0.8)], [SHORT])

    async with stage.staged():
        profile, _state, _debug = await memory_injection.build_profile_for_lookup(
            str(OWNER), "what do I drink"
        )

    stage.directives.assert_not_awaited()
    assert stage.search.await_args.kwargs["categories"] is None
    assert profile is not None and "Answer me in short sentences" not in profile
