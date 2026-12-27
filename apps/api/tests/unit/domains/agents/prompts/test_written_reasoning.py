"""A prompt asks for written reasoning only where the slot's model may be asked (ADR-310, amended).

Measured on 2026-12-22. The ReAct prompt asked every model to wrap its reasoning in ``<thought>``
blocks. Opus 5.6 declined the loop's own request 3 times out of 3 (``stop_reason: refusal``,
category ``reasoning_extraction``) and answered it 2 times out of 2 without that instruction. The
generation in service declines it too, now and then: Haiku 5.5 answered nothing to 24 calls of the
loop out of 869 since 2026-12-07, most often the last one, which writes the findings.

The newer Claude generations think on their own, so for them the instruction is worth nothing.
Every other model keeps the prompt it had, to the byte.
"""

from __future__ import annotations

import ast
import difflib
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from src.core.prompt_layout import DYNAMIC_CONTEXT_MARKER
from src.domains.agents.nodes import react_prompt
from src.domains.agents.nodes.react_final_message import SCRATCHPAD_TAG
from src.domains.agents.nodes.react_prompt import build_bound_system_prompt, build_system_prompt
from src.domains.agents.prompts.prompt_loader import PROMPTS_DIR, load_prompt
from src.domains.agents.tools import browser_tools

pytestmark = pytest.mark.unit

_STATE: dict[str, Any] = {
    "personality_instruction": "friendly",
    "user_timezone": "Asia/Tokyo",
    "user_language": "fr",
}
_PLACEHOLDER_RE = re.compile(r"(?<!\{)\{([a-zA-Z_][a-zA-Z0-9_]*)\}(?!\})")

#: A slot whose model may decline to write its reasoning and thinks on its own, then the same
#: model with its thinking off, then a model that declines nothing.
DECLINES = {
    "provider": "anthropic",
    "model": "claude-haiku-5-5",
    "reasoning_effort": {"level": "low"},
}
THINKING_OFF = {**DECLINES, "reasoning_effort": {"level": "none"}}
DECLINES_NOTHING = {
    "provider": "openai",
    "model": "gpt-5.6",
    "reasoning_effort": {"level": "low"},
}


@pytest.fixture
def slot() -> Iterator[dict[str, Any]]:
    """What the administrator stored for every slot: filled by the test."""
    stored: dict[str, Any] = {}
    with patch(
        "src.domains.llm_config.cache.LLMConfigOverrideCache.get_override",
        side_effect=lambda _slot: dict(stored),
    ):
        yield stored


def _loop(written: bool) -> str:
    return build_system_prompt(_STATE, written_reasoning=written)  # type: ignore[arg-type]


async def _bound_loop() -> str:
    with patch.object(react_prompt, "is_capability_enabled", AsyncMock(return_value=False)):
        return await build_bound_system_prompt(_STATE, [])  # type: ignore[arg-type]


def _browser() -> str:
    prompt_vars = browser_tools._browser_prompt_vars(
        None, "https://shop.example/a", handover_offered=True
    )
    return load_prompt("browser_agent_prompt").format(current_datetime="now", **prompt_vars)


def _changed(before: str, after: str) -> tuple[list[str], list[str]]:
    """The lines ``after`` lost and gained, in order."""
    lines = list(difflib.ndiff(before.splitlines(), after.splitlines()))
    return [x[2:] for x in lines if x[0] == "-"], [x[2:] for x in lines if x[0] == "+"]


