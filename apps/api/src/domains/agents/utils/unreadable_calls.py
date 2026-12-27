"""A call whose arguments did not read is answered where it was written (ADR-310, amended).

Some providers send a call's arguments as the text the model wrote, and a model can write text
that is no JSON. LangChain files such a call under ``invalid_tool_calls``, which neither ReAct
loop read: the reply looked finished, and the words announcing the call were its answer
(production, 2026-07-28: the last message of a sub-loop). Kept in the thread as it came, the call
went back to OpenAI's wire as one nobody answered, and Claude's client dropped the whole message.

:func:`answer_unreadable_calls` writes it as what it is, a call that never ran: no argument, since
none could be read, and an answer saying so. The thread is valid for every provider, the calls
that read run beside it, and the model writes the other again.
"""

from __future__ import annotations

from typing import Any, Final
from uuid import uuid4

import structlog
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.messages.tool import tool_call

from src.infrastructure.llm.tool_call_blocks import call_block_id

logger = structlog.get_logger(__name__)

__all__ = ["answer_unreadable_calls"]

#: A provider refuses a call with an empty name.
_UNNAMED: Final = "unnamed_tool"

#: Technical English, like every answer a guard gives a call: what happened, what to do next.
_NOT_RUN: Final = (
    "This tool was NOT executed: the arguments written for it were not valid JSON, so none "
    "could be read. If it is still needed, call it again with its arguments as one valid JSON "
    "object."
)


def answer_unreadable_calls(reply: AIMessage) -> tuple[AIMessage, list[ToolMessage]]:
    """What a reply adds to the thread: itself, and an answer to each call that did not read.

    Args:
        reply: A reply the provider finished.

    Returns:
        The reply and no answer when every call read. Otherwise a copy whose unreadable calls
        are calls without arguments, and one ``ToolMessage`` (``status="error"``) for each of
        them; the calls that read stay unanswered, for the loop to run.
    """
    if not reply.invalid_tool_calls:
        return reply, []
    unread = [
        # The pair is written here, so it can be given the identity a provider left out.
        tool_call(name=call["name"] or _UNNAMED, args={}, id=call["id"] or f"call_{uuid4().hex}")
        for call in reply.invalid_tool_calls
    ]
    logger.warning(
        "react_tool_calls_unreadable",
        tool_names=[call["name"] for call in unread],
        readable_calls=len(reply.tool_calls),
    )
    written = reply.model_copy(
        update={
            "content": _without_their_text(reply.content, {call["id"] for call in unread}),
            "tool_calls": [*reply.tool_calls, *unread],
            "invalid_tool_calls": [],
        }
    )
    answers = [
        ToolMessage(
            content=_NOT_RUN, tool_call_id=str(call["id"]), name=call["name"], status="error"
        )
        for call in unread
    ]
    return written, answers


def _without_their_text(content: Any, unread_ids: set[str | None]) -> Any:
    """The content with these calls' arguments emptied: the Responses API is sent its own block."""
    if not isinstance(content, list):
        return content
    return [
        (
            {**block, "arguments": "{}"}
            if call_block_id(block) in unread_ids and "arguments" in block
            else block
        )
        for block in content
    ]
