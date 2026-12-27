"""The browser's written tool calls use the native schema the model is bound to."""

import ast
import re

import pytest

from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.tools import browser_page_tools, browser_tools


def _rendered(handover_offered: bool) -> str:
    """The prompt as a task renders it, where a page can be handed over or none can."""
    prompt_vars = browser_tools._browser_prompt_vars(
        None, "https://shop.example/a", handover_offered=handover_offered
    )
    return load_prompt("browser_agent_prompt", version="v1").format(
        current_datetime="2026-12-26", **prompt_vars
    )


def _documented_calls(handover_offered: bool = True) -> dict[str, set[str]]:
    prompt = _rendered(handover_offered)
    entries = re.findall(r"^- `(browser_\w+_tool)\(([^)]*)\)`:", prompt, flags=re.MULTILINE)
    assert entries, "the written browser tool inventory must be discoverable"
    return {
        name: {
            argument.split(":", 1)[0].strip() for argument in args.split(",") if argument.strip()
        }
        for name, args in entries
    }


@pytest.mark.parametrize("handover_offered", [True, False])
def test_prompt_covers_the_browser_subtools(handover_offered: bool) -> None:
    # The tools the task binds to the agent, never a guess from the module's names: where no
    # page can be handed over, the takeover is neither bound nor written (ADR-284).
    bound = {
        tool.name for tool in browser_page_tools.page_tools_for(handover_offered=handover_offered)
    }
    assert set(_documented_calls(handover_offered)) == bound


@pytest.mark.parametrize("name, documented", _documented_calls().items())
def test_every_written_argument_is_accepted_by_the_native_tool_schema(
    name: str, documented: set[str]
) -> None:
    tool = getattr(browser_page_tools, name)
    schema = tool.tool_call_schema
    assert not isinstance(schema, dict)
    assert documented == set(schema.model_fields)


def test_canonical_calls_validate_against_the_bound_tool_schema() -> None:
    prompt = _rendered(handover_offered=True)
    examples = re.findall(r"(browser_\w+_tool)\(([^)]*=.*?)\)", prompt)
    assert examples, "canonical tool calls must be exercised"
    for name, arguments in examples:
        call = ast.parse(f"{name}({arguments})", mode="eval").body
        assert isinstance(call, ast.Call)
        values = {arg.arg: ast.literal_eval(arg.value) for arg in call.keywords}
        tool = getattr(browser_page_tools, name)
        schema = tool.tool_call_schema
        assert not isinstance(schema, dict)
        schema.model_validate(values)
