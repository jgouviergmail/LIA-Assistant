"""Guard: every bound a manifest declares reaches the loop's schema, and no word contradicts it.

The ReAct loop binds a tool's schema, never its manifest. On 2026-12-26 the loop asked
``get_files_tool`` for 50 results three times in production: the manifest declared the
tool's real cap (``drive_tool_default_max_results``, 20) and the planner was clamped to
it, but the docstring the loop reads said « max 50 ». The bound is now published from the
manifest by ONE door (``registry/bound_projection``, through ``ReactToolWrapper``), and a
number a tool's words give as a parameter's maximum or minimum must be the manifest's.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool

from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import ParameterSchema, ToolManifest
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.tools.react_tool_wrapper import ReactToolWrapper
from src.domains.agents.tools.tool_registry import ensure_tools_loaded, get_all_tools
from tests.unit.domains.agents.registry.catalogue_flags import enable_every_catalogue_flag

pytestmark = pytest.mark.unit

#: The JSON Schema keywords a bound may be published under, by constraint kind.
_KEYWORDS: dict[str, tuple[str, ...]] = {
    "minimum": ("minimum",),
    "maximum": ("maximum",),
    "min_length": ("minLength", "minItems"),
    "max_length": ("maxLength", "maxItems"),
}
_STATED_MAX = re.compile(r"\bmax(?:imum)?\b\s*[:=]?\s*(\d[\d_,]*)", re.IGNORECASE)
_STATED_MIN = re.compile(r"\bmin(?:imum)?\b\s*[:=]?\s*(\d[\d_,]*)", re.IGNORECASE)
_STATED_RANGE = re.compile(r"\((\d[\d_,]*)\s*-\s*(\d[\d_,]*)\b")


def _number(text: str) -> int:
    return int(text.replace("_", "").replace(",", ""))


def stated_bounds(text: str) -> dict[str, set[int]]:
    """The maxima and minima a parameter's words state, as numbers.

    Args:
        text: The parameter's words (its docstring line, its schema description).

    Returns:
        ``{"maximum": {...}, "minimum": {...}}``.
    """
    maxima = {_number(found) for found in _STATED_MAX.findall(text)}
    minima = {_number(found) for found in _STATED_MIN.findall(text)}
    for low, high in _STATED_RANGE.findall(text):
        minima.add(_number(low))
        maxima.add(_number(high))
    return {"maximum": maxima, "minimum": minima}


def _states(schema: dict[str, Any], keywords: tuple[str, ...], value: object) -> bool:
    if any(schema.get(keyword) == value for keyword in keywords):
        return True
    return any(
        isinstance(branch, dict) and _states(branch, keywords, value)
        for union in ("anyOf", "oneOf")
        for branch in schema.get(union, ())
    )


def _bounded(registry: AgentRegistry) -> Iterator[tuple[ToolManifest, ParameterSchema]]:
    for manifest in registry.list_tool_manifests():
        if manifest.mcp_origin is not None:
            continue
        for parameter in manifest.parameters:
            if any(constraint.kind in _KEYWORDS for constraint in parameter.constraints):
                yield manifest, parameter


def _catalogue(monkeypatch: pytest.MonkeyPatch) -> tuple[AgentRegistry, dict[str, BaseTool]]:
    enable_every_catalogue_flag(monkeypatch)
    registry = AgentRegistry()
    initialize_catalogue(registry)
    ensure_tools_loaded()
    return registry, get_all_tools()


def test_every_bound_of_a_manifest_is_published_where_the_loop_reads_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry, tools = _catalogue(monkeypatch)
    checked = 0
    missing: list[str] = []
    for manifest, parameter in _bounded(registry):
        tool = tools.get(manifest.name)
        if tool is None:
            continue
        bound = convert_to_openai_tool(ReactToolWrapper(original_tool=tool, manifest=manifest))
        properties = bound["function"]["parameters"].get("properties", {})
        if parameter.name not in properties:
            continue
        for constraint in parameter.constraints:
            keywords = _KEYWORDS.get(constraint.kind)
            if keywords is None:
                continue
            checked += 1
            if not _states(properties[parameter.name], keywords, constraint.value):
                missing.append(f"{manifest.name}.{parameter.name}:{constraint.kind}")

    assert checked > 100, "the catalogue's bounds were not read"
    assert not missing, f"A bound the loop never reads is a bound it will exceed: {missing}"


def test_no_word_of_a_tool_states_a_bound_its_manifest_contradicts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry, tools = _catalogue(monkeypatch)
    contradictions: list[str] = []
    for manifest, parameter in _bounded(registry):
        tool = tools.get(manifest.name)
        declared = {c.kind: c.value for c in parameter.constraints}
        words = [parameter.description or ""]
        if tool is not None:
            spec = convert_to_openai_tool(tool)["function"]
            line_start = f"{parameter.name}:"
            words += [
                line.strip()
                for line in str(spec.get("description", "")).splitlines()
                if line.strip().startswith(line_start)
            ]
            schema = spec["parameters"].get("properties", {}).get(parameter.name, {})
            words.append(str(schema.get("description", "")))
        stated = stated_bounds(" ".join(words))
        for kind in ("maximum", "minimum"):
            wrong = {n for n in stated[kind] if kind in declared and n != declared[kind]}
            if wrong:
                contradictions.append(
                    f"{manifest.name}.{parameter.name}: says {kind} {sorted(wrong)}, "
                    f"holds {declared[kind]}"
                )

    assert not contradictions, (
        "A tool's words state a bound the tool does not hold; the schema states the "
        f"real one, so write none: {contradictions}"
    )


@pytest.mark.parametrize(
    ("text", "maxima", "minima"),
    [
        ("max_results: Maximum results (default 10, max 50).", {50}, set()),
        ("Maximum calendars to return (default: 100, max: 250)", {250}, set()),
        ("Forecast days (1-5, default 3)", {5}, {1}),
        ("How many results; the published maximum is also the default.", set(), set()),
        ("Minimum slot duration in minutes (5-480, default 30)", {480}, {5}),
        ("Result ceiling, clamped to the setting.", set(), set()),
    ],
)
def test_what_words_state_as_a_bound(text: str, maxima: set[int], minima: set[int]) -> None:
    assert stated_bounds(text) == {"maximum": maxima, "minimum": minima}
