"""The directives a person dictated are read whole, or said not to fit (ADR-415).

One door answers « the person's rules » for the chat's profile, the extraction and the
memory screen. Nothing is silently cut: a set whose texts pass the budget together is
not read whole, and its exact count and size are reported.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import MEMORY_CONTENT_MIN_CHARS
from src.domains.agents.services.memory_extraction_context import (
    format_existing_memories_with_ids,
)
from src.domains.memories import directives
from src.domains.memories.directives import (
    read_standing_directives,
    with_standing_directives,
)
from src.domains.memories.models import Memory
from src.domains.memories.repository import MemoryRepository

pytestmark = pytest.mark.unit

OWNER = uuid4()


def _memory(content: str, category: str = "procedural") -> Memory:
    return Memory(
        id=uuid4(),
        user_id=OWNER,
        category=category,
        pinned=True,
        importance=0.8,
        created_at=datetime(2026, 1, 15, tzinfo=UTC),
        content=content,
        emotional_weight=0,
        trigger_topic="",
        usage_nuance="",
    )


SHORT = _memory("Answer me in short sentences")
INFORMAL = _memory("Speak to me informally")
COFFEE = _memory("I take my coffee black", "preference")


def _read(rows: list[Memory], count: int, total_chars: int) -> AsyncMock:
    return AsyncMock(return_value=(rows, count, total_chars))


class TestReadingThemWhole:
    async def test_a_set_that_fits_is_read_whole(self) -> None:
        read = _read([SHORT, INFORMAL], 2, 50)
        with patch.object(MemoryRepository, "read_directives", read):
            standing = await read_standing_directives(AsyncMock(), OWNER)

        assert standing.read_whole is True
        assert standing.rows == (SHORT, INFORMAL)
        assert (standing.count, standing.total_chars) == (2, 50)
        assert standing.max_chars == settings.memory_directives_max_chars

    async def test_the_read_is_bounded_by_what_could_fit(self) -> None:
        read = _read([], 0, 0)
        with patch.object(MemoryRepository, "read_directives", read):
            await read_standing_directives(AsyncMock(), OWNER)

        most = settings.memory_directives_max_chars // MEMORY_CONTENT_MIN_CHARS + 1
        assert read.await_args.kwargs == {"limit": most}

    async def test_a_set_past_its_budget_is_not_read_whole_and_says_its_size(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "memory_directives_max_chars", 30)
        with patch.object(MemoryRepository, "read_directives", _read([SHORT, INFORMAL], 2, 50)):
            standing = await read_standing_directives(AsyncMock(), OWNER)

        assert standing.read_whole is False
        assert standing.rows == ()
        assert (standing.count, standing.total_chars, standing.max_chars) == (2, 50, 30)

    async def test_a_page_the_bound_cut_is_never_taken_for_the_whole_set(self) -> None:
        # Fewer rows than directives: the budget arithmetic alone would call it whole.
        with patch.object(MemoryRepository, "read_directives", _read([SHORT], 2, 50)):
            standing = await read_standing_directives(AsyncMock(), OWNER)

        assert standing.read_whole is False and standing.rows == ()

    async def test_an_account_with_no_directive_reads_an_empty_whole(self) -> None:
        with patch.object(MemoryRepository, "read_directives", _read([], 0, 0)):
            standing = await read_standing_directives(AsyncMock(), OWNER)

        assert standing.read_whole is True and standing.rows == ()


class TestWhatAnExtractionMayCorrect:
    async def _offered(
        self, found: list[tuple[Memory, float]], standing: list[Memory], *, whole: bool = True
    ) -> list[tuple[Memory, float]]:
        answer = directives.StandingDirectives(
            rows=tuple(standing) if whole else (),
            count=len(standing),
            total_chars=0,
            max_chars=1,
            read_whole=whole,
        )
        with patch.object(directives, "read_standing_directives", AsyncMock(return_value=answer)):
            return await with_standing_directives(AsyncMock(), OWNER, found)

    async def test_every_directive_is_offered_whatever_the_search_found(self) -> None:
        offered = await self._offered([(COFFEE, 0.8)], [SHORT, INFORMAL])

        assert [memory for memory, _score in offered] == [COFFEE, SHORT, INFORMAL]
        assert [score for _memory, score in offered] == [0.8, 0.0, 0.0]

    async def test_a_directive_the_search_found_is_offered_once_at_its_score(self) -> None:
        offered = await self._offered([(SHORT, 0.9)], [SHORT, INFORMAL])

        assert offered == [(SHORT, 0.9), (INFORMAL, 0.0)]

    async def test_a_set_not_read_whole_adds_nothing(self) -> None:
        offered = await self._offered([(COFFEE, 0.8)], [SHORT], whole=False)

        assert offered == [(COFFEE, 0.8)]


class TestHowTheExtractionReadsThem:
    def test_a_directive_is_listed_by_its_id_and_text_with_no_weighting(self) -> None:
        listed = format_existing_memories_with_ids([(SHORT, 0.0), (COFFEE, 0.8)])

        assert listed.splitlines() == [
            f"- [id={SHORT.id} | procedural] Answer me in short sentences",
            f"- [id={COFFEE.id} | preference | importance=0.8] I take my coffee black",
        ]
