"""The closing pass of a ReAct sub-loop: its last call writes, it does not search (ADR-083).

When a sub-loop ran out of budget, the prebuilt agent substituted its own sentence
for the model's answer and every result the loop had gathered was lost — production,
2026-10-13: nine rounds of searches, then a delegation that reported « Sorry, need
more steps to process this request. » as a SUCCESS. On an odd limit the same loop
raised ``GraphRecursionError`` instead (see ``react_runner_budget``).

The native agent's model middleware gives the last call NO tool and flattens the
history into one message. A reply that still proposes a call is refused before
the graph can dispatch it: a promise to do more work is not the loop's answer.

The loop also closes BEFORE its history outgrows its model's context window: a long
task (a browser one reads page after page) answers with what it found, where the next
call would have been refused by the provider and the run would have ended with nothing.

And the native agent runs every call a reply carries, whatever the provider says of that
reply (amendment 2026-12-22). One the provider CUT while it was calling tools may hold
half-written arguments: none of its calls runs, and the loop closes. One the provider
DECLINED may hold a whole call: it runs nothing either, and the loop ends there. A call whose
arguments did not read was the reverse: the agent, which reads ``tool_calls`` alone, took the
words announcing it for the loop's answer. It goes to the tools node like any other call, which
answers it without running anything (``utils/unreadable_calls``): no step is added.

What the loop read stays third-party data: each result is wrapped as external
content, because a tool output moved into a USER message would otherwise read
with the authority of the one who asked.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Any

import structlog
from langchain.agents.middleware import (
    AgentMiddleware,
    AgentState,
    ModelRequest,
    ModelResponse,
    ToolCallRequest,
)
from langchain.agents.middleware.types import PrivateStateAttr
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.managed.is_last_step import RemainingStepsManager
from langgraph.types import Command

from src.core.config import settings
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.models import count_messages_tokens_cached
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.tools.react_runner_budget import CLOSING_BELOW_REMAINING_STEPS
from src.domains.agents.utils.content_wrapper import wrap_external_content
from src.domains.agents.utils.token_utils import count_tokens
from src.domains.agents.utils.unreadable_calls import answer_unreadable_calls
from src.infrastructure.llm.message_text import coerce_content_to_text
from src.infrastructure.llm.output_refusal import provider_refusal
from src.infrastructure.llm.output_truncation import is_output_truncated
from src.infrastructure.llm.tool_call_blocks import has_tool_call_block

logger = structlog.get_logger(__name__)

#: How a tool result is labelled inside its external-content envelope.
_RESULT_SOURCE_TYPE = "sub_agent_tool_result"

#: What the loop's model input is: the system prompt, then the messages.
ModelInput = Sequence[BaseMessage]


class ClosingState(AgentState[Any]):
    """The native agent state plus LangGraph's managed graph-step allowance."""

    # Native agent IO excludes managed fields; LangGraph recognizes the LAST metadata item.
    remaining_steps: Annotated[int, PrivateStateAttr, RemainingStepsManager]


@dataclass
class ClosingTrace:
    """What one run's selector saw: one instance per run, never shared."""

    closed: bool = False


def _lines() -> dict[str, str]:
    """The one-line scaffolds of the research log, read from the store (cached)."""
    return dict(parse_prompt_sections(read_prompt_file("react_runner_closing_lines"), 2))


def _call_entries(
    message: AIMessage, calls: dict[str, tuple[int, str]], lines: Mapping[str, str]
) -> list[str]:
    """What a model turn adds to the log: its own words, then each call it made."""
    entries: list[str] = []
    text = coerce_content_to_text(message.content).strip()
    if text:
        entries.append(lines["note"].format(content=text))
    for call in message.tool_calls:
        index = len(calls) + 1
        calls[call.get("id") or f"call-{index}"] = (index, call["name"])
        arguments = json.dumps(call.get("args") or {}, ensure_ascii=False, sort_keys=True)
        entries.append(lines["call"].format(index=index, tool=call["name"], arguments=arguments))
    return entries


