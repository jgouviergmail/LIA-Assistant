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
    DEFERRED_TOOLS_GROUP_ANNOUNCEMENT_MAX_CHARS,
    DEFERRED_TOOLS_GROUP_DESCRIPTION_MAX_CHARS,
    DEFERRED_TOOLS_GROUP_DESCRIPTION_MIN_CHARS,
    DEFERRED_TOOLS_NAMESPACE_NAME_MAX_CHARS,
    OPENAI_TOOL_SEARCH_TOOL,
)
from src.infrastructure.llm.tool_deferral import (
    DEFERRAL_MECHANISMS,
    ToolGroup,
    bind_deferred_tools,
    deferral_admissible,
    deferral_mechanism,
    group_announcement,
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
    assert weather["description"] == (
        "Weather now and later for any place. Tools: get_weather_tool."
    )
    function = weather["tools"][0]
    assert function["defer_loading"] is True
    published = convert_to_openai_tool(get_weather_tool)["function"]
    carried = {k: v for k, v in function.items() if k not in ("type", "defer_loading", "strict")}
    assert carried == published


def test_openai_declares_a_tool_no_group_holds_as_a_deferred_function_of_its_own() -> None:
    sent = _sent(bind_deferred_tools(_openai(), "openai", _TOOLS, _GROUPS))

    loose = [item for item in sent if item["type"] == "function"]
    assert [item["name"] for item in loose] == ["lonely_tool"]
    assert loose[0]["defer_loading"] is True


def test_every_deferred_openai_function_leaves_its_optional_parameters_optional() -> None:
    """Without the key the Responses API makes every parameter required (measured 2026-12-23).

    The library writes ``strict: false`` on the functions at the top of the list only: one
    inside a namespace would keep the implicit strict mode. The builder says it for both.
    """
    sent = _sent(bind_deferred_tools(_openai(), "openai", _TOOLS, _GROUPS))

    nested = [
        function for item in sent if item["type"] == "namespace" for function in item["tools"]
    ]
    loose = [item for item in sent if item["type"] == "function"]
    assert [function["name"] for function in nested + loose] == [
        "get_weather_tool",
        "create_reminder_tool",
        "lonely_tool",
    ]
    assert [function["strict"] for function in nested + loose] == [False, False, False]


@pytest.mark.parametrize("bounded", [False, True])
def test_a_group_names_the_tools_its_words_may_leave_out(bounded: bool) -> None:
    """What a model never reads of a group, it never searches (measured 2026-12-25).

    The memory group said what LIA remembers and nothing of the search in past discussions:
    asked for something said in one, the model searched the memories five times and answered
    that no trace of it was found.
    """
    memory = ToolGroup("memory", "What LIA remembers.", ("search_memories", "search_discussions"))

    assert group_announcement(memory, bounded=bounded) == (
        "What LIA remembers. Tools: search_memories, search_discussions."
    )


def test_words_that_say_each_tool_stand_alone_until_they_are_cut() -> None:
    said = ToolGroup("theme", "Read the theme. Set it.", ("get_theme", "set_theme"), True)
    wordy = ToolGroup("theme", "word " * 400, ("get_theme", "set_theme"), True)

    assert group_announcement(said, bounded=True) == "Read the theme. Set it."
    assert group_announcement(wordy) == ("word " * 400).strip()

    words, _, names = group_announcement(wordy, bounded=True).partition(" Tools: ")
    assert len(words) <= DEFERRED_TOOLS_GROUP_DESCRIPTION_MAX_CHARS and words.endswith("…")
    assert names == "get_theme, set_theme."


def test_names_that_do_not_fit_stop_between_two_names_and_say_it() -> None:
    """A personal MCP server brings the tools it wants, their names as long as it wants."""
    names = tuple(f"mcp_acme_list-every-open-order-{index:02d}" for index in range(60))
    server = ToolGroup("mcp_acme", "word " * 400, names, True)

    said = group_announcement(server, bounded=True)

    assert len(said) <= DEFERRED_TOOLS_GROUP_ANNOUNCEMENT_MAX_CHARS
    words, _, tail = said.partition(" Tools: ")
    assert words == " ".join(["word"] * (DEFERRED_TOOLS_GROUP_DESCRIPTION_MIN_CHARS // 5)) + "…"
    listed = tail.removesuffix(", ….").split(", ")
    assert listed == list(names[: len(listed)])
    assert 1 < len(listed) < len(names) and said.endswith(", ….")
    own_words = ToolGroup("orders", "Orders, bills and deliveries.", names)
    assert group_announcement(own_words).endswith(f"{names[-2]}, {names[-1]}.")


def test_a_domains_words_give_way_to_its_tools_names() -> None:
    """The mail domain's words said two more tools, and pushed two names out of the text."""
    names = tuple(f"act_on_the_mailbox_{index:02d}" for index in range(30))
    room = DEFERRED_TOOLS_GROUP_ANNOUNCEMENT_MAX_CHARS - len(f" Tools: {', '.join(names)}.")
    assert room < DEFERRED_TOOLS_GROUP_DESCRIPTION_MAX_CHARS
    mail = ToolGroup("email", "x" * DEFERRED_TOOLS_GROUP_DESCRIPTION_MAX_CHARS, names)

    words, _, listed = group_announcement(mail, bounded=True).partition(" Tools: ")

    assert listed == f"{', '.join(names)}."
    assert len(words) == room and words.endswith("x…")


@pytest.mark.parametrize(("over", "last"), [(0, "whole"), (1, "cut")])
def test_the_bound_holds_the_whole_text_to_the_character(over: int, last: str) -> None:
    room = DEFERRED_TOOLS_GROUP_ANNOUNCEMENT_MAX_CHARS - len("Words. Tools: first, .")
    group = ToolGroup("long", "Words.", ("first", "x" * (room + over)))

    said = group_announcement(group, bounded=True)

    whole = f"Words. Tools: first, {'x' * room}."
    assert said == (whole if last == "whole" else "Words. Tools: first, ….")
    assert len(whole) == DEFERRED_TOOLS_GROUP_ANNOUNCEMENT_MAX_CHARS


def test_openai_names_no_tool_the_turn_does_not_offer() -> None:
    group = (ToolGroup("weather", "Weather anywhere.", ("get_weather_tool", "missing_tool")),)

    namespace = _sent(bind_deferred_tools(_openai(), "openai", _TOOLS, group))[0]

    assert namespace["description"] == "Weather anywhere. Tools: get_weather_tool."


def test_openai_bounds_what_a_group_says() -> None:
    wordy = (ToolGroup("weather", "word " * 400, ("get_weather_tool",)),)

    description = _sent(bind_deferred_tools(_openai(), "openai", _TOOLS, wordy))[0]["description"]

    assert description == group_announcement(wordy[0], bounded=True)
    assert len(description) <= DEFERRED_TOOLS_GROUP_ANNOUNCEMENT_MAX_CHARS


def test_anthropic_leads_with_the_search_tool_never_deferred() -> None:
    sent = _sent(bind_deferred_tools(_anthropic(), "anthropic", _TOOLS, _GROUPS))

    assert sent[0] == {"type": ANTHROPIC_TOOL_SEARCH_TYPE, "name": ANTHROPIC_TOOL_SEARCH_NAME}
    assert all(item["defer_loading"] is True for item in sent[1:])
    assert [item["name"] for item in sent[1:]] == [t.name for t in _TOOLS]


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_what_is_bound_is_what_the_mechanism_declares(provider: str) -> None:
    """One declaration, two readers: a loop that cannot bind it itself sends the same specs."""
    llm = _openai() if provider == "openai" else _anthropic()
    mechanism = deferral_mechanism(provider)
    assert mechanism is not None

    assert mechanism.specs(_TOOLS, _GROUPS) == _sent(
        bind_deferred_tools(llm, provider, _TOOLS, _GROUPS)
    )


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
