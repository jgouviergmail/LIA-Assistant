"""A memory's pin protects it from forgetting, and from nothing else (ADR-405, ADR-415).

Two kinds of automated act may take a memory out of the active set without the
person: FORGETTING (a passing fact nothing recalled for its owner's count of days)
and MAINTENANCE (a correction, a retirement, a merge of near-duplicates). The pin
answers the first alone: an unpinned fact has a day to fade whatever its category, a
pinned memory has none. A directive is always pinned (ADR-415), so it never fades;
pinned or not, every memory is corrected, retired and merged like any other. No
maintenance removes a pin; a correction or a merge may give one.

This replaces the 2026-09-10 arbitration's category shield and the "user-locked"
reading of the pin (ADR-235, ADR-236 amendment of 2026-10-05).
"""

from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.domains.memories import protection
from src.domains.memories.forgetting import fades_at
from src.domains.memories.models import Memory, MemoryCategory
from src.domains.memories.service import MemoryService

pytestmark = pytest.mark.unit

_OLD = datetime.now(UTC) - timedelta(days=400)
_CATEGORIES = [member.value for member in MemoryCategory]
_DAYS = 180


def _memory(category: str, *, pinned: bool = False) -> Memory:
    """A memory nothing recalled for longer than its owner's count of days."""
    return Memory(
        id=uuid4(),
        user_id=uuid4(),
        category=category,
        pinned=pinned,
        importance=0.0,
        created_at=_OLD,
        last_accessed_at=None,
        usage_count=0,
        invalidated_at=None,
        content="Answer me in French",
        emotional_weight=0,
        trigger_topic="",
        usage_nuance="",
    )


def _service(monkeypatch: pytest.MonkeyPatch) -> MemoryService:
    service = MemoryService(MagicMock())
    monkeypatch.setattr(service, "repo", MagicMock())
    service.repo.update = AsyncMock(side_effect=lambda memory: memory)
    return service


class TestThePinIsDeclaredOnce:
    def test_the_policy_declares_who_gives_a_pin_and_no_lock(self) -> None:
        """The pin at birth and after a correction, and who is a directive (ADR-415).

        Maintenance still reaches every memory: nothing here keeps an automated
        correction, retirement or merge off a pinned row or a directive.
        """
        assert protection.__all__ == [
            "FACT_CATEGORIES",
            "PINNED_AT_CREATION",
            "is_directive",
            "pin_after_correction",
            "pin_at_birth",
            "pin_for",
            "stated_lasting",
        ]
        assert not hasattr(protection, "automated_edit_refusal")


class TestForgettingReadsThePinAlone:
    @pytest.mark.parametrize("category", protection.FACT_CATEGORIES)
    def test_an_unpinned_fact_has_a_day_to_fade_whatever_its_category(self, category: str) -> None:
        when = fades_at(_memory(category), _DAYS)

        assert when == _OLD + timedelta(days=_DAYS)
        assert when < datetime.now(UTC)

    @pytest.mark.parametrize("category", _CATEGORIES)
    def test_a_pinned_memory_has_none(self, category: str) -> None:
        assert fades_at(_memory(category, pinned=True), _DAYS) is None


class TestMaintenanceReachesEveryMemory:
    @pytest.mark.parametrize(
        ("category", "pinned"),
        [("procedural", True), ("procedural", False), ("personal", True)],
    )
    async def test_a_pinned_memory_or_a_directive_is_retired(
        self, monkeypatch: pytest.MonkeyPatch, category: str, pinned: bool
    ) -> None:
        service = _service(monkeypatch)
        memory = _memory(category, pinned=pinned)

        await service.invalidate_memory(memory)

        assert memory.invalidated_at is not None
        service.repo.update.assert_awaited_once_with(memory)

    async def test_a_pinned_directive_is_corrected_and_its_successor_keeps_the_pin(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        service = _service(monkeypatch)
        successor = _memory("procedural", pinned=True)
        create = AsyncMock(return_value=successor)
        monkeypatch.setattr(service, "create_memory", create)
        memory = _memory("procedural", pinned=True)

        result = await service.supersede_with_update(memory, content="Answer me in English")

        assert result is successor
        assert create.await_args is not None and create.await_args.kwargs["pinned"] is True
        assert memory.superseded_by_id == successor.id
        assert memory.invalidated_at is not None


class TestTheExtractorReadsNoPin:
    """Structural: the extraction decides what to update or retire, never by a pin."""

    def test_the_extractor_reads_no_pin(self) -> None:
        source = Path(__file__).resolve().parents[4] / (
            "src/domains/agents/services/memory_extractor.py"
        )
        tree = ast.parse(source.read_text(encoding="utf-8"))
        reads = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and node.attr == "pinned"
        ]
        calls = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Name) and node.id == "automated_edit_refusal"
        ]

        assert reads == [] and calls == []