def _result_entries(
    message: ToolMessage, calls: Mapping[str, tuple[int, str]], lines: Mapping[str, str]
) -> list[str]:
    """What a tool result adds to the log: its label, then its content as external data."""
    index, called = calls.get(message.tool_call_id, (0, ""))
    tool = message.name or called or "tool"
    text = coerce_content_to_text(message.content).strip()
    body = wrap_external_content(text, tool, _RESULT_SOURCE_TYPE) if text else lines["empty"]
    return [lines["result"].format(index=index, tool=tool), body]


def research_log(history: Sequence[BaseMessage]) -> str:
    """The loop's calls and results as text, in order and whole.

    Nothing is cut: the closing call reads what the previous call already read, and a
    shorter log would trade what the model knows for tokens.

    Args:
        history: The loop's messages after the task.

    Returns:
        The log, or the line saying no tool was called.
    """
    lines = _lines()
    calls: dict[str, tuple[int, str]] = {}
    entries: list[str] = []
    for message in history:
        if isinstance(message, AIMessage):
            entries.extend(_call_entries(message, calls, lines))
        elif isinstance(message, ToolMessage):
            entries.extend(_result_entries(message, calls, lines))
        else:
            # Never expected after the task; kept rather than dropped in silence.
            text = coerce_content_to_text(message.content).strip()
            if text:
                entries.append(lines["note"].format(content=text))
    return "\n".join(entries) if entries else lines["nothing"]


def closing_messages(messages: ModelInput) -> list[BaseMessage]:
    """The closing call's input: the same system prompt, then one message.

    The system prompt is kept as it is — a provider caches its prefix. Everything else
    becomes one user message: the task, the research log and the closing directive.

    Args:
        messages: The loop's model input (system prompt first, then the history).

    Returns:
        ``[*system messages, HumanMessage]``.
    """
    system = [message for message in messages if isinstance(message, SystemMessage)]
    return [*system, closing_message(messages)]


def closing_message(messages: ModelInput) -> HumanMessage:
    """The task and whole external research log, without copying the system prefix."""
    conversation = [message for message in messages if not isinstance(message, SystemMessage)]
    task_at = next(
        (at for at, message in enumerate(conversation) if isinstance(message, HumanMessage)),
        None,
    )
    task = "" if task_at is None else coerce_content_to_text(conversation[task_at].content)
    history = [message for at, message in enumerate(conversation) if at != task_at]
    directive = load_prompt("react_runner_closing_prompt").format(
        task=task, research_log=research_log(history)
    )
    return HumanMessage(content=directive)


def _calls_a_tool(message: BaseMessage) -> bool:
    """Whether a reply asks for a tool, in any of the shapes a provider writes it."""
    return isinstance(message, AIMessage) and bool(
        message.tool_calls or message.invalid_tool_calls or has_tool_call_block(message.content)
    )


def _was_declined(response: ModelResponse[Any]) -> bool:
    """Whether the provider declined to give this reply."""
    return any(provider_refusal(message) is not None for message in response.result)


def _was_cut_while_calling(response: ModelResponse[Any]) -> bool:
    """Whether the provider cut a reply that was asking for tools."""
    return any(_calls_a_tool(m) and is_output_truncated(m) for m in response.result)


def _without_calls(response: ModelResponse[Any]) -> ModelResponse[Any]:
    """The reply with neither its calls nor the words announcing them; its usage stays."""
    messages: list[BaseMessage] = []
    for message in response.result:
        if isinstance(message, AIMessage) and _calls_a_tool(message):
            message = AIMessage(
                content="",
                id=message.id,
                usage_metadata=message.usage_metadata,
                response_metadata=message.response_metadata,
            )
        messages.append(message)
    return ModelResponse(result=messages, structured_response=response.structured_response)


