"""A memory is written from an answer its provider stands by (ADR-285 amendment 2026-12-22).

The extraction writes its memories as a JSON by hand: declined, or cut in the middle of one, it
parsed like any other as soon as it was whole, and became what LIA knows of the person.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.services import memory_extractor
from tests.helpers.model_answers import cut, declined, wordless
from tests.helpers.runtime_context import installed_runtime_context

pytestmark = pytest.mark.unit

_MODULE = "src.domains.agents.services.memory_extractor"
#: A deletion of a memory nobody holds: read, it is a proposal; it can write nothing here.
_PROPOSED = json.dumps([{"action": "delete", "memory_id": str(uuid4())}])


async def _proposals_read_from(reply: AIMessage) -> int:
    """How many proposals the extraction's own parse kept from ``reply``."""
    owner = uuid4()
    read: list[int] = []
    parse = memory_extractor.parse_extraction_result

    def parsed(content: str) -> Sequence[object]:
        actions = parse(content)
        read.append(len(actions))
        return actions

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield AsyncMock(spec=AsyncSession)

    with (
        patch("src.infrastructure.database.session.get_db_context", session),
        patch(f"{_MODULE}.is_capability_enabled", new=AsyncMock(return_value=True)),
        patch(f"{_MODULE}.snapshot_extraction_consent", new=AsyncMock(return_value=0)),
        patch(f"{_MODULE}.with_standing_directives", new=AsyncMock(return_value=[])),
        patch(f"{_MODULE}.load_owner_identity", new=AsyncMock(return_value=None)),
        patch(f"{_MODULE}._maybe_build_health_context", new=AsyncMock(return_value="")),
        patch(f"{_MODULE}._persist_memory_tokens", new=AsyncMock()),
        patch(f"{_MODULE}.acknowledge_empty_reply", new=AsyncMock()),
        patch(f"{_MODULE}.get_llm"),
        patch(
            f"{_MODULE}.get_llm_config_for_agent", return_value=SimpleNamespace(model="test-model")
        ),
        patch(f"{_MODULE}.parse_extraction_result", side_effect=parsed),
        patch(f"{_MODULE}.invoke_with_instrumentation", new=AsyncMock(return_value=reply)),
        installed_runtime_context(user_id=owner, memory_enabled=True, extraction_revision=0),
    ):
        await memory_extractor.extract_memories_background(
            str(owner),
            [HumanMessage(content="Bonjour.")],
            "a-session",
            query_embedding=[],
            user_timezone=None,
        )
    # The extraction parsed its answer once, whatever the provider said of it.
    (count,) = read
    return count


@pytest.mark.parametrize(
    ("reply", "read"),
    [
        (AIMessage(content=_PROPOSED), 1),
        (cut(_PROPOSED), 1),
        (cut(_PROPOSED[:-2]), 0),
        (declined(_PROPOSED), 0),
        (wordless(), 0),
    ],
    ids=["finished", "whole-at-the-edge-of-its-budget", "cut", "declined", "wordless"],
)
async def test_only_an_answer_its_provider_stands_by_teaches_a_memory(
    reply: AIMessage, read: int
) -> None:
    assert await _proposals_read_from(reply) == read
