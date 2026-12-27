"""Whether a page can be handed to the person in this run, and what the browser agent is told.

A page is taken from the card of the chat, which opens its live view (ADR-403). A run nobody
typed has nobody to take it, and a surface that draws no card (a messaging channel, an account
lived in by a model, a mailbox turn) has nothing to take it from (``chat_cards_reach_the_person``,
ADR-327). The browsing task decides it ONCE, before its loop starts, and the one decision reaches
both what the loop is offered and what it reads: ``browser_request_takeover_tool`` is bound, and
the prompt and the sign-in tool name a handover, only where one can happen (ADR-284: a prompt
promises only what the turn can run).

Production, 2026-12-26: the browsing task of an account lived in by a model, told by its prompt
to hand the page over at a sign-in, called the tool and was refused, a round spent on a tool its
run could never use. The tool keeps its own refusal, for a page that closed meanwhile.
"""

from __future__ import annotations

from functools import cache

from src.core.config import settings
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.agents.api.run_origin import chat_cards_reach_the_person
from src.domains.agents.context.runtime_context import LiaRuntimeContext

#: Told to the agent when no person can take a page in this run (technical English, ADR-256).
NO_PERSON_IN_THIS_RUN = (
    "No person can take the wheel in this run: stop, and report that this step needs the person."
)
NO_LIVE_VIEW_WHERE_THEY_WRITE = (
    "The person is writing from a surface that shows no card, hence no live view: a page is "
    "handed over in LIA's web chat only. Stop, and report that this step needs them there "
    "(they ask again from the web chat)."
)

#: The prompt's passages that name a handover, each a key of ``browser_handover_lines``.
_PASSAGES = ("boundary", "after_sign_in", "tool", "security", "report")

#: The passages that are whole list entries: each goes on a line of its own, at its list's
#: indentation, and leaves no line where no handover can happen.
_ENTRY_INDENT = {"tool": "", "report": "   "}


def handover_refusal(context: LiaRuntimeContext | None) -> str | None:
    """Why no page can be handed over in this run, as the agent is told; None when one can.

    Args:
        context: The run's context; None outside a run.

    Returns:
        The sentence the agent reads, or None when a person can take the page.
    """
    if (
        not settings.browser_takeover_enabled
        or context is None
        or context.is_automated_source
        or context.delivery_runtime_id is None
    ):
        return NO_PERSON_IN_THIS_RUN
    if not chat_cards_reach_the_person():
        return NO_LIVE_VIEW_WHERE_THEY_WRITE
    return None


@cache
def _lines() -> dict[str, str]:
    """Both versions of every passage (``browser_handover_lines``), read once."""
    return dict(parse_prompt_sections(read_prompt_file("browser_handover_lines"), 2))


def handover_prompt_vars(*, offered: bool) -> dict[str, str]:
    """What the browser agent's prompt says of a handover, where one can happen or none can.

    Args:
        offered: Whether ``browser_request_takeover_tool`` is bound in this run.

    Returns:
        One value per ``{handover_*}`` placeholder of ``browser_agent_prompt``.

    Raises:
        KeyError: When the lines file lacks a version of a passage.
    """
    version = "offered" if offered else "withheld"
    values: dict[str, str] = {}
    for passage in _PASSAGES:
        words = _lines()[f"{passage}_{version}"]
        if passage in _ENTRY_INDENT:
            words = f"\n{_ENTRY_INDENT[passage]}{words}" if words else ""
        values[f"handover_{passage}"] = words
    return values


__all__ = [
    "NO_LIVE_VIEW_WHERE_THEY_WRITE",
    "NO_PERSON_IN_THIS_RUN",
    "handover_prompt_vars",
    "handover_refusal",
]
