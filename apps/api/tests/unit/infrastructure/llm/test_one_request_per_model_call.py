"""A model call of the loop, of the planner and of the auto-tool door is ONE request.

Until 2026-12-23 the ReAct loop and the planner asked their model for a stream, to show its
reasoning as it came, and answered a failed stream by a buffered call; the structured
output's auto-tool door did the same for whoever watched. Each of those sites had to hold
the rule of ADR-221 itself: never a second generation after a call that may have run. The
display is retired (ADR-087 amendment 2026-12-23): each site asks one request, whose
failure is its caller's, and nothing in ``src`` asks a model for a stream of events.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, Field

from src.infrastructure.llm.structured_output import _structured_via_auto_tool
from src.infrastructure.llm.structured_output_errors import (
    StructuredOutputCallError,
    StructuredOutputError,
    StructuredOutputRefusedError,
)

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[4] / "src"
_REQUEST = httpx.Request("POST", "https://provider.test/v1/chat")


def _timed_out_once_sent() -> BaseException:
    error = openai.APITimeoutError(request=_REQUEST)
    error.__cause__ = httpx.ReadTimeout("slow", request=_REQUEST)
    return error


def _refused() -> BaseException:
    response = httpx.Response(400, request=_REQUEST, json={"error": {"code": 400}})
    return openai.BadRequestError("HTTP 400", response=response, body=None)


class _Model:
    """A model that counts what it is asked, in one piece or as a stream."""

    max_retries = 2

    def __init__(self, answer: AIMessage | BaseException) -> None:
        self.ainvoke = AsyncMock(
            side_effect=answer if isinstance(answer, BaseException) else None,
            return_value=answer,
        )
        self.astream = MagicMock()
        self.astream_events = MagicMock()

    def bind_tools(self, _tools: Any, **_kw: Any) -> _Model:
        return self


# ---------------------------------------------------------------------------
# The ReAct loop
# ---------------------------------------------------------------------------


async def _react_call(llm: _Model) -> Any:
    from uuid import uuid4

    from src.domains.agents.models import create_initial_state
    from src.domains.agents.nodes import react_nodes as rn
    from src.domains.agents.utils.react_budget import react_turn_reset

    state = create_initial_state(uuid4(), session_id="s", run_id="r")
    state["react_system_blocks"] = ["You are LIA."]
    state.update(react_turn_reset())
    state["react_max_iterations_effective"] = 70
    state["messages"] = [HumanMessage(content="Find a restaurant.", id="h1")]
    chat = MagicMock()
    chat.bind_tools = MagicMock(return_value=llm)
    with (
        patch.object(rn, "get_llm", return_value=chat),
        patch.object(rn, "_rebuild_wrapped_tools", return_value=[MagicMock()]),
    ):
        return await rn.react_call_model_node(state, config={})


async def test_the_react_loop_asks_one_request_and_no_stream() -> None:
    llm = _Model(AIMessage(content="answered", id="a1"))

    update = await _react_call(llm)

    assert [message.id for message in update["messages"]] == ["a1"]
    llm.ainvoke.assert_awaited_once()
    llm.astream.assert_not_called()
    llm.astream_events.assert_not_called()


@pytest.mark.parametrize(
    "failure",
    [_timed_out_once_sent(), _refused(), TypeError("a defect off the wire")],
    ids=["timed_out_once_sent", "refused", "off_the_wire"],
)
async def test_a_failed_call_of_the_loop_is_raised_and_never_asked_again(
    failure: BaseException,
) -> None:
    llm = _Model(failure)

    with pytest.raises(type(failure)):
        await _react_call(llm)

    assert llm.ainvoke.await_count == 1
    llm.astream_events.assert_not_called()


# ---------------------------------------------------------------------------
# The structured output's auto-tool door
# ---------------------------------------------------------------------------


class _Verdict(BaseModel):
    answer: str = Field(description="The answer.")


async def _auto_tool(llm: _Model) -> _Verdict:
    return await _structured_via_auto_tool(
        llm=llm,  # type: ignore[arg-type]  # a double of the chat model
        messages=[HumanMessage(content="hi")],
        schema=_Verdict,
        provider="anthropic",
    )


@pytest.mark.parametrize(
    ("failure", "said"),
    [
        (_timed_out_once_sent(), StructuredOutputCallError),
        (_refused(), StructuredOutputRefusedError),
    ],
    ids=["timed_out_once_sent", "refused"],
)
async def test_a_failed_auto_tool_call_is_said_as_itself_and_asked_once(
    failure: BaseException, said: type[StructuredOutputError]
) -> None:
    """No other door follows this one: its failure is the answer, never « nothing usable »."""
    llm = _Model(failure)

    with pytest.raises(said):
        await _auto_tool(llm)

    assert llm.ainvoke.await_count == 1
    llm.astream_events.assert_not_called()


async def test_a_reply_without_a_usable_call_is_refused_and_asked_once() -> None:
    llm = _Model(AIMessage(content="I would rather explain."))

    with pytest.raises(StructuredOutputError):
        await _auto_tool(llm)

    assert llm.ainvoke.await_count == 1


# ---------------------------------------------------------------------------
# No second way to consume a model call
# ---------------------------------------------------------------------------


def _event_stream_askers(sources: dict[str, str]) -> list[str]:
    """Where a source asks a runnable for its stream of events, as ``path:line``."""
    return sorted(
        f"{path}:{node.lineno}"
        for path, source in sources.items()
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in {"astream_events", "stream_events"}
    )


def test_a_source_that_asks_for_a_stream_of_events_is_found() -> None:
    watched = (
        "async def ask(model):\n    async for event in model.astream_events([]):\n        pass\n"
    )
    awaited = "async def ask(model):\n    return await model.ainvoke([])\n"

    assert _event_stream_askers({"watched.py": watched, "awaited.py": awaited}) == ["watched.py:2"]


def test_nothing_in_src_asks_a_model_for_a_stream_of_events() -> None:
    """``astream_events`` was the retired display's own way to call a model.

    A site that brings it back owes what a streamed call owes: no relaunch after its first
    byte (ADR-221), a tool call read again from its text (ADR-275), a silence bound and an
    end signal. Words shown as they come go through ``answer_text.streamed_answer``.
    """
    sources = {
        path.relative_to(_SRC).as_posix(): path.read_text(encoding="utf-8")
        for path in _SRC.rglob("*.py")
    }
    assert _event_stream_askers(sources) == []


#: The slots whose words a person watches being written. None of them binds a tool.
_WORD_SLOTS = frozenset(
    {"response", "hitl_question_generator", "hitl_plan_approval_question_generator"}
)


def test_only_a_slot_that_writes_words_for_a_person_is_built_to_stream() -> None:
    """A slot that binds tools answers in one piece, on every family that can say so.

    The library closes the calls of a streamed reply as it adds its chunks up, cut or not,
    and nothing reads them again from their text since the reasoning display left
    (``streamed_calls``, ADR-275). A new streaming slot is declared here once its calls are
    known to bind no tool.
    """
    from src.domains.llm_config.cache import LLMConfigOverrideCache
    from src.domains.llm_config.constants import LLM_TYPES_REGISTRY
    from src.infrastructure.llm.factory import get_llm

    LLMConfigOverrideCache.reset()
    streamed: set[str] = set()
    with patch("src.infrastructure.llm.factory.ProviderAdapter") as adapter:
        adapter.create_llm.side_effect = lambda **_kwargs: MagicMock()
        for slot in LLM_TYPES_REGISTRY:
            get_llm(slot)  # type: ignore[arg-type]  # every declared slot, by its name
            if adapter.create_llm.call_args.kwargs["streaming"]:
                streamed.add(slot)

    assert streamed == _WORD_SLOTS
