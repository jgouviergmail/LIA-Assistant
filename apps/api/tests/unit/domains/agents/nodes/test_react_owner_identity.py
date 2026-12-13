"""The ReAct loop is told who the person is, as the pipeline is (ADR-412).

The loop reads the person's mail, events and calls and decides on them like the planner
and the answer: the same block, under the response's own section, right after the
rendered prompt — who the person is governs how every block after it is read. It comes
from the run's context (``runtime_owner_identity``) at each model call, and never joins
the turn's blocks the setup writes to the graph state, so never a checkpoint: the phone
number is encrypted at rest in ``users``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from src.core.config import settings
from src.core.constants import DYNAMIC_CONTEXT_MARKER
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.models import MessagesState, create_initial_state
from src.domains.agents.nodes import react_context
from src.domains.agents.nodes import react_nodes as rn
from src.infrastructure.owner_identity import OwnerIdentity
from tests.helpers.owner_identity import FICTIONAL_OWNER

pytestmark = pytest.mark.unit

_PROMPT = "REACT PROMPT"
_CONTEXT = "<Memory>a remembered fact</Memory>"


def _run_knows(monkeypatch: pytest.MonkeyPatch, identity: OwnerIdentity) -> None:
    monkeypatch.setattr(react_context, "runtime_owner_identity", lambda: identity)


def test_each_call_reads_who_the_person_is_right_after_the_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _run_knows(monkeypatch, FICTIONAL_OWNER)
    stored = [_PROMPT, _CONTEXT]

    sent = react_context.with_owner_identity_block(stored)

    assert sent[0] == _PROMPT and sent[2] == _CONTEXT
    assert sent[1].startswith("<OwnerIdentity>")
    assert "Robin Fictional" in sent[1] and "+33612345678" in sent[1]
    assert stored == [_PROMPT, _CONTEXT], "the turn's stored blocks are never touched"


def test_an_account_stating_nothing_adds_no_block(monkeypatch: pytest.MonkeyPatch) -> None:
    _run_knows(monkeypatch, OwnerIdentity.empty())

    assert react_context.with_owner_identity_block([_PROMPT, _CONTEXT]) == [_PROMPT, _CONTEXT]


def test_a_call_outside_any_run_knows_nobody() -> None:
    assert react_context.with_owner_identity_block([_PROMPT]) == [_PROMPT]


def test_no_prompt_no_block(monkeypatch: pytest.MonkeyPatch) -> None:
    _run_knows(monkeypatch, FICTIONAL_OWNER)

    assert react_context.with_owner_identity_block([]) == []


def _quiet_context_builders(monkeypatch: pytest.MonkeyPatch) -> None:
    """The setup's other blocks read stores a unit test has none of: they say nothing."""
    for name in (
        "build_memory_profile_block",
        "build_knowledge_block",
        "build_designated_items_block",
        "build_user_model_block",
        "build_journal_directives_block",
        "build_degradations_block",
        "build_mcp_auth_notices_block",
    ):
        monkeypatch.setattr(react_context, name, AsyncMock(return_value=None))
    monkeypatch.setattr(react_context, "build_reference_resolution_block", lambda *args: None)
    monkeypatch.setattr(react_context, "build_skills_catalog_block", lambda: "<Skills/>")


async def test_the_turns_stored_blocks_never_carry_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """What the setup writes to the state is a checkpoint: who the person is stays out."""
    _run_knows(monkeypatch, FICTIONAL_OWNER)
    _quiet_context_builders(monkeypatch)

    built = await react_context.build_setup_blocks(create_initial_state(uuid4(), "s", "r"), {})

    stored = "\n".join(built.blocks)
    assert built.blocks, "the setup built no block: the check below would hold for nothing"
    assert "<OwnerIdentity>" not in stored
    assert "Robin Fictional" not in stored and "+33612345678" not in stored


_CALL_PROMPT = f"You are LIA.\n\n{DYNAMIC_CONTEXT_MARKER} (all variable data below) ---\n\nDate: x"


@pytest.fixture
def turn() -> dict[str, Any]:
    return {
        "messages": [HumanMessage(content="Who wrote to me?", id="h1")],
        "react_tool_names": [],
        "react_hitl_map": {},
        "react_iteration": 0,
        "react_system_blocks": [_CALL_PROMPT, _CONTEXT],
        "react_elapsed_seconds": 0.0,
    }


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[list[BaseMessage]]:
    """What the call node hands the model, one list per call."""
    captured: list[list[BaseMessage]] = []
    monkeypatch.setattr(rn, "get_llm", lambda *_a, **_k: MagicMock())
    monkeypatch.setattr(rn, "_rebuild_wrapped_tools", lambda *_a, **_k: [])
    monkeypatch.setattr(rn, "react_slot_provider", lambda: "deepseek")

    async def fake_stream(
        _llm: Any, messages: list[BaseMessage], emit: Any, config: Any
    ) -> AIMessage:
        captured.append(list(messages))
        return AIMessage(content="done", id="out")

    monkeypatch.setattr(
        "src.infrastructure.llm.reasoning_stream.stream_reasoning_events", fake_stream
    )
    return captured


