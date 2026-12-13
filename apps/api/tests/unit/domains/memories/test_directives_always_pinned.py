"""A directive is always pinned, whatever door writes it (ADR-415).

The rules a person dictated never fade: the constructor pins one whatever it is asked,
a fact that becomes a directive takes the pin, an import never unpins one, and the one
door of the pin refuses to remove it — a refusal that is said, to the screen and to the
assistant alike.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.core.exceptions import ResourceConflictError
from src.core.i18n_draft_refusals import get_draft_refusal_message
from src.domains.agents.application import memory_pin
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.memory_pin_schemas import MemoryPinRequest
from src.domains.memories.management_commands import set_locked_memory_pin
from src.domains.memories.models import Memory
from src.domains.memories.protection import pin_for
from src.domains.memories.service import MemoryService

pytestmark = pytest.mark.unit

_LANGUAGES = ("fr", "en", "de", "es", "it", "zh-CN")


def _row(category: str, *, pinned: bool) -> Memory:
    return Memory(
        id=uuid4(),
        user_id=uuid4(),
        category=category,
        pinned=pinned,
        importance=0.7,
        created_at=datetime(2026, 1, 15, tzinfo=UTC),
        updated_at=datetime(2026, 1, 15, tzinfo=UTC),
        last_accessed_at=None,
        usage_count=0,
        invalidated_at=None,
        content="Answer me in short sentences",
        emotional_weight=0,
        trigger_topic="",
        usage_nuance="",
    )


def _service() -> MemoryService:
    async def no_vectors(content: str, topic: str) -> tuple[None, None]:
        return None, None

    service = MemoryService(MagicMock(), embedder=no_vectors)
    service.repo = MagicMock()
    service.repo.create = AsyncMock(side_effect=lambda memory: memory)
    service.repo.update = AsyncMock(side_effect=lambda memory: memory)
    return service


class TestTheRule:
    @pytest.mark.parametrize("requested", [True, False])
    def test_a_directive_holds_its_pin_whatever_is_requested(self, requested: bool) -> None:
        assert pin_for("procedural", requested) is True

    @pytest.mark.parametrize("requested", [True, False])
    def test_a_fact_holds_the_pin_it_is_given(self, requested: bool) -> None:
        assert pin_for("personal", requested) is requested


class TestEveryWriteDoor:
    async def test_the_constructor_pins_a_directive_whatever_it_is_asked(self) -> None:
        created = await _service().create_memory(
            uuid4(), "Answer me in short sentences", "procedural", pinned=False
        )

        assert created.pinned is True

    async def test_the_constructor_leaves_a_fact_the_pin_it_was_given(self) -> None:
        created = await _service().create_memory(uuid4(), "A trip in April", "event", pinned=False)

        assert created.pinned is False

    async def test_a_fact_edited_into_a_directive_takes_the_pin(self) -> None:
        row = _row("personal", pinned=False)

        await _service().update_memory(row, category="procedural")

        assert row.pinned is True

    async def test_a_fact_corrected_into_a_directive_has_a_pinned_successor(self) -> None:
        row = _row("personal", pinned=False)

        successor = await _service().supersede_with_update(row, category="procedural")

        assert successor.pinned is True


class TestTheOneDoorOfThePin:
    async def test_it_refuses_to_unpin_a_directive(self) -> None:
        row, db = _row("procedural", pinned=True), AsyncMock()

        with pytest.raises(ResourceConflictError) as refusal:
            await set_locked_memory_pin(db, row, False)

        assert refusal.value.detail["error_code"] == "DIRECTIVE_ALWAYS_PINNED"
        assert row.pinned is True
        db.flush.assert_not_awaited()

    @pytest.mark.parametrize(
        ("category", "before", "wanted"),
        [("procedural", False, True), ("personal", True, False), ("personal", False, True)],
    )
    async def test_it_writes_every_other_change(
        self, category: str, before: bool, wanted: bool
    ) -> None:
        row, db = _row(category, pinned=before), AsyncMock()

        await set_locked_memory_pin(db, row, wanted)

        assert row.pinned is wanted
        db.flush.assert_awaited_once()


class TestTheAssistantIsToldBeforeAnyCard:
    async def test_unpinning_a_directive_is_refused_at_preparation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        row = _row("procedural", pinned=True)
        monkeypatch.setattr(memory_pin, "require_application_tools", AsyncMock())
        monkeypatch.setattr(memory_pin, "load_actor", AsyncMock())
        monkeypatch.setattr(memory_pin, "get_active_owned_memory", AsyncMock(return_value=row))

        with pytest.raises(CommandRejected) as refusal:
            await memory_pin.prepare_memory_pin(
                AsyncMock(), row.user_id, MemoryPinRequest(memory_id=row.id, pinned=False)
            )

        assert refusal.value.code == "DIRECTIVE_ALWAYS_PINNED"

    @pytest.mark.parametrize("language", _LANGUAGES)
    def test_the_refusal_has_its_own_sentence_in_every_language(self, language: str) -> None:
        said = get_draft_refusal_message("DIRECTIVE_ALWAYS_PINNED", language)

        assert said != get_draft_refusal_message("EXECUTION_FAILED", language)
        assert len(said) > 20
