"""The calls of one reply, made one after the other in the order the reply made them.

The native agent starts every call of a reply at once, each in a task of its own: right for
reads that owe each other nothing, wrong for a loop whose calls are the ACTS of one holder.
« Write this note, then rest » started together may rest first, and the note is lost.

Outermost of the runner's middleware, so that it sees every call of a reply: the ones an
inner middleware answers without running them (arguments that do not read, or do not fit)
end like any other, and hold nothing back.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ToolCallRequest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.types import Command

from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.tools.react_runner_closing import ClosingState


class InOrderMiddleware(AgentMiddleware[ClosingState, LiaRuntimeContext]):
    """Makes each call of a reply wait for the one before it. One instance per run."""

    def __init__(self) -> None:
        """Start with no call made."""
        super().__init__()
        self._ended: dict[str, asyncio.Event] = {}

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[str]]],
    ) -> ToolMessage | Command[str]:
        """Wait for the previous call of the same reply to end, whatever became of it."""
        call_id = request.tool_call["id"]
        previous = _call_before(call_id, request.state)
        if previous is not None:
            await self._end_of(previous).wait()
        try:
            return await handler(request)
        finally:
            if call_id is not None:
                self._end_of(call_id).set()

    def _end_of(self, call_id: str) -> asyncio.Event:
        """What is set once a call has ended: asked for by whichever comes first."""
        return self._ended.setdefault(call_id, asyncio.Event())


def _call_before(call_id: str | None, state: Any) -> str | None:
    """The call a reply made just before this one.

    Args:
        call_id: This call.
        state: The loop's state: its last model reply holds every call dispatched with it.

    Returns:
        The previous call's id; None for the first one, and for a call that cannot be
        placed (it carries no id, or the reply does not hold it): it waits for nothing,
        since a wait paired by guesswork could last for ever.
    """
    messages = state.get("messages", []) if isinstance(state, dict) else []
    reply = next((one for one in reversed(messages) if isinstance(one, AIMessage)), None)
    made = [call["id"] for call in reply.tool_calls] if reply is not None else []
    if call_id is None or made.count(call_id) != 1:
        return None
    place = made.index(call_id)
    return made[place - 1] if place else None


__all__ = ["InOrderMiddleware"]
