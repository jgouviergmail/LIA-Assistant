"""The written reasoning of the two tool loops, asked for where it may be (ADR-310, amended).

A model that does not think on its own deliberates in writing: the ReAct loop and the
browser agent ask it for a ``<thought>`` block. The newer Claude generations think on
their own and may DECLINE a prompt that asks them to write their reasoning (HTTP 200, no
answer, category ``reasoning_extraction``): their prompt says nothing of it.

``llm_config_helper.may_write_its_reasoning`` says which case a slot is in. This module
renders the passages of a loop's prompt that follow from the answer: the instruction, its
worked example, and the output rule that names the tags. The rest of the prompt is one text
for every model, and with the instruction it is the text it was before, to the byte.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.agents.prompts.prompt_loader import PromptName, load_prompt

#: The prompts that carry the three places a scratchpad fills.
LoopPrompt = Literal["react_agent_prompt", "browser_agent_prompt"]


@dataclass(frozen=True)
class Scratchpad:
    """What a loop's prompt says of the written reasoning, ready for its three places.

    Attributes:
        rule: The instruction, its separator included; empty when nothing is asked.
        example: Its worked example, likewise.
        output: How the output rule begins: it names the tags, or it does not.
    """

    rule: str
    example: str
    output: str


@dataclass(frozen=True)
class _Passages:
    """Where one prompt's passages are kept.

    Attributes:
        rule: The file of the instruction.
        example: The file of its worked example.
        separator: What stands between a passage and the text after it.
        written: The keys of ``scratchpad_lines`` the output rule begins with when asked.
        native: Its keys when nothing is asked.
    """

    rule: PromptName
    example: PromptName
    separator: str
    written: tuple[str, ...]
    native: tuple[str, ...]


_PASSAGES: Final[dict[LoopPrompt, _Passages]] = {
    "react_agent_prompt": _Passages(
        rule="react_scratchpad_rule",
        example="react_scratchpad_example",
        separator="\n",
        written=("loop_written_wrap", "loop_written_findings"),
        native=("loop_native",),
    ),
    "browser_agent_prompt": _Passages(
        rule="browser_scratchpad_rule",
        example="browser_scratchpad_example",
        separator="\n\n",
        written=("browser_written",),
        native=("browser_native",),
    ),
}


def render_scratchpad(prompt: LoopPrompt, *, written: bool) -> Scratchpad:
    """The passages a loop's prompt carries for the model that runs it.

    Args:
        prompt: The prompt the passages belong to.
        written: Whether the model is asked to write its reasoning.

    Returns:
        The values of ``{scratchpad_rule}``, ``{scratchpad_example}`` and
        ``{scratchpad_output}``.
    """
    passages = _PASSAGES[prompt]
    lines = dict(parse_prompt_sections(read_prompt_file("scratchpad_lines"), 2))
    if not written:
        return Scratchpad(rule="", example="", output=_joined(lines, passages.native))
    return Scratchpad(
        rule=load_prompt(passages.rule).strip("\n") + passages.separator,
        example=load_prompt(passages.example).strip("\n") + passages.separator,
        output=_joined(lines, passages.written),
    )


def _joined(lines: dict[str, str], keys: tuple[str, ...]) -> str:
    return "\n".join(lines[key] for key in keys)


__all__ = ["LoopPrompt", "Scratchpad", "render_scratchpad"]
