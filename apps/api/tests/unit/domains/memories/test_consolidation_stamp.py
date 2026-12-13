"""An edit the comparison reads marks the memory to compare again (ADR-405).

The daily consolidation compares a memory with its near-duplicates once, then stamps
it (``consolidation_checked_at``). What it compared is the content's vector, the
category and the emotional weight: an edit of one of them turns the memory into
another candidate, so the stamp is cleared and the next run compares it again. An
edit of what the comparison never reads keeps the stamp.
"""

from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.memories.models import Memory
from src.domains.memories.service import MemoryService

pytestmark = pytest.mark.unit


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> MemoryService:
    result = MemoryService(MagicMock(spec=AsyncSession))
    monkeypatch.setattr(result.repo, "update", AsyncMock(side_effect=lambda memory: memory))
    return result


def _no_embedding() -> AbstractContextManager[AsyncMock]:
    return patch(
        "src.domains.memories.service._generate_dual_embeddings",
        new=AsyncMock(return_value=(None, None)),
    )


def _checked(stamped_at: datetime) -> Memory:
    return Memory(
        id=uuid4(),
        user_id=uuid4(),
        content="I live in Paris",
        category="personal",
        emotional_weight=0,
        trigger_topic="home",
        usage_nuance="",
        importance=0.7,
        pinned=True,
        consolidation_checked_at=stamped_at,
    )


_Edit = Callable[[MemoryService, Memory], Awaitable[Memory]]


@pytest.mark.parametrize(
    "edit",
    [
        lambda service, memory: service.update_memory(memory, content="I live in Lyon"),
        lambda service, memory: service.update_memory(memory, category="event"),
        lambda service, memory: service.update_memory(memory, emotional_weight=4),
    ],
    ids=["content", "category", "emotional_weight"],
)
async def test_an_edit_marks_the_memory_to_compare_again(
    service: MemoryService, edit: _Edit
) -> None:
    memory = _checked(datetime.now(UTC))

    with _no_embedding():
        await edit(service, memory)

    assert memory.consolidation_checked_at is None


async def test_an_edit_the_comparison_never_reads_keeps_the_stamp(
    service: MemoryService,
) -> None:
    stamped_at = datetime.now(UTC)
    memory = _checked(stamped_at)

    with _no_embedding():
        await service.update_memory(
            memory, trigger_topic="lodging", usage_nuance="Use it lightly", importance=0.2
        )

    assert memory.consolidation_checked_at == stamped_at


async def test_restating_the_same_values_keeps_the_stamp(service: MemoryService) -> None:
    stamped_at = datetime.now(UTC)
    memory = _checked(stamped_at)

    with _no_embedding():
        await service.update_memory(
            memory, content="I live in Paris", category="personal", emotional_weight=0
        )

    assert memory.consolidation_checked_at == stamped_at
