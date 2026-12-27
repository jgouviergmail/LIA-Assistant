"""Actual LangChain tool node to fake model: SMS data must reach the loop's reader.

The loop is LangChain's own, holding the real SMS read tools. It stands for no loop of the
application (a sub-loop never binds an SMS tool: ``test_sub_loops_hold_no_sms_guard.py``); it
runs the tool the way a tool node does, with a real runtime and a real database.
"""

from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.store.memory import InMemoryStore

from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.sms.catalogue_manifests import SMS_AGENT_MANIFEST as SMS_AGENT_MANIFEST
from src.domains.agents.tools.sms_tools import get_sms_tool, list_sms_tool, search_sms_tool
from src.domains.sms.identity import IdentityBook
from src.domains.sms.ingestion import SmsIngestionService
from tests.integration.test_application_memory_independent_transactions import (
    committed_actor as committed_actor,
)
from tests.integration.test_sms_ingestion import authority, message
from tests.integration.test_sms_relations import sms_actor_session as sms_actor_session

pytestmark = pytest.mark.integration

# Module-level capture store: ``BaseChatModel`` is a pydantic model, so a class
# attribute would become a field. A plain module global stays out of its way.
captured_prompts: list[list[BaseMessage]] = []


class SmsCallingModel(BaseChatModel):
    """A chat model that asks for the last SMS once, then answers « ok » to what it is shown."""

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        captured_prompts.append(list(messages))
        reply = (
            AIMessage(content="ok")
            if any(isinstance(item, ToolMessage) for item in messages)
            else AIMessage(
                content="",
                tool_calls=[
                    {"id": "sms-call", "name": "list_sms_tool", "args": {"request": {"limit": 1}}}
                ],
            )
        )
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def bind_tools(self, tools: Any, **kwargs: Any) -> SmsCallingModel:
        return self

    @property
    def _llm_type(self) -> str:
        return "sms-calling-fake"


async def test_actual_sms_tool_node_supplies_literal_body_to_domain_model(
    sms_actor_session, monkeypatch
):
    db_session, test_user = sms_actor_session
    actor = await authority(db_session, test_user)
    await SmsIngestionService(db_session).ingest(
        actor, [message(sender="Alice", body="LITERAL_SMS_EVIDENCE_FOR_DOMAIN_MODEL")]
    )
    test_user.sms_preferences = {"assistant_enabled": True}
    await db_session.commit()

    @asynccontextmanager
    async def session():
        yield db_session

    async def book(_, *, cache_scope=None):
        return IdentityBook(complete=True)

    monkeypatch.setattr("src.domains.agents.tools.sms_tools.get_db_context", session)
    monkeypatch.setattr("src.domains.sms.identity_resolution.load_identity_book", book)
    context = LiaRuntimeContext(
        user_id=test_user.id,
        thread_id=str(uuid4()),
        conversation_id=str(uuid4()),
        store=InMemoryStore(),
    )
    captured_prompts.clear()
    agent = create_agent(
        model=SmsCallingModel(),
        tools=[get_sms_tool, list_sms_tool, search_sms_tool],
        system_prompt="Read the SMS the tools return.",
        store=context.store,
    )
    await agent.ainvoke(
        {"messages": [HumanMessage(content="Read the last SMS")]},
        config={"configurable": {"thread_id": context.thread_id}},
        context=context,
    )
    assert len(captured_prompts) == 2
    tool_messages = [item for item in captured_prompts[-1] if isinstance(item, ToolMessage)]
    tool_text = "\n".join(str(item.content) for item in tool_messages)
    assert "configuration_error" not in tool_text
    assert "LITERAL_SMS_EVIDENCE_FOR_DOMAIN_MODEL" in tool_text
    captured_prompts.clear()
