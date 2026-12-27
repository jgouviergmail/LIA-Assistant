"""The ReAct loop's tools, grouped by LIA domain and bound deferred where the model defers (ADR-404)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.runnables import Runnable, RunnableBinding
from langchain_core.tools import BaseTool, StructuredTool
from langchain_openai import ChatOpenAI

from src.core.constants import (
    DEFERRED_TOOLS_UNOWNED_GROUP,
    DYNAMIC_CONTEXT_MARKER,
    EXECUTION_MODE_REACT,
)
from src.core.context import request_tool_manifests_ctx
from src.domains.agents.nodes import react_tool_binding
from src.domains.agents.nodes.initiative_prompt_parts import tool_purpose
from src.domains.agents.nodes.react_tool_binding import (
    bind_turn_tools,
    tool_groups,
    with_tool_groups,
)
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import manifests_for_mode
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
from src.infrastructure.llm.tool_deferral import namespace_name
from tests.unit.domains.agents.registry.catalogue_flags import enable_every_catalogue_flag

pytestmark = pytest.mark.unit

_WEATHER = DOMAIN_REGISTRY["weather"]


def _tool(name: str, description: str) -> BaseTool:
    def run(query: str = "") -> str:
        return query

    return StructuredTool.from_function(func=run, name=name, description=description)


def _manifest(name: str, agent: str, description: str, unit: str | None = None) -> Any:
    return SimpleNamespace(name=name, agent=agent, description=description, binding_unit=unit)


_CATALOGUE: list[tuple[str, str, str, str | None]] = [
    ("get_weather_tool", "weather_agent", "Read the weather now. Any place.", None),
    ("get_forecast_tool", "weather_agent", "Read the forecast.", None),
    ("get_theme_tool", "setting_agent", "Read the saved theme. More words.", "lia_layout"),
    ("set_theme_tool", "setting_agent", "Update the saved theme.", "lia_layout"),
    ("get_meetings_tool", "setting_agent", "Read the meeting settings.", "lia_meetings"),
    ("get_lia_profile_tool", "setting_agent", "Read the account profile.", None),
    ("run_probe_tool", "python_sandbox_agent", "Probe a running service. Then report.", None),
    ("end_probe_tool", "python_sandbox_agent", "Probe a running service. Then stop.", None),
    ("run_command_tool", "devops_agent", "Run a command on a server.", None),
    ("read_logs_tool", "devops_diagnostics_agent", "Read the platform's logs.", None),
]


@pytest.fixture
def tools() -> Iterator[list[BaseTool]]:
    """The turn's tools: their manifests say what they are for, their docstrings say less."""
    manifests = [_manifest(name, agent, desc, unit) for name, agent, desc, unit in _CATALOGUE]
    token = request_tool_manifests_ctx.set(manifests)
    try:
        yield [_tool(name, f"Run {name}.") for name, _agent, _desc, _unit in _CATALOGUE] + [
            _tool("orphan_tool", "A tool nobody declared. Its own words.")
        ]
    finally:
        request_tool_manifests_ctx.reset(token)


class TestTheGroups:
    def test_every_tool_lands_in_exactly_one_group(self, tools: list[BaseTool]) -> None:
        names = [name for group in tool_groups(tools) for name in group.tool_names]

        assert sorted(names) == sorted(tool.name for tool in tools)

    def test_a_domain_is_one_group_with_its_own_description(self, tools: list[BaseTool]) -> None:
        weather = next(group for group in tool_groups(tools) if group.name == "weather")

        assert weather.tool_names == ("get_weather_tool", "get_forecast_tool")
        assert weather.description == _WEATHER.description

    def test_a_domain_of_several_units_is_one_group_per_unit_beside_its_loose_tools(
        self, tools: list[BaseTool]
    ) -> None:
        groups = {group.name: group for group in tool_groups(tools)}

        assert groups["setting"].tool_names == ("get_lia_profile_tool",)
        assert groups["setting_lia_layout"].tool_names == ("get_theme_tool", "set_theme_tool")
        assert groups["setting_lia_meetings"].tool_names == ("get_meetings_tool",)
        # Described by what its tools are for: their manifests' first sentences.
        assert groups["setting_lia_layout"].description == (
            "setting (lia layout): Read the saved theme. Update the saved theme."
        )

    def test_a_qualified_family_joins_its_domain(self, tools: list[BaseTool]) -> None:
        """What the domain's words announce is what its group holds: a search loads it whole."""
        groups = {group.name: group for group in tool_groups(tools)}

        assert groups["devops"].tool_names == ("run_command_tool", "read_logs_tool")
        assert groups["devops"].description == DOMAIN_REGISTRY["devops"].description

    def test_the_tools_of_no_domain_are_said_by_what_they_are_for(
        self, tools: list[BaseTool]
    ) -> None:
        groups = {group.name: group for group in tool_groups(tools)}

        assert groups["python"].tool_names == ("run_probe_tool", "end_probe_tool")
        # Two tools of one purpose: it is said once.
        assert groups["python"].description == "Probe a running service."

    def test_only_words_made_of_every_tools_purpose_say_each_tool(
        self, tools: list[BaseTool]
    ) -> None:
        """A domain's own words say what it is for: they are never taken for a full list."""
        groups = {group.name: group for group in tool_groups(tools)}

        assert groups["setting_lia_layout"].says_every_tool is True
        assert groups["python"].says_every_tool is True
        assert groups["weather"].says_every_tool is False
        assert groups["setting"].says_every_tool is False

    def test_a_tool_nobody_declared_is_still_grouped(self, tools: list[BaseTool]) -> None:
        groups = {group.name: group for group in tool_groups(tools)}

        assert groups[DEFERRED_TOOLS_UNOWNED_GROUP].tool_names == ("orphan_tool",)
        assert groups[DEFERRED_TOOLS_UNOWNED_GROUP].description == "A tool nobody declared."

    def test_the_same_tools_give_the_same_groups(self, tools: list[BaseTool]) -> None:
        # The bytes of a frequent turn repeat, so the cached prefix holds.
        assert tool_groups(tools) == tool_groups(list(tools))
        assert [group.name for group in tool_groups(tools)][0] == "weather"


