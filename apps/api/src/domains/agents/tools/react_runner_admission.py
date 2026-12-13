"""Admit native arguments before the SDK can erase their original JSON kinds; mark failures.

A sub-agent's tools return ``UnifiedToolOutput`` and LangChain hands the model only its text:
a declared failure read « success ». The middleware records what each call declared
(``sub_loop_outcomes``) and marks its message ``status="error"`` on a declared failure,
through the one predicate every reader shares (``explicit_success``, ADR-303), never its words.
"""

from collections.abc import Awaitable, Callable
from functools import cache
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.types import Command
from pydantic import BaseModel, create_model

from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.tools.input_validation import validated_schema_input
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_runner_closing import ClosingState
from src.domains.agents.tools.sub_loop_outcomes import record_outcome, recording_outcomes


@cache
def _public_admission_model(full: type[BaseModel], names: tuple[str, ...]) -> type[BaseModel]:
    """Keep declared aliases/configuration that the SDK's public subset drops.

    Only static native model classes reach this cache. Injected fields come from
    the SDK's own selection; the complete model still owns cross-field validation.
    """
    if set(names) == full.model_fields.keys():
        return full
    fields = {
        name: (
            (
                full.model_fields[name].annotation
                if full.model_fields[name].annotation is not None
                else type(None)
            ),
            full.model_fields[name],
        )
        for name in names
    }
    # Explicit reserved keywords keep the dynamic field mapping out of their
    # overload positions, without widening the factory or its fields to Any.
    return create_model(
        f"{full.__name__}PublicAdmission",
        __base__=BaseModel,
        __config__=full.model_config,
        __doc__=None,
        __module__=__name__,
        __validators__=None,
        __namespace__=None,
        __cls_kwargs__=None,
        __qualname__=None,
        **fields,
    )


class NativeInputMiddleware(AgentMiddleware[ClosingState, LiaRuntimeContext]):
    """Use the SDK's public model before injection; the full model still validates later."""

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[str]]],
    ) -> ToolMessage | Command[str]:
        """Return a structural refusal without invoking a tool or exposing raw input."""
        if request.tool is not None:
            schema = request.tool.tool_call_schema
            # MCP keeps its wire schema. ReactToolWrapper, which also publishes a
            # dictionary, admits its native input after the SDK injects runtime.
            if isinstance(schema, type) and issubclass(schema, BaseModel):
                schema = _public_admission_model(
                    request.tool.get_input_schema(), tuple(schema.model_fields)
                )
                admitted = validated_schema_input(schema, request.tool_call["args"])
                if isinstance(admitted, UnifiedToolOutput):
                    return ToolMessage(
                        content=admitted.message,
                        name=request.tool_call["name"],
                        tool_call_id=request.tool_call["id"],
                        status="error",
                    )
                # Subset models omit full-model validators. The SDK still runs
                # those, but its default error handler would quote raw inputs.
                # Copy only the error policy; shared tool instances stay intact.
                request = request.override(
                    tool=request.tool.model_copy(
                        update={
                            "handle_validation_error": (
                                "INVALID_INPUT: Arguments do not match the declared contract."
                            )
                        }
                    )
                )
        # Keep aliases and raw inputs intact for the complete model's validators.
        with recording_outcomes() as outcomes:
            result = await handler(_recorded(request))
        if isinstance(result, ToolMessage) and not all(outcomes):
            return result.model_copy(update={"status": "error"})
        return result


def _recorded(request: ToolCallRequest) -> ToolCallRequest:
    """The request, a plain tool's own result recorded for this call alone.

    Only the call's copy of the tool is wrapped: LangChain still validates, injects and
    traces it, and shared tool instances stay intact. A wrapper rendering its own text
    (``ReactToolWrapper``, the MCP wrapper) records its inner result itself.
    """
    tool = request.tool
    if not isinstance(tool, StructuredTool) or tool.coroutine is None:
        return request
    coroutine = tool.coroutine

    async def recorded(*args: Any, **kwargs: Any) -> Any:
        result = await coroutine(*args, **kwargs)
        record_outcome(result)
        return result

    return request.override(tool=tool.model_copy(update={"coroutine": recorded}))
