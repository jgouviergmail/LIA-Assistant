"""Native admission must precede coercion in the actual compiled sub-agent graph."""

from typing import Literal, Self
from unittest.mock import patch

import pytest
from langchain.tools import ToolRuntime
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.errors import GraphInterrupt
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_runner import ReactSubAgentRunner
from src.domains.agents.tools.react_tool_wrapper import ReactToolWrapper
from tests.unit.domains.agents.tools.test_react_runner_closing import ScriptedModel

pytestmark = pytest.mark.unit
Route = Literal["runner", "wrapper", "wrapped_runner"]
ROUTES: tuple[Route, ...] = ("runner", "wrapper", "wrapped_runner")


class ArgumentModel(ScriptedModel):
    """Ask once with exact raw arguments, then finish without any provider call."""

    arguments: dict[str, object]

    def _reply(self, messages: list[BaseMessage], tools: list[str] | None) -> AIMessage:
        self.calls.append((list(messages), tools is not None))
        if tools and len(self.calls) == 1:
            return AIMessage(
                content="",
                tool_calls=[{"name": tools[0], "args": self.arguments, "id": "admission"}],
            )
        return AIMessage(content="Finished controlled lookup.")


async def _invoke(route: Route, tool: BaseTool, arguments: dict[str, object]) -> ToolMessage:
    """Keep the actual ToolNode and SDK validation; substitute only the model."""
    offered = ReactToolWrapper(tool) if route != "runner" else tool
    if route == "wrapper":
        message = await offered.ainvoke(
            {"type": "tool_call", "name": offered.name, "args": arguments, "id": "admission"}
        )
        assert isinstance(message, ToolMessage)
        return message
    model = ArgumentModel(arguments=arguments)
    with (
        patch("src.domains.agents.tools.react_runner.get_llm", return_value=model),
        patch("src.domains.agents.tools.react_runner.load_prompt", return_value="Read the fact."),
        patch(
            "src.domains.agents.tools.react_runner.get_effective_context_window_for_slot",
            return_value=128_000,
        ),
    ):
        result = await ReactSubAgentRunner("admission", "subagent_react_prompt").run(
            task="Read the supplied value.", tools=[offered], prompt_vars={}, recursion_limit=6
        )
    assert result.final_message == "Finished controlled lookup."
    messages = [message for message in result.messages if isinstance(message, ToolMessage)]
    assert len(messages) == 1
    return messages[0]


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("value,expected", [(True, None), (2.5, None), (2, 2), ("2", 2)])
async def test_integer_admission(route: Route, value: object, expected: int | None) -> None:
    calls: list[int] = []

    async def read(query: int) -> str:
        calls.append(query)
        return "Read the supplied integer."

    tool = StructuredTool.from_function(coroutine=read, name="read_integer", description="Read")
    result = await _invoke(route, tool, {"query": value})
    assert calls == ([] if expected is None else [expected])
    assert result.status == ("error" if expected is None else "success")
    if expected is None:
        assert "INVALID_INPUT" in result.text


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("value", [2**53, 2**53 + 1])
async def test_no_numeric_rounding(route: Route, value: int) -> None:
    calls: list[float] = []

    async def read(query: float) -> str:
        calls.append(query)
        return "Read the supplied number."

    tool = StructuredTool.from_function(coroutine=read, name="read_number", description="Read")
    result = await _invoke(route, tool, {"query": value})
    exact = value == float(value)
    assert calls == ([value] if exact else [])
    assert result.status == ("success" if exact else "error")


class NestedInput(BaseModel):
    """Declared field names are diagnostic; dictionary keys are private data."""

    counts: dict[str, int] = Field(description="Exact counters")


@pytest.mark.parametrize("route", ROUTES)
async def test_nested_diagnostic_withholds_private_keys(route: Route) -> None:
    calls: list[NestedInput] = []

    async def read(request: NestedInput) -> str:
        calls.append(request)
        return "Read counters."

    tool = StructuredTool.from_function(coroutine=read, name="read_counters", description="Read")
    private = "private-person@example.test"
    result = await _invoke(route, tool, {"request": {"counts": {private: "not-an-integer"}}})
    assert calls == []
    assert result.status == "error"
    assert "INVALID_INPUT" in result.text
    assert private not in result.text
    assert "not-an-integer" not in result.text


@pytest.mark.parametrize("route", ["runner", "wrapped_runner"])
@pytest.mark.parametrize("succeeded", [False, True])
async def test_a_declared_failure_is_marked_an_error(route: Route, succeeded: bool) -> None:
    """R7, ADR-303: the sub-loop's model reads a declared failure as the main loop does."""

    async def click(ref: str) -> UnifiedToolOutput:
        if succeeded:
            return UnifiedToolOutput.action_success(message="Clicked the element.")
        return UnifiedToolOutput.failure(
            message="No element has this reference.", error_code="NOT_FOUND"
        )

    tool = StructuredTool.from_function(coroutine=click, name="click", description="Click")
    result = await _invoke(route, tool, {"ref": "e12"})
    assert result.status == ("success" if succeeded else "error")
    assert (
        "Clicked the element." if succeeded else "No element has this reference."
    ) in result.text