class ClosingMiddleware(AgentMiddleware[ClosingState, LiaRuntimeContext]):
    """Wrap the model node, adding no graph step and retaining the published arithmetic.

    One instance per run: it keeps the run's own history size between two calls.
    """

    state_schema = ClosingState

    def __init__(self, trace: ClosingTrace, window_tokens: int) -> None:
        """Close on the step budget, and before the history outgrows the model's window.

        Args:
            trace: The run's own trace.
            window_tokens: The context window of the loop's slot (ADR-278).
        """
        self.trace = trace
        self._room = int(window_tokens * settings.react_runner_context_closing_fraction)
        self._overhead_tokens: int | None = None
        self._history_tokens = 0
        self._largest_round = 0
        #: The answers of the calls that did not read, by call id, until the tools node asks.
        self._unread: dict[str, ToolMessage] = {}

    async def awrap_model_call(
        self,
        request: ModelRequest[LiaRuntimeContext],
        handler: Callable[[ModelRequest[LiaRuntimeContext]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        if not request.tools:
            return _without_calls(await handler(request))
        remaining = request.state.get("remaining_steps")
        steps_left = not isinstance(remaining, int) or remaining >= CLOSING_BELOW_REMAINING_STEPS
        room_left = self._room_for_one_more_round(request)
        cut: list[BaseMessage] = []
        if steps_left and room_left:
            reply = await handler(request)
            if _was_declined(reply):
                return _without_calls(reply)
            if not _was_cut_while_calling(reply):
                return self._with_unread_calls(reply)
            logger.warning("react_runner_closing_on_cut_calls")
            cut = _without_calls(reply).result
        elif not room_left:
            logger.info(
                "react_runner_closing_on_context",
                overhead_tokens=self._overhead_tokens,
                history_tokens=self._history_tokens,
                largest_round_tokens=self._largest_round,
                room_tokens=self._room,
            )
        self.trace.closed = True
        closing = request.override(
            messages=[closing_message(request.messages)], tools=[], tool_choice=None
        )
        answer = _without_calls(await handler(closing))
        # The cut reply stays, emptied, for the usage it was billed.
        return ModelResponse(
            result=[*cut, *answer.result], structured_response=answer.structured_response
        )

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[str]]],
    ) -> ToolMessage | Command[str]:
        """Answer a call whose arguments did not read; hand any other to its tool."""
        answer = self._unread.pop(str(request.tool_call["id"]), None)
        return await handler(request) if answer is None else answer

    def _with_unread_calls(self, response: ModelResponse[Any]) -> ModelResponse[Any]:
        """The reply, its unreadable calls written as calls the tools node will answer."""
        messages: list[BaseMessage] = []
        for message in response.result:
            if isinstance(message, AIMessage):
                message, answers = answer_unreadable_calls(message)
                self._unread |= {answer.tool_call_id: answer for answer in answers}
            messages.append(message)
        return ModelResponse(result=messages, structured_response=response.structured_response)

    def _room_for_one_more_round(self, request: ModelRequest[LiaRuntimeContext]) -> bool:
        """Whether one more round still fits: the prompt, then a round as large as any so far.

        A round (the model's calls and their results) may add a whole page view or a long
        result; closing BEFORE it keeps the closing call itself within the window. Each
        message is encoded once (the reducer's per-message cache), the system prompt and
        the tool schemas once per run.
        """
        if self._overhead_tokens is None:
            self._overhead_tokens = _prompt_overhead_tokens(request)
        tokens = count_messages_tokens_cached(list(request.messages))
        self._largest_round = max(self._largest_round, tokens - self._history_tokens)
        self._history_tokens = tokens
        return self._overhead_tokens + tokens + self._largest_round <= self._room


def _prompt_overhead_tokens(request: ModelRequest[LiaRuntimeContext]) -> int:
    """What every call of a run sends besides its history: the system prompt, the tool schemas."""
    system = request.system_message
    schemas = json.dumps(
        [convert_to_openai_tool(tool) for tool in request.tools], ensure_ascii=False
    )
    return count_tokens(
        (coerce_content_to_text(system.content) if system is not None else "") + schemas
    )
