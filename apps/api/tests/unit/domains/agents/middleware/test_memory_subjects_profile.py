"""The memories about the people a turn designates reach the profile (2026-12-07).

A long message about something else rarely comes close to what is remembered of
the people it names. The lookup that resolved who « my brother » is found his
memories, then dropped them before the answer, which went on without them. Each
designated person's memories now join the profile the model reads.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import ExitStack, asynccontextmanager
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.agents.middleware import memory_injection
from src.domains.memories.models import Memory
from src.domains.memories.repository import MemoryRepository

pytestmark = pytest.mark.unit

OWNER = uuid4()
_VECTOR = [0.1] * 4

type Hits = list[tuple[Memory, float]]


def _memory(content: str, category: str = "preference") -> Memory:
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
        emotional_weight=0,
        trigger_topic="",
    )


COFFEE = _memory("I take my coffee black")
BIRTH = _memory("My brother Jean was born on 3 March 1979", category="event")


class _Stage:
    """The database, the consent and both searches, stubbed; the order is recorded."""

    def __init__(
        self,
        semantic: Hits,
        found: Mapping[str, Hits | Exception],
        *,
        consent: int | None = 1,
    ) -> None:
        self.semantic = semantic
        self.found = found
        self.consent = consent
        self.events: list[str] = []
        self.lookups: list[tuple[UUID, str, int, float]] = []
        self.track = AsyncMock()

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        self.events.append("session")
        yield AsyncMock(spec=AsyncSession)
        self.events.append("session closed")

    async def _search_memories(
        self,
        user_id: UUID,
        query: str,
        *,
        limit: int,
        min_score: float,
        categories: Sequence[str] | None = None,
    ) -> Hits:
        self.events.append(f"lookup {query}")
        self.lookups.append((user_id, query, limit, min_score))
        result = self.found.get(query, [])
        if isinstance(result, Exception):
            raise result
        return result

    async def build(self, subjects: Sequence[str]) -> str | None:
        with ExitStack() as stack:
            for target, replacement in (
                ("src.infrastructure.database.session.get_db_context", self._session),
                (
                    "src.domains.users.extraction_consent.snapshot_extraction_consent",
                    AsyncMock(return_value=self.consent),
                ),
                ("src.domains.memories.search.search_memories", self._search_memories),
            ):
                stack.enter_context(patch(target, replacement))
            stack.enter_context(
                patch.object(
                    MemoryRepository,
                    "search_by_relevance",
                    AsyncMock(return_value=list(self.semantic)),
                )
            )
            # No directive stands in these scenarios (ADR-415): rows, count, size.
            stack.enter_context(
                patch.object(
                    MemoryRepository, "read_directives", AsyncMock(return_value=([], 0, 0))
                )
            )
            stack.enter_context(patch.object(memory_injection, "track_memory_usage", self.track))
            profile, _state, _debug = await memory_injection.build_psychological_profile(
                str(OWNER), "Plan a dinner with my brother on Friday", _VECTOR, subjects=subjects
            )
        return profile


async def test_the_memories_found_for_a_designated_person_join_the_profile() -> None:
    stage = _Stage([(COFFEE, 0.72)], {"my brother": [(BIRTH, 0.81)]})

    profile = await stage.build(("my brother",))

    assert profile is not None
    assert "3 March 1979" in profile and "coffee black" in profile
    tracked = [memory for memory, _ in stage.track.await_args.args[1]]
    assert BIRTH in tracked, "a memory shown is a memory used"


async def test_each_subject_goes_through_the_lookup_door_under_the_profile_bounds() -> None:
    """No cap of its own: the floor decides what is about the person, the setting
    ``MEMORY_MAX_RESULTS`` bounds every memory search alike."""
    stage = _Stage([(COFFEE, 0.72)], {})

    await stage.build(("my brother", "Jean"))

    bounds = (settings.memory_max_results, settings.memory_min_search_score)
    assert sorted(stage.lookups) == sorted(
        [(OWNER, "my brother", *bounds), (OWNER, "Jean", *bounds)]
    )


async def test_a_memory_found_both_ways_is_shown_once() -> None:
    stage = _Stage([(BIRTH, 0.71)], {"my brother": [(BIRTH, 0.83)], "Jean": [(BIRTH, 0.8)]})

    profile = await stage.build(("my brother", "Jean"))

    assert profile is not None and profile.count("3 March 1979") == 1


async def test_the_lookups_run_once_the_profile_session_is_closed() -> None:
    """ADR-304: a lookup embeds its subject, a network call no session may span."""
    stage = _Stage([(COFFEE, 0.72)], {"my brother": [(BIRTH, 0.81)]})

    await stage.build(("my brother",))

    assert stage.events == ["session", "session closed", "lookup my brother"]


async def test_withdrawn_memory_consent_looks_nobody_up() -> None:
    stage = _Stage([(COFFEE, 0.72)], {"my brother": [(BIRTH, 0.81)]}, consent=None)

    assert await stage.build(("my brother",)) is None
    assert stage.lookups == []


async def test_a_lookup_that_fails_keeps_the_rest_of_the_profile() -> None:
    stage = _Stage([(COFFEE, 0.72)], {"my brother": RuntimeError("provider down")})

    profile = await stage.build(("my brother",))

    assert profile is not None and "coffee black" in profile


async def test_a_person_known_only_through_the_lookup_still_gets_a_profile() -> None:
    stage = _Stage([], {"my brother": [(BIRTH, 0.81)]})

    profile = await stage.build(("my brother",))

    assert profile is not None and "3 March 1979" in profile


async def test_without_a_designated_person_nothing_is_looked_up() -> None:
    stage = _Stage([(COFFEE, 0.72)], {"my brother": [(BIRTH, 0.81)]})

    profile = await stage.build(())

    assert stage.lookups == []
    assert profile is not None and "3 March 1979" not in profile