_PROMPT = f"Static rules.\n{DYNAMIC_CONTEXT_MARKER}\nToday is Monday."


class TestTheAnnouncement:
    def test_a_provider_without_groups_of_its_own_reads_them_before_the_marker(
        self, tools: list[BaseTool], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(react_tool_binding, "react_slot_provider", lambda: "anthropic")

        prompt = with_tool_groups(_PROMPT, tools, deferred=True)

        static, dynamic = prompt.split(DYNAMIC_CONTEXT_MARKER)
        assert "<ToolGroups>" in static
        lines = static.splitlines()
        assert f"- weather: {_WEATHER.description} Tools: get_weather_tool, get_forecast_tool." in (
            lines
        )
        assert (
            "- setting_lia_layout: setting (lia layout): Read the saved theme. "
            "Update the saved theme."
        ) in lines
        assert "Today is Monday." in dynamic and "ToolGroups" not in dynamic

    def test_a_prompt_without_a_marker_ends_with_them(
        self, tools: list[BaseTool], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(react_tool_binding, "react_slot_provider", lambda: "anthropic")

        prompt = with_tool_groups("Static rules only.", tools, deferred=True)

        assert prompt.startswith("Static rules only.\n\n")
        assert "<ToolGroups>" in prompt

    @pytest.mark.parametrize(("provider", "deferred"), [("openai", True), ("anthropic", False)])
    def test_nothing_is_announced_where_it_is_not_needed(
        self,
        tools: list[BaseTool],
        monkeypatch: pytest.MonkeyPatch,
        provider: str,
        deferred: bool,
    ) -> None:
        monkeypatch.setattr(react_tool_binding, "react_slot_provider", lambda: provider)

        assert with_tool_groups(_PROMPT, tools, deferred=deferred) == _PROMPT


def _sent(bound: Runnable[Any, Any]) -> list[dict[str, Any]]:
    assert isinstance(bound, RunnableBinding)
    sent: list[dict[str, Any]] = bound.kwargs["tools"]
    return sent


class TestTheBinding:
    def _llm(self) -> ChatOpenAI:
        return ChatOpenAI(
            model="any-model", api_key="key-for-a-local-build", use_responses_api=True
        )

    def test_an_eager_turn_binds_every_tool_as_it_always_did(self, tools: list[BaseTool]) -> None:
        sent = _sent(bind_turn_tools(self._llm(), tools, deferred=False))

        assert [item["function"]["name"] for item in sent] == [tool.name for tool in tools]

    def test_a_deferred_turn_binds_the_groups_and_the_search(
        self, tools: list[BaseTool], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(react_tool_binding, "react_slot_provider", lambda: "openai")

        sent = _sent(bind_turn_tools(self._llm(), tools, deferred=True))

        assert sent[-1] == {"type": "tool_search"}
        assert [item["name"] for item in sent if item["type"] == "namespace"][:2] == [
            "lia_weather",
            "lia_setting",
        ]

    @pytest.mark.parametrize("provider", ["openai", "anthropic"])
    def test_every_tool_of_the_real_catalogue_is_said_before_it_is_loaded(
        self, provider: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """By its purpose or by its name, whatever the provider: LIA's own catalogue, whole.

        Two providers show a group in two places, and only what they show is searched.
        """
        monkeypatch.setattr(react_tool_binding, "react_slot_provider", lambda: provider)
        enable_every_catalogue_flag(monkeypatch)
        registry = AgentRegistry()
        initialize_catalogue(registry)
        manifests = manifests_for_mode(registry.list_tool_manifests(), EXECUTION_MODE_REACT)
        purposes = {manifest.name: tool_purpose(manifest.description) for manifest in manifests}
        token = request_tool_manifests_ctx.set(manifests)
        try:
            offered = [_tool(manifest.name, manifest.description) for manifest in manifests]
            groups = tool_groups(offered)
            if provider == "openai":
                sent = _sent(bind_turn_tools(self._llm(), offered, deferred=True))
                shown = {item["name"]: item["description"] for item in sent if "tools" in item}
                said = {group.name: shown[namespace_name(group.name)] for group in groups}
            else:
                lines = with_tool_groups("", offered, deferred=True).splitlines()
                said = {
                    group.name: next(line for line in lines if line.startswith(f"- {group.name}: "))
                    for group in groups
                }
        finally:
            request_tool_manifests_ctx.reset(token)

        unsaid = [
            name
            for group in groups
            for name in group.tool_names
            if name not in re.findall(r"\w+", said[group.name])
            and purposes[name] not in said[group.name]
        ]
        assert len(manifests) > 300, "the flags no longer load the whole catalogue"
        assert unsaid == []

    def test_a_provider_without_a_mechanism_falls_back_to_eager_and_says_so(
        self, tools: list[BaseTool], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(react_tool_binding, "react_slot_provider", lambda: "deepseek")

        sent = _sent(bind_turn_tools(self._llm(), tools, deferred=True))

        assert all(item["type"] == "function" for item in sent)
        assert len(sent) == len(tools)