@pytest.mark.parametrize("route", ["runner", "wrapped_runner"])
async def test_runtime_is_still_injected_after_admission(route: Route) -> None:
    calls: list[tuple[int, bool]] = []

    async def read(query: int, runtime: ToolRuntime[LiaRuntimeContext]) -> str:
        calls.append((query, isinstance(runtime, ToolRuntime)))
        return "Read with the runtime."

    tool = StructuredTool.from_function(coroutine=read, name="read_runtime", description="Read")
    result = await _invoke(route, tool, {"query": 2})
    assert calls == [(2, True)]
    assert result.status == "success"


class CompleteInput(BaseModel):
    """A complete-model validator absent from the SDK's public subset model."""

    query: str = Field(description="Query")

    @model_validator(mode="after")
    def refuse_query(self) -> Self:
        raise ValueError(self.query)


@pytest.mark.parametrize("route", ROUTES)
async def test_complete_model_refusal_is_private(route: Route) -> None:
    calls: list[str] = []

    async def read(query: str) -> str:
        calls.append(query)
        return "Read."

    tool = StructuredTool.from_function(
        coroutine=read, args_schema=CompleteInput, name="read_complete", description="Read"
    )
    result = await _invoke(route, tool, {"query": "private-input@example.test"})
    assert calls == []
    assert result.status == "error"
    assert "INVALID_INPUT" in result.text
    assert "private-input@example.test" not in result.text


@pytest.mark.parametrize("route", ["wrapper", "wrapped_runner"])
async def test_wrapper_exception_is_structural_and_private(route: Route) -> None:
    async def read(query: str) -> str:
        raise RuntimeError(query)

    tool = StructuredTool.from_function(coroutine=read, name="read_failure", description="Read")
    result = await _invoke(route, tool, {"query": "private-input@example.test"})
    assert result.status == "error"
    assert "INTERNAL_ERROR" in result.text
    assert "private-input@example.test" not in result.text


class AliasedInput(BaseModel):
    """Both accepted spellings are normalized by the SDK's model."""

    model_config = ConfigDict(populate_by_name=True)
    query: int = Field(alias="count", description="Exact count")


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("key", ["count", "query"])
async def test_declared_aliases_survive_admission(route: Route, key: str) -> None:
    calls: list[int] = []

    async def read(query: int = 0) -> str:
        calls.append(query)
        return "Read the count."

    tool = StructuredTool.from_function(
        coroutine=read, args_schema=AliasedInput, name="read_alias", description="Read"
    )
    result = await _invoke(route, tool, {key: 2})
    assert result.status == "success"
    assert calls == [2]
    assert tool.handle_validation_error is False


class AliasedRuntimeInput(AliasedInput):
    """An injected field cannot erase the alias of a public argument."""

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True)
    runtime: ToolRuntime[LiaRuntimeContext] = Field(description="Injected runtime")


@pytest.mark.parametrize("route", ["runner", "wrapped_runner"])
async def test_alias_with_injected_runtime(route: Route) -> None:
    calls: list[int] = []

    async def read(runtime: ToolRuntime[LiaRuntimeContext], query: int = 0) -> str:
        assert isinstance(runtime, ToolRuntime)
        calls.append(query)
        return "Read with alias and runtime."

    tool = StructuredTool.from_function(
        coroutine=read,
        args_schema=AliasedRuntimeInput,
        name="read_runtime_alias",
        description="Read",
    )
    result = await _invoke(route, tool, {"count": 2})
    assert result.status == "success"
    assert calls == [2]


@pytest.mark.parametrize("route", ROUTES)
async def test_unknown_field_refuses_without_disclosing_its_name(route: Route) -> None:
    calls: list[int] = []

    async def read(query: int) -> str:
        calls.append(query)
        return "Read."

    tool = StructuredTool.from_function(coroutine=read, name="read_extra", description="Read")
    result = await _invoke(route, tool, {"query": 2, "private@example.test": "secret"})
    assert calls == []
    assert result.status == "error"
    assert "private@example.test" not in result.text
    assert "secret" not in result.text


async def test_wrapper_preserves_graph_interrupt() -> None:
    async def read(query: int) -> str:
        raise GraphInterrupt()

    tool = StructuredTool.from_function(coroutine=read, name="read_interrupt", description="Read")
    with pytest.raises(GraphInterrupt):
        await ReactToolWrapper(tool).ainvoke({"query": 2})
