"""A whole session of a lived-in account, its act included (spec 2026-12-22, « The session »).

``test_door_flow.py`` proves the door over a stubbed graph, ``test_session_pg.py`` the session
over a stubbed door. Here both are the real ones, and so is all an act goes through: the tool
that proposes it, the question kept, the holder's answer read by the turn's own builder, the
executor, the effect's ledger. Two things are played: the holder's model, which follows a
script, and LIA's graph, which calls the tool the words would have chosen.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
import pytest_asyncio
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool
from langgraph.store.memory import InMemoryStore
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import RESIDENT_MIND_LLM_TYPE
from src.core.conversation_target import ConversationRef
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.agents.api.schemas import ChatStreamChunk
from src.domains.agents.application.reminder_create_schemas import ReminderCreateRequest
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.effects.models import AgentEffect, EffectSource, EffectStatus
from src.domains.agents.services.draft_executor import execute_draft_if_confirmed
from src.domains.agents.services.orchestration.approval_decision import build_structured_decision
from src.domains.agents.tools import react_runner
from src.domains.agents.tools.application_reminder_tools import create_lia_reminder_tool
from src.domains.reminders.models import Reminder
from src.domains.resident.models import Resident, ResidentSession
from src.domains.resident.repository import ResidentRepository
from src.domains.resident.session import run_session
from src.domains.resident.vocabulary import SessionEnd
from src.infrastructure.resident.assistant_gateway import configure_resident_gateway
from tests.helpers.resident_mind import call, script
from tests.helpers.resident_turns import (
    answer_given,
    card_asked,
    commit_holder,
    door_over,
    question_store,
)
from tests.helpers.runtime_context import make_tool_runtime
from tests.helpers.scripted_model import ScriptedChatModel
from tests.integration.application_runtime_context import installed_runtime_context

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio,
    pytest.mark.usefixtures("agent_registry"),
]

_TO_REMEMBER = "Arroser le jardin"


@dataclass
class _Lia:
    """LIA's graph as these turns need it: it proposes a reminder, then runs what was decided."""

    engine: AsyncEngine
    proposed: dict[str, Any] = field(default_factory=dict)
    runs: list[str] = field(default_factory=list)

    async def body(self, *args: Any, **kwargs: Any) -> AsyncGenerator[ChatStreamChunk]:
        target: ConversationRef = kwargs["target"]
        run_id: str = kwargs["run_id"]
        self.runs.append(run_id)
        turn = LiaRuntimeContext.for_conversation(
            target=target, language="fr", deps=object(), side_channel_queue=asyncio.Queue()
        )
        with installed_runtime_context(turn):
            if kwargs.get("hitl_decision") is None:
                left = await self._propose(args[0], target, run_id, turn)
            else:
                left = await self._decided(kwargs["hitl_decision"], target, run_id)
        for chunk in left:
            yield chunk

    async def _propose(
        self, words: str, target: ConversationRef, run_id: str, turn: LiaRuntimeContext
    ) -> tuple[ChatStreamChunk, ...]:
        tool: object = create_lia_reminder_tool
        assert isinstance(tool, StructuredTool) and tool.coroutine is not None
        proposal = await tool.coroutine(
            configuration=ReminderCreateRequest(
                content=_TO_REMEMBER,
                original_message=words,
                trigger_at=datetime.now(UTC) + timedelta(days=1),
            ),
            runtime=make_tool_runtime(context=turn, store=InMemoryStore()),
        )
        assert proposal.success and proposal.metadata["requires_confirmation"], proposal
        (item,) = proposal.registry_updates.values()
        self.proposed = {
            "draft_id": item.id,
            "draft_type": "application_action",
            "draft_content": item.payload["content"],
        }
        return await card_asked(
            target,
            run_id,
            {
                "type": "draft_critique",
                **self.proposed,
                "tool_name": "create_lia_reminder_tool",
            },
            question_id="q-1",
            question=f"Créer le rappel « {_TO_REMEMBER} » ?",
        )

    async def _decided(
        self, decision: dict[str, Any], target: ConversationRef, run_id: str
    ) -> tuple[ChatStreamChunk, ...]:
        answered = await build_structured_decision(decision, target.runtime_id, run_id)
        await (await question_store()).clear_interrupt(str(target.runtime_id))
        done = await execute_draft_if_confirmed(
            {**self.proposed, **answered},
            {"configurable": {"thread_id": str(target.runtime_id)}},
            run_id,
            "fr",
        )
        assert done is not None and done.success, done
        told = "C'est noté." if done.action == "confirm" else "Je laisse tomber."
        return await answer_given(self.engine, target, run_id, told)


