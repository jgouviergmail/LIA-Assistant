"""An extraction that keeps nothing says it ran (ADR-415, amended 2026-12-21).

It used to return in silence: « the model judged that nothing was worth keeping » and
« nothing ran at all » read the same in the logs, so a fact missing from the memory could
only be explained by its token row. The line carries counts, never what was said.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from langchain_core.messages import HumanMessage
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from src.domains.agents.services import memory_extractor
from src.domains.memories.models import Memory
from tests.helpers.runtime_context import installed_runtime_context
from tests.support.structlog_capture import fresh_module_logger

pytestmark = pytest.mark.unit

_SAID = "Il fait un temps magnifique aujourd'hui."
_MODULE = "src.domains.agents.services.memory_extractor"


@pytest.fixture(autouse=True)
def _fresh_logger() -> Iterator[None]:
    yield from fresh_module_logger(memory_extractor)


async def _logged(answer: str, offered: list[tuple[Memory, float]]) -> list[dict[str, object]]:
    """The lines one extraction logs when the model answers ``answer``."""
    owner = uuid4()

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield AsyncMock(spec=AsyncSession)

    with (
        patch("src.infrastructure.database.session.get_db_context", session),
        patch(f"{_MODULE}.is_capability_enabled", new=AsyncMock(return_value=True)),
        patch(f"{_MODULE}.snapshot_extraction_consent", new=AsyncMock(return_value=0)),
        patch(f"{_MODULE}.with_standing_directives", new=AsyncMock(return_value=offered)),
        patch(f"{_MODULE}.load_owner_identity", new=AsyncMock(return_value=None)),
        patch(f"{_MODULE}._maybe_build_health_context", new=AsyncMock(return_value="")),
        patch(f"{_MODULE}._persist_memory_tokens", new=AsyncMock()),
        patch(f"{_MODULE}.acknowledge_empty_reply", new=AsyncMock()),
        patch(f"{_MODULE}.get_llm"),
        patch(
            f"{_MODULE}.get_llm_config_for_agent",
            return_value=SimpleNamespace(model="test-model"),
        ),
        patch(
            f"{_MODULE}.invoke_with_instrumentation",
            new=AsyncMock(return_value=SimpleNamespace(text=answer)),
        ),
        installed_runtime_context(user_id=owner, memory_enabled=True, extraction_revision=0),
        capture_logs() as lines,
    ):
        applied = await memory_extractor.extract_memories_background(
            str(owner),
            [HumanMessage(content=_SAID)],
            "a-session",
            query_embedding=[],
            user_timezone=None,
        )
    assert applied == 0
    return [dict(line) for line in lines]


async def test_an_extraction_that_keeps_nothing_logs_what_it_was_offered() -> None:
    offered = [
        (Memory(id=uuid4(), content="Répondre brièvement.", category="procedural"), 1.0),
        (Memory(id=uuid4(), content="Habite à Nantes.", category="personal"), 0.8),
    ]

    lines = await _logged("[]", offered)

    (line,) = [line for line in lines if line["event"] == "memory_extraction_kept_nothing"]
    assert line["log_level"] == "info"
    assert (line["memories_offered"], line["answer_length"]) == (2, 2)
    assert line["session_id"] == "a-session"
    # Nothing that was said, held or answered reaches a line above DEBUG (ADR-317).
    blob = json.dumps(line, default=str, ensure_ascii=False)
    assert not any(words in blob for words in (_SAID, "Nantes", "brièvement"))


async def test_an_answer_that_cannot_be_read_is_told_from_an_empty_one() -> None:
    lines = await _logged("Rien à retenir ici.", [])

    (line,) = [line for line in lines if line["event"] == "memory_extraction_kept_nothing"]
    assert line["answer_length"] == len("Rien à retenir ici.")
    assert "Rien" not in json.dumps(line, default=str, ensure_ascii=False)
