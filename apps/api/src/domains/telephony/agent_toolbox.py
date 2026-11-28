"""The system tools a vendor's agent holds on a call, as the phone prompts name them (ADR-393).

An agent that phones ends the call with a tool, and — where its vendor has
one — hands an answering machine over to the vendor with another. Those tools
are the VENDOR's: their names differ from one vendor to the next, and one
vendor has no voicemail tool at all. A prompt promises only what the call can
run (ADR-284), so the four phone prompts name no tool themselves: each takes
the words below, rendered from what the vendor declares (:class:`AgentToolbox`).

The wording lives in a versioned lines file
(``prompts/v1/telephony_agent_toolbox_lines.txt``); this module only chooses a
family by what the agent holds and joins its lines.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from src.core.prompt_store import parse_prompt_sections, read_prompt_file


@dataclass(frozen=True, slots=True)
class AgentToolbox:
    """The system tools a vendor's agent holds on a call.

    Attributes:
        hang_up: The tool that ends the call.
        voicemail: The tool that hands an answering machine over to the vendor
            (which plays the message configured on its portal and ends the
            call), or None when the vendor has no such tool — the agent then
            hangs up, and no message is left.
    """

    hang_up: str
    voicemail: str | None


@dataclass(frozen=True, slots=True)
class ToolboxWords:
    """What a phone prompt says of the agent's system tools — one value per placeholder.

    Attributes:
        hang_up_tool: The name of the tool that ends the call.
        voicemail_handling: The body of the ``<voicemail_handling>`` block.
        voicemail_tool_line: The voicemail tool's line of the tool contract,
            WITH its line break — empty when the agent holds no such tool, so
            the contract lists exactly the tools the agent holds.
        voicemail_example: What the voicemail example shows.
    """

    hang_up_tool: str
    voicemail_handling: str
    voicemail_tool_line: str
    voicemail_example: str


@cache
def _lines() -> dict[str, str]:
    """The toolbox wording, from its lines file (immutable for the life of the process)."""
    return dict(parse_prompt_sections(read_prompt_file("telephony_agent_toolbox_lines"), 2))


def toolbox_words(toolbox: AgentToolbox) -> ToolboxWords:
    """Render what the phone prompts say of a vendor's system tools.

    Args:
        toolbox: The tools the vendor's agent holds.

    Returns:
        The words each phone prompt places in its own frame.
    """
    lines = _lines()
    family = "hang_up" if toolbox.voicemail is None else "detection"
    voicemail_tool = toolbox.voicemail or ""
    handling = "\n".join(
        lines[f"{family}_handling_{rank}"].format(
            hang_up_tool=toolbox.hang_up, voicemail_tool=voicemail_tool
        )
        for rank in (1, 2, 3)
    )
    signature = lines.get(f"{family}_signature")
    return ToolboxWords(
        hang_up_tool=toolbox.hang_up,
        voicemail_handling=handling,
        voicemail_tool_line=(
            signature.format(hang_up_tool=toolbox.hang_up, voicemail_tool=voicemail_tool) + "\n"
            if signature is not None
            else ""
        ),
        voicemail_example=lines[f"{family}_example"].format(
            hang_up_tool=toolbox.hang_up, voicemail_tool=voicemail_tool
        ),
    )


__all__ = ["AgentToolbox", "ToolboxWords", "toolbox_words"]
