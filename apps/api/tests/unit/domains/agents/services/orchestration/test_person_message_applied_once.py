"""The person's words are added to a turn once, however often the update carrying them is applied.

ReAct audit of 2026-12-12, C15: LangGraph 1.2.16 fixed ``Command(resume=..., update=...)``
applying its ``update`` twice — the form a HITL resume takes when the person's answer
travels with it (clarification, disambiguation, a tool's confirmation, an edit's
reformulation; a draft card's answer carries no update). The pinned version precedes the
fix; LIA's resume shape did not reproduce it, in memory or on PostgreSQL
(``tests/integration/test_hitl_resume_answer_once_pg.py``). ``add_messages`` gives a message
without an id one by MUTATING it, so the same object applied twice merges; an update
re-applied from what a saver serialized is a NEW object, and without an id of its own the
person's answer entered the thread twice. A message that carries its id from the start is
applied once, whatever the version or the saver.
"""

from __future__ import annotations

import pytest
from langchain_core.messages import BaseMessage, HumanMessage
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from src.domains.agents.models import add_messages_with_truncate
from src.domains.agents.services.orchestration.person_message import person_message
from src.domains.agents.services.orchestration.service import OrchestrationService
from src.domains.conversations.checkpointer import _CHECKPOINT_ALLOWED_MODULES

pytestmark = pytest.mark.unit


def test_every_person_message_carries_an_id_of_its_own() -> None:
    first, second = person_message("Oui"), person_message("Oui")
    assert first.id and second.id
    assert first.id != second.id


def test_an_update_read_back_twice_from_the_checkpoint_adds_the_words_once() -> None:
    serde = JsonPlusSerializer(allowed_msgpack_modules=_CHECKPOINT_ALLOWED_MODULES)
    stored = serde.dumps_typed([person_message("Je confirme")])
    thread: list[BaseMessage] = [HumanMessage(content="La question", id="q1")]
    for _ in range(2):
        thread = add_messages_with_truncate(thread, serde.loads_typed(stored))
    assert [message.content for message in thread] == ["La question", "Je confirme"]


async def test_the_resume_command_carries_the_answer_with_its_id() -> None:
    resume = {"decision": "APPROVE", "_user_message": "Oui, vas-y"}
    command = await OrchestrationService()._build_hitl_resume_command(
        None, resume, {"configurable": {}}, "run-1"
    )
    (message,) = command.update["messages"]
    assert message.content == "Oui, vas-y" and message.id
