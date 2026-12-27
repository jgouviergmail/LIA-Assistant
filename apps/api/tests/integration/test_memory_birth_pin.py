"""What the memory extraction writes, on the real extractor and a real database (ADR-415).

- Each new memory is born with the lifetime it was judged to have: the judgement runs
  with no session open, a fact read as passing is born unpinned, a fact read as lasting
  is born pinned, and a directive is pinned without being asked about.
- A fact the judge decided nothing of is born with the lifetime the extraction stated,
  and pinned when it stated none.
- A memory is corrected whatever its pin (ADR-405): its successor carries the corrected
  text and its pin, or a new one when a passing fact came true and lasts.
- A directive is always within reach of the person's correction: the extraction can
  retire one its search did not find.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.run_authority import run_authority_scope
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.services import memory_extractor, memory_pin_judgement
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.memories.models import Memory
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import NoulAnswer
from tests.fixtures.learning_sources import Sources, source_authority
from tests.fixtures.learning_sources import sources as sources
from tests.helpers.runtime_context import installed_runtime_context

pytestmark = pytest.mark.integration

_LASTING = "I am allergic to shellfish."
_PASSING = "I am preparing a conference talk for next month."
_UNJUDGED = "My sister lives abroad."
_DIRECTIVE = "Always answer me in short sentences."
_EXAM = "I am taking my driving test in December."
_LICENCE = "I have had my driving licence since December."
_POSTPONED = "My driving test is postponed to January."
_TRIP = "I am spending a week in Porto in April."
_WEDDING = "I got married in June 2019."

#: What the judge answers; a fact it holds no answer for is one it timed out on.
_PROBABILITIES = {_LASTING: 0.95, _PASSING: 0.06, _LICENCE: 0.95, _POSTPONED: 0.06}


@dataclass
class _Extraction:
    """One run of the real extractor: what the judge was asked, and with what held."""

    applied: int = 0
    asked: list[dict[str, Any]] = field(default_factory=list)
    sessions_held_while_asking: list[int] = field(default_factory=list)
    prompt: str = ""


async def _extract(
    async_engine: AsyncEngine,
    sources: Sources,
    monkeypatch: pytest.MonkeyPatch,
    proposals: list[dict[str, Any]],
    *,
    query_embedding: list[float] | None = None,
) -> _Extraction:
    """Run the real extractor on a real database, the model and the providers stubbed.

    With no ``query_embedding`` the extractor runs no semantic search: only the
    standing directives are offered to the model.
    """
    target = sources.annex
    run = _Extraction()
    open_sessions = 0

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        nonlocal open_sessions
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            open_sessions += 1
            try:
                yield db
                await db.commit()
            finally:
                open_sessions -= 1

    async def native(**kwargs: Any) -> DecisionAttempt:
        run.asked.append(kwargs)
        run.sessions_held_while_asking.append(open_sessions)
        memory = kwargs["state"]["memory"]
        if memory not in _PROBABILITIES:
            return DecisionAttempt(outcome="timeout")
        return DecisionAttempt(
            outcome="success",
            nouls={"selection": NoulAnswer(type="noul", noul=_PROBABILITIES[memory])},
        )

    async def model(*args: object, **kwargs: Any) -> AIMessage:
        run.prompt = "\n\n".join(str(message.text) for message in kwargs["messages"])
        return AIMessage(
            content=json.dumps(proposals),
            usage_metadata={"input_tokens": 11, "output_tokens": 7, "total_tokens": 18},
        )

    async def dual_embedding(*args: object, **kwargs: object) -> tuple[None, None]:
        return None, None

    for path in (
        "src.infrastructure.database.get_db_context",
        "src.infrastructure.database.session.get_db_context",
        "src.domains.agents.services.memory_embedding_preparation.get_db_context",
        "src.domains.agents.services.memory_pin_judgement.get_db_context",
    ):
        monkeypatch.setattr(path, session)
    monkeypatch.setattr(memory_extractor, "invoke_with_instrumentation", model)
    monkeypatch.setattr(memory_extractor, "get_llm", lambda *_: FakeListChatModel(responses=[]))
    monkeypatch.setattr(memory_extractor, "is_capability_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(memory_extractor, "_maybe_build_health_context", AsyncMock(return_value=""))
    monkeypatch.setattr(memory_extractor, "_persist_memory_tokens", AsyncMock())
    monkeypatch.setattr("src.domains.memories.service._generate_dual_embeddings", dual_embedding)
    monkeypatch.setattr(memory_pin_judgement, "choose_with_jev", native)
    monkeypatch.setattr(memory_pin_judgement, "record_action", AsyncMock())
    monkeypatch.setattr(memory_pin_judgement, "count_jev_outcome", lambda *_: None)

    context = LiaRuntimeContext.for_conversation(
        target=target, extraction_revision=0, memory_enabled=True, journals_enabled=True
    )
    with run_authority_scope(source_authority(target)), installed_runtime_context(context):
        with run_authority_scope(None):
            run.applied = await memory_extractor.extract_memories_background(
                str(target.owner_id),
                [HumanMessage(content="Remember these fictional facts.")],
                str(target.runtime_id),
                conversation_id=str(target.id),
                parent_run_id=str(uuid4()),
                query_embedding=query_embedding or [],
                user_timezone=None,
            )
    return run


async def _held(async_engine: AsyncEngine, owner: UUID) -> list[Memory]:
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        return list(
            (
                await db.scalars(
                    select(Memory).where(Memory.user_id == owner).order_by(Memory.created_at)
                )
            ).all()
        )


async def _hold(
    async_engine: AsyncEngine, owner: UUID, content: str, category: str, *, pinned: bool
) -> UUID:
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        row = Memory(user_id=owner, content=content, category=category, pinned=pinned)
        db.add(row)
        await db.commit()
        return row.id


async def test_each_new_memory_is_born_with_its_judged_lifetime(
    async_engine: AsyncEngine,
    sources: Sources,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proposals = [
        {"action": "create", "content": _LASTING, "category": "sensitivity"},
        {"action": "create", "content": _PASSING, "category": "event"},
        {"action": "create", "content": _UNJUDGED, "category": "relationship"},
        {"action": "create", "content": _DIRECTIVE, "category": "procedural"},
    ]

    run = await _extract(async_engine, sources, monkeypatch, proposals)

    assert run.applied == len(proposals)
    rows = await _held(async_engine, sources.annex.owner_id)
    assert {row.content: row.pinned for row in rows} == {
        _LASTING: True,
        _PASSING: False,
        _UNJUDGED: True,
        _DIRECTIVE: True,
    }
    # The directive was never asked about, and each fact was asked about once.
    assert sorted(call["state"]["memory"] for call in run.asked) == sorted(
        [_LASTING, _PASSING, _UNJUDGED]
    )
    assert {call["usage"] for call in run.asked} == {JevUsage.MEMORY_PIN}
    # No session is held across the decision provider's call (ADR-304).
    assert run.sessions_held_while_asking == [0, 0, 0]


async def test_a_fact_nobody_judged_is_born_with_the_lifetime_the_extraction_stated(
    async_engine: AsyncEngine,
    sources: Sources,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    proposals = [
        {"action": "create", "content": _TRIP, "category": "event", "lifetime": "passing"},
        {"action": "create", "content": _WEDDING, "category": "event", "lifetime": "lasting"},
        {"action": "create", "content": _UNJUDGED, "category": "event", "lifetime": "for a while"},
        # A decided judgement wins over the statement, both ways.
        {"action": "create", "content": _LASTING, "category": "personal", "lifetime": "passing"},
        {"action": "create", "content": _PASSING, "category": "event", "lifetime": "lasting"},
        # Nobody makes a directive pass.
        {
            "action": "create",
            "content": _DIRECTIVE,
            "category": "procedural",
            "lifetime": "passing",
        },
    ]

    run = await _extract(async_engine, sources, monkeypatch, proposals)

    assert run.applied == len(proposals)
    rows = await _held(async_engine, sources.annex.owner_id)
    assert {row.content: row.pinned for row in rows} == {
        _TRIP: False,
        _WEDDING: True,
        _UNJUDGED: True,
        _LASTING: True,
        _PASSING: False,
        _DIRECTIVE: True,
    }


def _offer(async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch, held: UUID) -> None:
    """Have the dedup search, which offers a fact to the model, find the held row."""

    async def search(*_args: object, **_kwargs: object) -> list[tuple[Memory, float]]:
        return await _found(async_engine, held)

    monkeypatch.setattr(
        "src.domains.memories.repository.MemoryRepository.search_by_relevance", search
    )
    monkeypatch.setattr(
        "src.domains.memories.repository.MemoryRepository.get_relationships_for_user",
        AsyncMock(return_value=[]),
    )


@pytest.mark.parametrize(
    ("corrected", "pinned", "asked"),
    [(_LICENCE, True, [_LICENCE]), (_POSTPONED, False, [_POSTPONED])],
)
async def test_a_passing_fact_that_came_true_lasts_and_one_that_moved_still_passes(
    async_engine: AsyncEngine,
    sources: Sources,
    monkeypatch: pytest.MonkeyPatch,
    corrected: str,
    pinned: bool,
    asked: list[str],
) -> None:
    owner = sources.annex.owner_id
    held = await _hold(async_engine, owner, _EXAM, "event", pinned=False)
    _offer(async_engine, monkeypatch, held)

    run = await _extract(
        async_engine,
        sources,
        monkeypatch,
        [{"action": "update", "memory_id": str(held), "content": corrected}],
        query_embedding=[0.1],
    )

    assert run.applied == 1
    rows = {row.content: row for row in await _held(async_engine, owner)}
    assert rows[corrected].pinned is pinned
    assert rows[_EXAM].superseded_by_id == rows[corrected].id
    assert rows[_EXAM].pinned is False
    # Judged as a birth is: once, in the category it is written in, no session held.
    assert [call["state"] for call in run.asked] == [
        {"memory": fact, "category": "event"} for fact in asked
    ]
    assert run.sessions_held_while_asking == [0] * len(asked)


@pytest.mark.parametrize("pinned", [True, False])
async def test_a_memory_is_corrected_whatever_its_pin_and_its_successor_keeps_it(
    async_engine: AsyncEngine,
    sources: Sources,
    monkeypatch: pytest.MonkeyPatch,
    pinned: bool,
) -> None:
    owner = sources.annex.owner_id
    held = await _hold(async_engine, owner, "I work at a bakery.", "personal", pinned=pinned)
    _offer(async_engine, monkeypatch, held)

    run = await _extract(
        async_engine,
        sources,
        monkeypatch,
        [{"action": "update", "memory_id": str(held), "content": "I work at a library."}],
        query_embedding=[0.1],
    )

    assert run.applied == 1
    rows = {row.content: row for row in await _held(async_engine, owner)}
    assert rows["I work at a bakery."].invalidated_at is not None
    assert rows["I work at a bakery."].superseded_by_id == rows["I work at a library."].id
    assert rows["I work at a library."].pinned is pinned
    assert rows["I work at a library."].invalidated_at is None
    # Nothing is paid to read the lifetime of a memory whose pin no reading can change.
    assert len(run.asked) == (0 if pinned else 1)


async def test_a_directive_the_search_did_not_find_can_still_be_retired(
    async_engine: AsyncEngine,
    sources: Sources,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = sources.annex.owner_id
    rule = await _hold(async_engine, owner, _DIRECTIVE, "procedural", pinned=True)

    run = await _extract(
        async_engine, sources, monkeypatch, [{"action": "delete", "memory_id": str(rule)}]
    )

    # The rule was offered to the model although no search returned it.
    assert f"[id={rule} | procedural] {_DIRECTIVE}" in run.prompt
    assert run.applied == 1
    (row,) = await _held(async_engine, owner)
    assert row.invalidated_at is not None and row.superseded_by_id is None


async def _found(async_engine: AsyncEngine, memory_id: UUID) -> list[tuple[Memory, float]]:
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        row = await db.get(Memory, memory_id)
        assert row is not None
        return [(row, 0.9)]
