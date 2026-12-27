"""A memory is pinned at creation unless its caller says otherwise, and maintenance
never reverses a pin (ADR-405, ADR-415).

The pin protects a memory from forgetting and from nothing else. The constructor pins
what nobody judged; the extraction passes the pin its judgement read (ADR-415). A
correction files a successor that keeps its predecessor's pin, and may only give one:
a pinned fact stays pinned through every correction, and a passing fact whose
correction says something lasting lasts.
"""

from contextlib import AbstractContextManager
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.memories.models import Memory, MemoryCategory
from src.domains.memories.service import MemoryService

pytestmark = pytest.mark.unit


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> tuple[MemoryService, AsyncMock]:
    """Use real service/model behavior without a database or paid embeddings."""
    result = MemoryService(MagicMock(spec=AsyncSession))

    async def persist(memory: Memory) -> Memory:
        memory.id = uuid4()
        return memory

    create = AsyncMock(side_effect=persist)
    monkeypatch.setattr(result.repo, "create", create)
    monkeypatch.setattr(result.repo, "update", AsyncMock(side_effect=lambda memory: memory))
    return result, create


def _no_embedding() -> AbstractContextManager[AsyncMock]:
    return patch(
        "src.domains.memories.service._generate_dual_embeddings",
        new=AsyncMock(return_value=(None, None)),
    )


@pytest.mark.parametrize("category", list(MemoryCategory))
async def test_every_category_is_pinned_at_creation(
    service: tuple[MemoryService, AsyncMock], category: MemoryCategory
) -> None:
    memory_service, create = service
    with _no_embedding():
        memory = await memory_service.create_memory(
            user_id=uuid4(), content="A durable memory", category=category.value
        )

    assert memory.pinned is True
    assert memory.category == category.value
    assert memory.char_count == len(memory.content)
    create.assert_awaited_once_with(memory)


async def test_a_creation_may_state_its_own_pin(
    service: tuple[MemoryService, AsyncMock],
) -> None:
    """The door a correction uses to carry its predecessor's pin."""
    memory_service, _create = service
    with _no_embedding():
        memory = await memory_service.create_memory(
            user_id=uuid4(), content="A fading fact", category="personal", pinned=False
        )

    assert memory.pinned is False


def _held(content: str, *, pinned: bool, category: str = MemoryCategory.PREFERENCE.value) -> Memory:
    return Memory(
        id=uuid4(),
        user_id=uuid4(),
        content=content,
        category=category,
        pinned=pinned,
        emotional_weight=0,
        trigger_topic="",
        usage_nuance="",
        importance=0.7,
    )


@pytest.mark.parametrize(
    ("pinned", "lasting", "kept"),
    [
        # Never lowered: the person may have pinned it themselves.
        (True, False, True),
        (True, None, True),
        (True, True, True),
        # Raised by what the new words say, and by nothing else.
        (False, True, True),
        (False, False, False),
        (False, None, False),
    ],
)
async def test_a_correction_never_removes_a_pin_and_a_lasting_one_gives_it(
    service: tuple[MemoryService, AsyncMock], pinned: bool, lasting: bool | None, kept: bool
) -> None:
    memory_service, _create = service
    exam = _held(
        "I am taking my driving test in December",
        pinned=pinned,
        category=MemoryCategory.EVENT.value,
    )
    with _no_embedding():
        successor = await memory_service.supersede_with_update(
            exam, content="I have had my driving licence since December", lasting=lasting
        )

    assert successor.pinned is kept
    # The trail keeps what the old row was: it is not rewritten by its successor.
    assert exam.pinned is pinned
    assert exam.superseded_by_id == successor.id


@pytest.mark.parametrize("pinned", [True, False])
async def test_a_correction_keeps_its_predecessors_pin(
    service: tuple[MemoryService, AsyncMock], pinned: bool
) -> None:
    memory_service, _create = service
    old = _held("Answer briefly", pinned=pinned)
    # Between facts: a correction that makes a directive pins it (ADR-415), which
    # test_directives_always_pinned.py holds.
    with _no_embedding():
        successor = await memory_service.supersede_with_update(
            old, category=MemoryCategory.PATTERN.value
        )

    assert successor.pinned is pinned
    assert successor.category == MemoryCategory.PATTERN.value
    assert old.pinned is pinned
    assert old.superseded_by_id == successor.id
    assert old.invalidated_at is not None


async def test_manual_edit_keeps_the_pin(
    service: tuple[MemoryService, AsyncMock],
) -> None:
    memory_service, _create = service
    with _no_embedding():
        rule = await memory_service.create_memory(
            user_id=uuid4(), content="Answer briefly", category=MemoryCategory.PROCEDURAL.value
        )
        updated = await memory_service.update_memory(rule, content="Answer in short bullet points")

    assert updated is rule
    assert updated.content == "Answer in short bullet points"
    assert updated.pinned is True
    assert updated.invalidated_at is None
