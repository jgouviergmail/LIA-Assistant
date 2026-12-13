"""Unit tests for the Gemini chat client: the SDK never runs a tool itself."""

from __future__ import annotations

import json
from typing import Any

import pytest
from google.genai import _extra_utils
from langchain_core.messages import HumanMessage
from langchain_core.runnables import Runnable, RunnableBinding
from langchain_core.tools import tool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_google_genai._function_utils import convert_to_genai_function_declarations
from pydantic import BaseModel, Field

from src.infrastructure.llm.providers.gemini_chat import ChatGeminiNoAfc

pytestmark = pytest.mark.unit


def _llm() -> ChatGeminiNoAfc:
    return ChatGeminiNoAfc(model="gemini-3.7-flash", google_api_key="key-for-a-local-build")


def test_every_request_switches_the_sdks_automatic_function_calling_off() -> None:
    # Production 2026-10-03: with the SDK's default, every briefing synthesis
    # logged « AFC is enabled with max remote calls: 10. » — for a feature that
    # can never act here, since LangGraph runs every tool.
    request = _llm()._prepare_request([HumanMessage("hi")])

    assert request["config"].automatic_function_calling.disable is True
    assert _extra_utils.should_disable_afc(request["config"]) is True


def test_the_stock_client_leaves_it_on() -> None:
    # The premise of the subclass, pinned: should a langchain-google-genai
    # release switch AFC off by itself, this test says the subclass can go.
    from langchain_google_genai import ChatGoogleGenerativeAI

    stock = ChatGoogleGenerativeAI(model="gemini-3.7-flash", google_api_key="key-for-a-local-build")
    request = stock._prepare_request([HumanMessage("hi")])

    assert _extra_utils.should_disable_afc(request["config"]) is False


def test_a_caller_that_asks_for_it_explicitly_is_obeyed() -> None:
    request = _llm()._prepare_request(
        [HumanMessage("hi")], automatic_function_calling={"disable": False}
    )

    assert request["config"].automatic_function_calling.disable is False


class _Monthly(BaseModel):
    """A recurrence shaped like LIA's: an ordered pair among other selectors."""

    nth_weekday: tuple[int, int] | None = Field(default=None, description="(nth, ISO weekday)")
    label: tuple[str, int] | None = Field(default=None, description="A mixed pair")


@tool
def plan_monthly(when: _Monthly) -> str:
    """Plan something every month."""
    return "planned"


def _bound_tools(bound: Runnable[Any, Any]) -> list[Any]:
    """The tool declarations a binding carries, as the request will send them."""
    assert isinstance(bound, RunnableBinding)
    tools: list[Any] = bound.kwargs["tools"]
    return tools


def _declared_array(bound: Runnable[Any, Any], *path: str) -> Any:
    """The Gemini schema the request would carry for ``path`` under the bound tool."""
    declarations = convert_to_genai_function_declarations(_bound_tools(bound))[0]
    assert declarations.function_declarations
    schema: Any = declarations.function_declarations[0].parameters
    for name in path:
        schema = schema.properties[name]
        if schema.any_of:
            schema = next(option for option in schema.any_of if option.type != "NULL")
    return schema


def test_the_stock_client_sends_a_pair_gemini_refuses() -> None:
    # The premise, pinned: a tuple is published as `prefixItems`, which the
    # stock conversion drops — an ARRAY with no `items`, refused by the API
    # (« items: missing field », measured 2026-12-07 on the four LIA reminder
    # and routine tools). Should a release read `prefixItems`, the override goes.
    from langchain_google_genai import ChatGoogleGenerativeAI

    stock = ChatGoogleGenerativeAI(model="gemini-3.7-flash", google_api_key="key-for-a-local-build")

    pair = _declared_array(stock.bind_tools([plan_monthly]), "when", "nth_weekday")

    assert pair.type == "ARRAY"
    assert pair.items is None


def _sent_pair(name: str) -> dict[str, Any]:
    """The JSON the bound tool carries for ``when.<name>`` (its non-null branch)."""
    parameters = _bound_tools(_llm().bind_tools([plan_monthly]))[0]["function"]["parameters"]
    when = parameters["properties"]["when"]
    when = parameters.get("$defs", {}).get(when.get("$ref", "").rsplit("/", 1)[-1], when)
    field = when["properties"][name]
    return next(option for option in field["anyOf"] if option.get("type") == "array")


def test_a_pair_reaches_gemini_as_an_array_of_its_one_item_type() -> None:
    pair = _declared_array(_llm().bind_tools([plan_monthly]), "when", "nth_weekday")

    assert pair.type == "ARRAY"
    assert pair.items is not None and pair.items.type == "INTEGER"
    # The length stays published (the stock conversion does not carry it to
    # Gemini's schema: the description and the tool's validator hold it).
    assert (_sent_pair("nth_weekday")["minItems"], _sent_pair("nth_weekday")["maxItems"]) == (2, 2)


def test_a_mixed_pair_offers_each_of_its_item_types() -> None:
    # langchain-google-genai 4.3.4 narrows an `anyOf` under `items` to one type;
    # the JSON still says both, so a converter that reads it loses nothing.
    pair = _sent_pair("label")

    assert pair["items"] == {"anyOf": [{"type": "string"}, {"type": "integer"}]}
    assert _declared_array(_llm().bind_tools([plan_monthly]), "when", "label").items is not None


def test_the_published_schema_is_what_gemini_receives() -> None:
    # The same schema every provider reads (`convert_to_openai_tool`, the
    # wrapper's `tool_call_schema`), only made portable: nothing else changes.
    published = convert_to_openai_tool(plan_monthly)["function"]
    bound = _bound_tools(_llm().bind_tools([plan_monthly]))[0]["function"]

    assert bound["name"] == published["name"]
    assert bound["description"] == published["description"]
    assert "prefixItems" not in json.dumps(bound)
    assert set(bound["parameters"]["properties"]) == set(published["parameters"]["properties"])


def test_a_google_tool_still_binds_as_the_stock_client_binds_it() -> None:
    from langchain_google_genai import ChatGoogleGenerativeAI

    search: dict[str, Any] = {"google_search": {}}
    stock = ChatGoogleGenerativeAI(model="gemini-3.7-flash", google_api_key="key-for-a-local-build")

    assert _bound_tools(_llm().bind_tools([search])) == _bound_tools(stock.bind_tools([search]))