async def test_the_model_call_reads_it_right_after_the_prompt(
    turn: dict[str, Any], sent: list[list[BaseMessage]], monkeypatch: pytest.MonkeyPatch
) -> None:
    _run_knows(monkeypatch, FICTIONAL_OWNER)
    turn["exchange_rhythm"] = "occasional"

    result = await rn.react_call_model_node(turn, config={})

    leading = [str(message.content) for message in sent[0][:3]]
    assert leading[0] == _CALL_PROMPT and leading[2] == _CONTEXT
    assert leading[1].startswith("<OwnerIdentity>") and "+33612345678" in leading[1]
    # What the call writes to the checkpoint holds the model's message alone.
    assert [message.id for message in result["messages"]] == ["out"]
    assert turn["react_system_blocks"] == [_CALL_PROMPT, _CONTEXT]


async def test_a_frequent_turn_reads_it_first_in_the_context_after_the_question(
    turn: dict[str, Any], sent: list[list[BaseMessage]], monkeypatch: pytest.MonkeyPatch
) -> None:
    _run_knows(monkeypatch, FICTIONAL_OWNER)
    monkeypatch.setattr(settings, "react_cross_turn_cache_enabled", False)
    turn["exchange_rhythm"] = "frequent"

    await rn.react_call_model_node(turn, config={})

    messages = sent[0]
    assert "OwnerIdentity" not in str(messages[0].content), "the static prompt stays shared"
    question_at = next(i for i, m in enumerate(messages) if m.id == "h1")
    context = str(messages[question_at + 1].content)
    assert isinstance(messages[question_at + 1], SystemMessage)
    assert "Date: x" in context
    assert context.index("<OwnerIdentity>") < context.index(_CONTEXT)
    assert turn["react_system_blocks"] == [_CALL_PROMPT, _CONTEXT]


def _kept_bytes(saver: InMemorySaver) -> bytes:
    """Every byte the checkpointer keeps: checkpoints, channel values and pending writes."""
    found: list[bytes] = []

    def walk(node: object) -> None:
        if isinstance(node, bytes):
            found.append(node)
        elif isinstance(node, str):
            found.append(node.encode())
        elif isinstance(node, Mapping):
            for key, value in node.items():
                walk(key)
                walk(value)
        elif isinstance(node, tuple | list):
            for value in node:
                walk(value)

    walk(saver.storage)
    walk(saver.blobs)
    walk(saver.writes)
    return b"\n".join(found)


async def test_a_checkpointed_turn_keeps_nothing_of_who_the_person_is(
    sent: list[list[BaseMessage]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real setup and model-call nodes in a compiled graph that checkpoints, the identity
    given the way production gives it (the run's context): the model is told who the person
    is, and not one byte the checkpointer keeps names them."""
    monkeypatch.setattr(rn.settings, "react_agent_enabled", True, raising=False)
    monkeypatch.setattr(rn.settings, "journals_enabled", False, raising=False)
    monkeypatch.setattr(rn.settings, "skills_enabled", False, raising=False)
    selector = MagicMock()
    selector.select.return_value = ([], {})
    monkeypatch.setattr(rn, "ReactToolSelector", MagicMock(return_value=selector))
    _quiet_context_builders(monkeypatch)
    saver = InMemorySaver()
    builder: StateGraph[MessagesState, LiaRuntimeContext, MessagesState, MessagesState] = (
        StateGraph(
            MessagesState,
            context_schema=LiaRuntimeContext,
            input_schema=MessagesState,
            output_schema=MessagesState,
        )
    )
    builder.add_node("react_setup", rn.react_setup_node)
    builder.add_node("react_call_model", rn.react_call_model_node)
    builder.add_edge(START, "react_setup")
    builder.add_edge("react_setup", "react_call_model")
    builder.add_edge("react_call_model", END)
    thread = "owner-identity-proof"
    turn = create_initial_state(uuid4(), thread, "run")
    turn["messages"] = [HumanMessage(content="Who wrote to me?", id="h1")]
    config: RunnableConfig = {"configurable": {"thread_id": thread}}

    await builder.compile(checkpointer=saver).ainvoke(
        turn,
        config=config,
        context=LiaRuntimeContext(
            user_id=uuid4(),
            thread_id=thread,
            conversation_id=thread,
            owner_identity=FICTIONAL_OWNER,
        ),
    )

    told = "\n".join(str(message.content) for message in sent[0])
    assert "+33612345678" in told and "robin.work@example.test" in told
    kept = _kept_bytes(saver)
    assert b"react_system_blocks" in kept, "nothing was checkpointed: the check holds for nothing"
    for fact in (b"+33612345678", b"robin.work@example.test", b"robin@example.test"):
        assert fact not in kept, f"the checkpoint keeps {fact!r}"
    assert b"Robin Fictional" not in kept
