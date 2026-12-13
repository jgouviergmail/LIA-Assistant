"""Turning a served moment into the FRESH block the decision reads first.

The heartbeat's dynamic context is English — the person's own language is
applied when the message is WRITTEN, not when the decision is taken — so this
renders English, like ``wake_context.fresh_section`` beside it.

It lives in ``moments`` rather than in ``heartbeat`` because the vocabulary is
the moment's: the headline and the guidance come from the kind's spec, the lines
from its revalidation. The heartbeat only knows that something became true.
"""

from __future__ import annotations

from functools import cache
from typing import Any

from src.core.prompt_store import parse_prompt_sections, read_prompt_file

#: The versioned file this section is rendered from. Read by PATH (the shared
#: ``core.prompt_store`` reader, telephony's precedent) rather than through the
#: agents loader, so ``moments`` never imports ``agents``.
_PROMPT_NAME = "moment_fresh_prompt"

#: The kinds' lines file, which also holds what a block says of an object
#: carrying no headline or no guidance: no prose lives in this module (ADR-284).
_LINES_NAME = "moment_kind_lines"


def _fresh_template() -> str:
    """The FRESH block's text, with its ``{headline}`` and ``{guidance}``."""
    return read_prompt_file(_PROMPT_NAME).strip()


@cache
def _fallbacks() -> dict[str, str]:
    """The lines a block falls back on, read once per process."""
    lines = dict(parse_prompt_sections(read_prompt_file(_LINES_NAME), 2))
    return {"headline": lines["fallback.headline"], "guidance": lines["fallback.guidance"]}


def render_moment_section(moment: Any) -> str:
    """Render one served moment as the prompt's opening FRESH block.

    Args:
        moment: A ``ServedMoment`` — duck-typed so the heartbeat's schema module
            need not import the moments package to annotate its field.

    Returns:
        The block, always non-empty: the sweep woke for this, and a blank line
        would tell the model it was woken for nothing. Its facts are APPENDED,
        never formatted: a meeting title is third-party text, braces included.
    """
    fallbacks = _fallbacks()
    headline = str(getattr(moment, "headline", "") or fallbacks["headline"])
    guidance = str(getattr(moment, "guidance", "") or fallbacks["guidance"])
    lines = tuple(getattr(moment, "lines", ()) or ())
    body = "\n".join(f"  - {line}" for line in lines)
    fresh = _fresh_template().format(headline=headline, guidance=guidance)
    return f"{fresh}\n{body}" if body else fresh