@dataclass
class _Life:
    engine: AsyncEngine
    user_id: UUID
    lia: _Lia
    patch: pytest.MonkeyPatch
    model: ScriptedChatModel = field(default_factory=lambda: script())

    async def live(self, *replies: AIMessage) -> SessionEnd:
        self.model = script(*replies, llm_type=RESIDENT_MIND_LLM_TYPE)
        self.patch.setattr(react_runner, "get_llm", lambda _: self.model)
        async with AsyncSession(self.engine, expire_on_commit=False) as db:
            now = datetime.now(UTC)
            (claim,) = await ResidentRepository(db).claim_due(now, WORKER_BOOT_ID, 1)
            await db.commit()
        return await run_session(claim)

    async def rows(self, table: Any) -> list[Any]:
        async with AsyncSession(self.engine, expire_on_commit=False) as db:
            found = await db.scalars(select(table).where(table.user_id == self.user_id))
            return list(found)

    @property
    def read(self) -> list[str]:
        """What the holder read of its last reply's gesture, call after call."""
        return [sent[-1].text for sent in self.model.sent[1:]]


@pytest_asyncio.fixture
async def life(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[_Life]:
    monkeypatch.setattr(settings, "resident_enabled", True)
    monkeypatch.setattr(settings, "application_tools_enabled", True)
    holder = await commit_holder(async_engine, committed_user_ids)
    lia = _Lia(async_engine)
    door = door_over(lia.body, engine=async_engine, monkeypatch=monkeypatch)
    async with AsyncSession(async_engine) as db:
        await ResidentRepository(db).ensure(holder, now=datetime.now(UTC) - timedelta(hours=1))
        await db.execute(
            update(Resident)
            .where(Resident.user_id == holder)
            .values(enabled=True, next_wake_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await db.commit()
    previous = configure_resident_gateway(door)
    try:
        yield _Life(async_engine, holder, lia, monkeypatch)
    finally:
        configure_resident_gateway(previous)


async def test_what_it_confirms_is_done_and_filed_as_its_own_confirmation(life: _Life) -> None:
    ending = await life.live(
        call("say", text="Rappelle-moi d'arroser le jardin demain"),
        call("answer_card", action="confirm"),
        call("rest", seconds=600, line="le rappel est posé"),
    )

    assert ending is SessionEnd.RESTED
    # It read the card before it answered, then what became of its answer.
    asked, answered = life.read
    assert f"Créer le rappel « {_TO_REMEMBER} » ?" in asked and "confirm" in asked
    assert "C'est noté." in answered
    # The act is done, once, for its account.
    (reminder,) = await life.rows(Reminder)
    assert reminder.content == _TO_REMEMBER
    # And filed as what it is: a model's confirmation of the card it was shown.
    (effect,) = await life.rows(AgentEffect)
    assert (effect.approval_kind, effect.approval_ref) == (
        "resident_confirmation",
        life.lia.proposed["draft_id"],
    )
    assert (effect.status, effect.source) == (EffectStatus.SUCCEEDED, EffectSource.USER)
    # One run asked and resumed: the act belongs to the turn its holder started.
    assert life.lia.runs == [effect.run_id, effect.run_id]
    (session,) = await life.rows(ResidentSession)
    assert (session.steps, session.turns, session.cards) == (3, 2, 1)


async def test_what_it_refuses_is_not_done(life: _Life) -> None:
    ending = await life.live(
        call("say", text="Rappelle-moi d'arroser le jardin demain"),
        call("answer_card", action="cancel"),
        call("rest", seconds=600),
    )

    assert ending is SessionEnd.RESTED
    assert "Je laisse tomber." in life.read[1]
    assert await life.rows(Reminder) == [] and await life.rows(AgentEffect) == []
    (session,) = await life.rows(ResidentSession)
    # A refusal is an answer to a card like another.
    assert (session.turns, session.cards) == (2, 1)
