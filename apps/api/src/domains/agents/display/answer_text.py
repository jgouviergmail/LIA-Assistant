"""What LIA wrote, as a surface that draws no card reads it: Markdown, or plain text.

An answer arrives as Markdown or as an HTML document (the ``html`` display mode), and the
HOST writes blocks of its own into it for the web: the data cards under it
(``display/card_collection.py``), the map BEFORE a place list (``display/places_position``),
a medium where the model placed it (``display/components/media_block``). A surface that
draws no card reads the prose alone: Telegram draws its Markdown, an e-mail renders it
(:func:`answer_markdown`), a person's own device reads plain text
(:func:`answer_plain_text`). All go through this one door, so they can never disagree on
what an answer says.

The host's blocks are left out WHEREVER they stand, each whole, by the root the host
itself writes (measured 2026-12-23 on the real renderers: read as cards « under » the
answer, a map leading it reduced the answer to a rule, and a placed medium cut everything
after it). What is left is the model's own words, where code is shown as typed: a tag
inside a code block or span is no markup, and cuts nothing.

Imports nothing of the display package at import time, so an ``infrastructure`` caller can
import it at module level (the rule of ``plain_text.py``).
"""

from __future__ import annotations

import re

from src.core.html_markdown import html_to_markdown, is_html_document
from src.domains.shared.markdown_literal import code_segments

#: The root of a block the HOST wrote into an answer, as the host writes it (its class
#: first): the rule above the cards, the cards' wrapper — the place map is one —, a
#: placed medium. Group 1 is set for a root that holds content and must be closed.
_HOST_ROOT = re.compile(
    r"""<hr\s+class\s*=\s*["']lia-response-separator["'][^>]{0,200}>"""
    r"""|<(div)\s+class\s*=\s*["'](?:lia-response-wrapper|lia-media)(?=["'\s])""",
    re.I,
)
_DIV_TAG = re.compile(r"<(/?)div\b", re.I)


def _block_end(content: str, inside: int) -> int | None:
    """Where the host's block opened before ``inside`` ends; None when it never closes
    (the answer then ends where the block opens).

    The host escapes every value it writes, so a ``<div`` inside its block is a tag.
    """
    depth = 1
    for tag in _DIV_TAG.finditer(content, inside):
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            closed = content.find(">", tag.end())
            return None if closed == -1 else closed + 1
    return None


def _without_block(content: str, start: int, end: int) -> tuple[str, int]:
    """Take one block out; alone on its line, its line goes with it.

    Returns:
        The content without the block, and where the reading resumes in it.
    """
    line_start = content.rfind("\n", 0, start) + 1
    line_end = content.find("\n", end)
    alone = (
        not content[line_start:start].strip()
        and not (content[end:] if line_end == -1 else content[end:line_end]).strip()
    )
    if alone:
        start, end = line_start, len(content) if line_end == -1 else line_end + 1
    return content[:start] + content[end:], start


def _without_host_blocks(content: str) -> str:
    """The answer without the blocks the host wrote into it, wherever they stand."""
    position = 0
    removed = False
    while (root := _HOST_ROOT.search(content, position)) is not None:
        end = root.end() if root.group(1) is None else _block_end(content, root.end())
        # Never closed (a stream cut inside a card): the answer ends where it opens —
        # what follows a block cut short was never words.
        content, position = _without_block(
            content, root.start(), len(content) if end is None else end
        )
        removed = True
    return content.strip() if removed else content


def answer_markdown(content: str) -> str:
    """An answer as Markdown: the host's blocks left out, an HTML document converted.

    Whether an answer IS a document has one reading (``is_html_document``);
    cards alone hold no prose, and draw nothing.

    Args:
        content: What LIA wrote.

    Returns:
        The Markdown a surface without cards reads.
    """
    content = _without_host_blocks(content)
    if is_html_document(content):
        return html_to_markdown(content).strip()
    return strip_html_cards(content)


def answer_plain_text(content: str) -> str:
    """An answer as plain text: its prose, no card, no mark, lines kept.

    Args:
        content: What LIA wrote.

    Returns:
        The text a device that renders nothing reads, or says aloud.
    """
    from src.domains.agents.display.plain_text import markdown_to_plain_text

    return markdown_to_plain_text(answer_markdown(content))


def strip_html_cards(text: str) -> str:
    """
    Remove HTML card blocks from agent response text.

    The response_node injects HTML cards (weather widgets, email cards,
    contact cards, etc.) at the end of the LLM response for the web frontend.
    These are useless where no card is drawn — strip them before sending.

    Strategy, on the PROSE of the answer — code is shown as typed, so nothing inside a
    code block or span is read as markup (:func:`~src.domains.shared.markdown_literal.code_segments`):

    1. Cut everything from the card injection point (``\\n\\n<div``) onwards.
    2. Cut from the first HTML **closing** tag onwards (``</div>``, ``</span>``…).
       The LLM writes Markdown — any ``</tag>`` in its prose is a leaked card fragment.
    3. Cut from the first HTML **opening** tag with attributes onwards
       (``<a href=…>``, ``<span class=…>``…).  Plain ``<b>`` without attributes
       is left alone (rare in practice, but safe).
    4. Strip remaining self-closing tags (``<img … />``, ``<br/>``).

    Args:
        text: Agent response text that may contain appended HTML cards.

    Returns:
        Clean text with HTML card blocks removed.
    """
    kept: list[str] = []
    position = 0
    for start, end in (*code_segments(text), (len(text), len(text))):
        prose = text[position:start]
        cut = _cut_of(prose)
        if cut is not None:
            prose = prose[:cut]
        # 4. Remove self-closing tags (<img ... />, <br/>, <hr/>).
        kept.append(_SELF_CLOSING.sub("", prose))
        if cut is not None:
            break
        kept.append(text[start:end])
        position = end
    return "".join(kept).rstrip()


#: Where a prose ends for a surface without cards (rules 1 to 3 of :func:`strip_html_cards`):
#: the card injection point, a closing tag, an opening tag carrying attributes.
_PROSE_ENDS = (
    re.compile(r"\n\n<div[\s>]"),
    re.compile(r"</[a-zA-Z][a-zA-Z0-9]*\s*>"),
    re.compile(r"<[a-zA-Z][a-zA-Z0-9]*\s+[^>]*>"),
)
_SELF_CLOSING = re.compile(r"<[a-zA-Z][^>]*/\s*>")


def _cut_of(prose: str) -> int | None:
    """Where the prose of an answer stops being words; None when it never does."""
    found = [match.start() for pattern in _PROSE_ENDS if (match := pattern.search(prose))]
    return min(found) if found else None
