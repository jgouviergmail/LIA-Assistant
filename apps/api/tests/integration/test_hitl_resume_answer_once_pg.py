"""C15 (ReAct audit 2026-12-12): a HITL resume adds the person's answer once, on PostgreSQL.

``Command(resume=..., update={"messages": [answer]})`` with ``durability="async"`` is how
the orchestration resumes a clarification, a disambiguation or a tool's confirmation;
LangGraph 1.2.16 fixed that update being applied twice. The real instrumented saver, the
real runtime identity and an admitted execution: the thread holds the answer once. Measured
on the pinned 1.2.14: the same holds with an answer WITHOUT an id — the double application
does not reach this shape; the id keeps it so whatever the version.
"""

from __future__ import annotations

from typing import Annotated, TypedDict
from uuid import UUID

import pytest
from langchain_core.messages import AnyMessage, HumanMessage
from langgraph.graph import START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy.ext.asyncio import AsyncEngine

from src.domains.agents.services.orchestration.person_message import person_message
from src.domains.conversations.instrumented_checkpointer import InstrumentedAsyncPostgresSaver
from src.domains.conversations.runtime_identity import checkpoint_config
from tests.fixtures.persisted_runtimes import admitted_runtime, persist_runtime_targets

pytestmark = pytest.mark.integration


class _State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


def _ask(state: _State) -> dict[str, object]:
    interrupt({"question": "Which one?"})
    return {}


async def test_a_resume_carrying_the_person_s_answer_adds_it_once(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], test_database_url: str
) -> None:
    psycopg_url = test_database_url.replace("postgresql+asyncpg://", "postgresql://")
    pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
        psycopg_url,
        min_size=1,
        max_size=2,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=False,
    )
    await pool.open(wait=True, timeout=30)
    saver = InstrumentedAsyncPostgresSaver(conn=pool)
    [target] = await persist_runtime_targets(async_engine, committed_user_ids, count=1)
    builder = StateGraph(_State)
    builder.add_node("ask", _ask)
    builder.add_edge(START, "ask")
    graph = builder.compile(checkpointer=saver)
    try:
        await saver.setup()
        # Each run takes its execution identity from its own admission, as a turn does.
        async with admitted_runtime(async_engine, target):
            await graph.ainvoke(
                {"messages": [HumanMessage(content="Book a table", id="q1")]},
                checkpoint_config(target),
                durability="async",
            )
        async with admitted_runtime(async_engine, target):
            await graph.ainvoke(
                Command(
                    resume={"decision": "APPROVE"},
                    update={"messages": [person_message("The first")]},
                ),
                checkpoint_config(target),
                durability="async",
            )
        stored = await saver.aget_tuple(checkpoint_config(target))
        assert stored is not None
        messages = stored.checkpoint["channel_values"]["messages"]
        assert [message.content for message in messages] == ["Book a table", "The first"]
    finally:
        await saver.adelete_thread(str(target.runtime_id))
        await pool.close()
