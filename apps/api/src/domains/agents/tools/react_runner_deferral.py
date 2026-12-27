"""A sub-loop's tools, deferred where its slot's model defers them (ADR-404).

``create_agent`` binds the request's tools itself: a loop whose slot defers tool loading
hands it the provider's deferred declaration instead (``DeferralMechanism.specs``), so the
model starts with the groups and loads what it searches, as the chat's loop does
(``nodes/react_tool_binding``). The tools stay registered with the loop, which runs a call
by its name; the closing pass, which offers no tool, is left as it is.

A reply its provider paused (Anthropic: a server-side search that ran long) carries no
call and is unfinished: it goes back to the model as it is (``is_turn_paused``), a bounded
number of times, and never ends the loop as an answer. The chat's router does the same for
its own loop.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.tools import BaseTool

from src.core.constants import REACT_RUNNER_PAUSE_RESUMES_MAX
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.tools.react_runner_closing import ClosingState
from src.infrastructure.llm.output_truncation import is_turn_paused
from src.infrastructure.llm.tool_deferral import DeferralMechanism, ToolGroup


class DeferredToolsMiddleware(AgentMiddleware[ClosingState, LiaRuntimeContext]):
    """Hands the model every tool deferred, and a paused reply back to it.

    Innermost of the runner's middleware (the caller's), so it wraps the provider's call
    itself and adds no graph step: the runner's step arithmetic is unchanged.
    """

    def __init__(self, mechanism: DeferralMechanism, groups: Sequence[ToolGroup]) -> None:
        """Bind the declaration of one loop.

        Args:
            mechanism: How the slot's provider defers tool loading.
            groups: The loop's tools, grouped as the chat groups them.
        """
        super().__init__()
        self._mechanism = mechanism
        self._groups = tuple(groups)

    async def awrap_model_call(
        self,
        request: ModelRequest[LiaRuntimeContext],
        handler: Callable[[ModelRequest[LiaRuntimeContext]], Awaitable[ModelResponse[Any]]],
    ) -> ModelResponse[Any]:
        """Ask with the deferred declaration, and resume what the provider paused.

        Args:
            request: The call the loop is about to make.
            handler: The call itself.

        Returns:
            The reply; after a pause, the paused replies then the one that ended it.
        """
        tools = [tool for tool in request.tools if isinstance(tool, BaseTool)]
        if not tools:
            return await handler(request)
        asked = request.override(tools=self._mechanism.specs(tools, self._groups))
        response = await handler(asked)
        for _ in range(REACT_RUNNER_PAUSE_RESUMES_MAX):
            if not response.result or not is_turn_paused(response.result[-1]):
                return response
            resumed = await handler(asked.override(messages=[*asked.messages, *response.result]))
            response = ModelResponse(
                result=[*response.result, *resumed.result],
                structured_response=resumed.structured_response,
            )
        return response


__all__ = ["DeferredToolsMiddleware"]
