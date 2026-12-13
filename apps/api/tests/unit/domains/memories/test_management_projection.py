"""The displayed management projection preserves explicit values and private storage boundaries."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from src.domains.memories.models import MEMORY_EMBEDDING_DIMENSIONS, Memory
from src.domains.memories.router import _memory_to_response

pytestmark = pytest.mark.unit

_DAYS = 180


def _memory(*, category: str, pinned: bool, importance: float = 0.7) -> Memory:
    now = datetime.now(UTC)
    return Memory(
        id=uuid4(),
        user_id=uuid4(),
        content="A deliberate user fact",
        category=category,
        importance=importance,
        pinned=pinned,
        emotional_weight=0,
        usage_count=0,
        trigger_topic="",
        usage_nuance="",
        embedding=[0.1] * MEMORY_EMBEDDING_DIMENSIONS,
        context_biometric={"private": "value"},
        created_at=now,
        updated_at=now,
    )


@pytest.mark.parametrize("importance", [0.0, 0.7])
def test_management_projection_preserves_zero_importance_without_read_side_effects(
    importance: float,
) -> None:
    memory = _memory(category="procedural", pinned=False, importance=importance)

    projection = _memory_to_response(memory, _DAYS)

    assert projection.importance == importance
    # A directive never fades, whatever the pin its row holds (ADR-415).
    assert projection.fades_at is None
    assert "embedding" not in projection.model_dump()
    assert projection.context_biometric is None
    assert memory.usage_count == 0 and memory.last_accessed_at is None


def test_a_passing_fact_is_shown_the_day_it_fades_by_its_owner_s_count() -> None:
    memory = _memory(category="event", pinned=False)

    assert _memory_to_response(memory, _DAYS).fades_at == memory.created_at + timedelta(days=_DAYS)
    assert _memory_to_response(memory, 30).fades_at == memory.created_at + timedelta(days=30)


def test_a_lasting_fact_is_shown_no_day() -> None:
    assert _memory_to_response(_memory(category="event", pinned=True), _DAYS).fades_at is None
