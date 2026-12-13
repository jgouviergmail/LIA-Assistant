"""Deferred tool loading binds every tool the way its provider searches them (ADR-404)."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.runnables import Runnable, RunnableBinding
from langchain_core.tools import BaseTool, tool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_openai import ChatOpenAI

from src.core.constants import (
    ANTHROPIC_TOOL_SEARCH_NAME,
    ANTHROPIC_TOOL_SEARCH_TYPE,
    DEFERRED_TOOLS_GROUP_DESCRIPTION_MAX_CHARS,
    DEFERRED_TOOLS_NAMESPACE_NAME_MAX_CHARS,
    OPENAI_TOOL_SEARCH_TOOL,
)
from src.infrastructure.llm.tool_deferral import (
    DEFERRAL_MECHANISMS,
    ToolGroup,
    bind_deferred_tools,
    deferral_admissible,
    deferral_mechanism,
    namespace_name,
)

pytestmark = pytest.mark.unit


@tool
def get_weather_tool(city: str) -> str:
    """Read the current weather of a city."""
    return city


@tool
def create_reminder_tool(content: str, at: str) -> str:
    """Create a reminder. It rings at the given time."""
    return content


@tool
def lonely_tool(query: str) -> str:
    """A tool no group holds."""
    return query


_TOOLS: list[BaseTool] = [get_weather_tool, create_reminder_tool, lonely_tool]
_GROUPS = (
    ToolGroup("weather", "Weather now and later for any place.", ("get_weather_tool",)),
    ToolGroup("reminder", "The person's reminders: set, list, cancel.", ("create_reminder_tool",)),
    ToolGroup("empty", "A group whose tools the turn does not offer.", ("missing_tool",)),
)


def _sent(bound: Runnable[Any, Any] | None) -> list[dict[str, Any]]:
    assert isinstance(bound, RunnableBinding)
    tools: list[dict[str, Any]] = bound.kwargs["tools"]
    return tools


def _openai() -> ChatOpenAI:
    return ChatOpenAI(
        model="any-responses-model", api_key="key-for-a-local-build", use_responses_api=True
    )


def _anthropic() -> ChatAnthropic:
    return ChatAnthropic(model="any-claude-model", api_key="key-for-a-local-build")


def test_the_two_providers_with_a_mechanism_are_declared_and_no_other() -> None:
    assert set(DEFERRAL_MECHANISMS) == {"openai", "anthropic"}
    assert deferral_mechanism("gemini") is None
    assert deferral_mechanism(None) is None
    assert bind_deferred_tools(_openai(), "deepseek", _TOOLS, _GROUPS) is None


def test_only_the_provider_without_groups_of_its_own_announces_them() -> None:
    assert DEFERRAL_MECHANISMS["anthropic"].announces_groups is True
    assert DEFERRAL_MECHANISMS["openai"].announces_groups is False


@pytest.mark.parametrize(
    ("group", "expected"),
    [
        ("browser", "lia_browser"),
        ("setting_meetings", "lia_setting_meetings"),
        ("mcp:my server", "lia_mcp_my_server"),
    ],
)
def test_a_namespace_name_is_prefixed_and_safe(group: str, expected: str) -> None:
    assert namespace_name(group) == expected


@pytest.mark.parametrize(
    ("provider", "supports_tools", "expected"),
    [
        ("openai", True, True),
        ("anthropic", True, True),
        ("openai", False, False),
        ("deepseek", True, False),
        ("gemini", True, False),
        (None, True, False),
    ],
)
def test_declaring_deferral_needs_a_tool_calling_model_and_a_mechanism(
    provider: str | None, supports_tools: bool, expected: bool
) -> None:
    """The one rule the write path and the workbook preview both read."""
    assert deferral_admissible(provider, supports_tools) is expected


def test_a_namespace_name_never_exceeds_the_vendor_length() -> None:
    assert len(namespace_name("x" * 200)) == DEFERRED_TOOLS_NAMESPACE_NAME_MAX_CHARS


def test_openai_defers_every_function_in_its_group_namespace_then_searches() -> None:
    sent = _sent(bind_deferred_tools(_openai(), "openai", _TOOLS, _GROUPS))

    assert sent[-1] == {"type": OPENAI_TOOL_SEARCH_TOOL}
    namespaces = [item for item in sent if item["type"] == "namespace"]
    assert [ns["name"] for ns in namespaces] == ["lia_weather", "lia_reminder"]
    weather = namespaces[0]
    assert weather["description"] == "Weather now and later for any place."
    function = weather["tools"][0]
    assert function["defer_loading"] is True
    published = convert_to_openai_tool(get_weather_tool)["function"]
    assert {k: v for k, v in function.items() if k not in ("type", "defer_loading")} == published


def test_openai_declares_a_tool_no_group_holds_as_a_deferred_function_of_its_own() -> None:
    sent = _sent(bind_deferred_tools(_openai(), "openai", _TOOLS, _GROUPS))

    loose = [item for item in sent if item["type"] == "function"]
    assert [item["name"] for item in loose] == ["lonely_tool"]
    assert loose[0]["defer_loading"] is True


def test_openai_bounds_a_group_description() -> None:
    wordy = (ToolGroup("weather", "word " * 400, ("get_weather_tool",)),)

    namespace = _sent(bind_deferred_tools(_openai(), "openai", _TOOLS, wordy))[0]

    assert len(namespace["description"]) <= DEFERRED_TOOLS_GROUP_DESCRIPTION_MAX_CHARS
    assert namespace["description"].endswith("…")


def test_anthropic_leads_with_the_search_tool_never_deferred() -> None:
    sent = _sent(bind_deferred_tools(_anthropic(), "anthropic", _TOOLS, _GROUPS))

    assert sent[0] == {"type": ANTHROPIC_TOOL_SEARCH_TYPE, "name": ANTHROPIC_TOOL_SEARCH_NAME}
    assert all(item["defer_loading"] is True for item in sent[1:])
    assert [item["name"] for item in sent[1:]] == [t.name for t in _TOOLS]


def test_anthropic_labels_each_description_with_its_group() -> None:
    sent = {
        item["name"]: item
        for item in _sent(bind_deferred_tools(_anthropic(), "anthropic", _TOOLS, _GROUPS))
    }

    assert sent["create_reminder_tool"]["description"].startswith("[reminder] Create a reminder.")
    assert sent["lonely_tool"]["description"] == "A tool no group holds."


def test_the_model_form_offers_deferral_for_exactly_these_providers() -> None:
    """The admin form disables deferral where the API refuses it (ADR-184's rule)."""
    import re
    from pathlib import Path

    source = (
        Path(__file__).resolve().parents[5] / "web" / "src" / "lib" / "llm-tool-deferral.ts"
    ).read_text(encoding="utf-8")
    declared = re.search(r"DEFERRED_TOOL_PROVIDERS = \[([^\]]*)\] as const", source)

    assert declared is not None, "DEFERRED_TOOL_PROVIDERS moved: update this contract test"
    assert sorted(re.findall(r"'([a-z]+)'", declared.group(1))) == sorted(DEFERRAL_MECHANISMS)