class TestTheLoopsPrompt:
    @pytest.fixture(autouse=True)
    def _at_one_instant(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Two renderings are compared here, and the hour is written to the microsecond."""
        monkeypatch.setattr(react_prompt, "get_current_datetime_context", lambda *_: "now")

    def test_a_model_that_may_be_asked_reads_the_three_passages(self) -> None:
        prompt = _loop(written=True)

        assert "- SCRATCHPAD PROTOCOL: Inside <thought>, enforce this micro-structure" in prompt
        assert "Generated Agent Output:\n<thought>\nGOAL: Verify feasibility" in prompt
        assert (
            "inside <thought>...</thought> tags.\n- Outside the tags, output findings as" in prompt
        )

    def test_a_model_that_may_decline_it_reads_no_trace_of_it(self) -> None:
        prompt = _loop(written=False)

        assert f"{SCRATCHPAD_TAG}>" not in prompt.lower()
        assert "scratchpad" not in prompt.lower() and "tags" not in prompt.lower()

    def test_only_those_passages_differ(self) -> None:
        """The rest of the doctrine — the ladder, the declaration, the findings' form — is the
        same text for every model."""
        lost, gained = _changed(_loop(written=True), _loop(written=False))

        assert [line.split(":")[0].strip() for line in lost] == [
            "- SCRATCHPAD PROTOCOL",
            "* GOAL",
            "* EVIDENCE",
            "* GAPS",
            "* NEXT_OP",
            "<thought>",
            "GOAL",
            "EVIDENCE",
            "GAPS",
            "NEXT_OP",
            "</thought>",
            "- Wrap all internal reasoning, loop planning, and observations inside "
            "<thought>...</thought> tags.",
            "- Outside the tags, output findings as structured key-value pairs or compact bullet "
            "points (Entity, Value, Source tool, Inferred assumptions).",
        ]
        assert gained == [
            "- Output findings as structured key-value pairs or compact bullet points (Entity, "
            "Value, Source tool, Inferred assumptions)."
        ]

    def test_the_rules_and_the_example_stay_joined_where_a_passage_left(self) -> None:
        prompt = _loop(written=False)

        assert "query immediately.\n- AMBIGUITY RESOLUTION:" in prompt
        assert "Generated Agent Output:\n- Target Event: Lunch with Thomas" in prompt
        assert "Therefore:\n- Output findings as" in prompt

    @pytest.mark.parametrize("written", [True, False])
    def test_no_placeholder_survives(self, written: bool) -> None:
        assert not _PLACEHOLDER_RE.findall(_loop(written=written))

    def test_a_caller_that_says_nothing_asks_for_nothing(self) -> None:
        """The conservative prompt, as for the computation block: every model accepts it."""
        assert build_system_prompt(_STATE) == _loop(written=False)  # type: ignore[arg-type]


class TestTheSlotDecides:
    @pytest.mark.parametrize(
        ("stored", "asked"),
        [(DECLINES, False), (THINKING_OFF, True), (DECLINES_NOTHING, True)],
        ids=["declines-and-thinks", "thinking-off", "declines-nothing"],
    )
    async def test_the_turns_prompt_follows_the_model_of_the_loop(
        self, slot: dict[str, Any], stored: dict[str, Any], asked: bool
    ) -> None:
        slot.update(stored)

        assert (f"<{SCRATCHPAD_TAG}>" in await _bound_loop()) is asked

    @pytest.mark.parametrize(
        ("stored", "asked"),
        [(DECLINES, False), (THINKING_OFF, True), (DECLINES_NOTHING, True)],
        ids=["declines-and-thinks", "thinking-off", "declines-nothing"],
    )
    def test_the_browser_agents_prompt_follows_its_own(
        self, slot: dict[str, Any], stored: dict[str, Any], asked: bool
    ) -> None:
        slot.update(stored)

        assert (f"<{SCRATCHPAD_TAG}>" in _browser()) is asked


class TestTheBrowserAgentsPrompt:
    def test_a_model_that_may_be_asked_reads_the_three_passages(self, slot: dict[str, Any]) -> None:
        slot.update(DECLINES_NOTHING)
        prompt = _browser()

        assert "same page.\n\nPre-Action Deliberative Block:\nPrecede every tool call" in prompt
        assert "</thought>\n\nTool Inventory and Interfaces:" in prompt
        assert "</edge_cases_and_contingency>\n\n<canonical_examples>\nExample 1:" in prompt
        assert "</canonical_examples>\n\n<output_specifications>" in prompt
        assert (
            "Write the `<thought>...</thought>` block, then make ONE tool call through the tool "
            "interface, and nothing else." in prompt
        )

    def test_a_model_that_may_decline_it_reads_no_trace_of_it(self, slot: dict[str, Any]) -> None:
        slot.update(DECLINES)
        prompt = _browser()

        assert "thought>" not in prompt and "Deliberative" not in prompt
        assert "canonical_examples" not in prompt, "they show the block of each turn, nothing else"
        assert "same page.\n\nTool Inventory and Interfaces:" in prompt
        assert "</edge_cases_and_contingency>\n\n<output_specifications>" in prompt
        assert "Turns:\nMake ONE tool call through the tool interface, and nothing else." in prompt
        static, _marker, _context = prompt.partition(DYNAMIC_CONTEXT_MARKER)
        assert _marker and not re.search(r"\n{3,}", static), "a passage left a hole"

    def test_only_those_passages_differ(self, slot: dict[str, Any]) -> None:
        slot.update(DECLINES_NOTHING)
        asked = _browser()
        slot.update(DECLINES)
        lost, gained = _changed(asked, _browser())

        assert len(gained) == 1 and gained[0].startswith("Make ONE tool call")
        assert lost[0] == "Pre-Action Deliberative Block:" and lost[-1].startswith("Write the")
        assert not [line for line in lost if line.startswith("- `browser_")], "no tool was lost"

    @pytest.mark.parametrize("stored", [DECLINES, THINKING_OFF])
    def test_no_placeholder_survives(self, slot: dict[str, Any], stored: dict[str, Any]) -> None:
        slot.update(stored)

        assert not re.findall(r"\{scratchpad_\w+\}", _browser())


#: A block of its own for the model's reasoning, whatever its name.
_ASKS_FOR_REASONING = re.compile(
    r"</?(thoughts?|thinking|reasoning|scratchpad|reflection|rationale|inner_monologue)>",
    re.IGNORECASE,
)


def test_no_other_prompt_asks_a_model_to_write_its_reasoning_in_a_block() -> None:
    """The instruction lives in the fragments the slot's model chooses, and nowhere else: written
    into a prompt again, it would reach the models that decline it."""
    asking = {
        path.stem
        for path in PROMPTS_DIR.glob("v*/*.txt")
        if _ASKS_FOR_REASONING.search(path.read_text(encoding="utf-8"))
    }

    assert asking == {
        "react_scratchpad_rule",
        "react_scratchpad_example",
        "browser_scratchpad_rule",
        "browser_scratchpad_example",
        "scratchpad_lines",
    }


def _called_name(call: ast.Call) -> str:
    function = call.func
    return function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", "")


def test_a_bench_says_which_family_it_renders_the_loops_prompt_for() -> None:
    """Left out, the argument renders the text without the instruction: a bench would conclude on
    a prompt production does not send the family it asks."""
    scripts = Path(__file__).parents[5] / "scripts"
    calls = [
        (path.relative_to(scripts).as_posix(), {keyword.arg for keyword in node.keywords})
        for path in sorted(scripts.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and _called_name(node) == "build_system_prompt"
    ]

    assert len(calls) >= 5, "the guard reads no bench any more"
    assert [path for path, named in calls if "written_reasoning" not in named] == []
