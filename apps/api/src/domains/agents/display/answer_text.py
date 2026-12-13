"""What LIA wrote, as a surface that draws no card reads it: Markdown, or plain text.

An answer arrives in one of three shapes: Markdown, Markdown with the data cards appended under
it for the web (``display/card_collection.py``), or an HTML document (the ``html`` display
mode). A surface that draws no card reads the prose alone: Telegram draws its Markdown
(:func:`answer_markdown`), a person's own device reads plain text (:func:`answer_plain_text`).
Both go through this one door, so the two can never disagree on what an answer says.

Imports nothing of the display package at import time, so an ``infrastructure`` caller can
import it at module level (the rule of ``plain_text.py``).
"""

from __future__ import annotations

import re

from src.core.html_markdown import html_to_markdown, is_html_document

#: The root of the data cards appended under an answer (``display/card_collection.py``).
_CARDS_ROOT = re.compile(r"""<div\b[^>]*\bclass\s*=\s*["']lia-response-wrapper\b""", re.I)


def answer_markdown(content: str) -> str:
    """An answer as Markdown: an HTML document converted, its cards left out.

    Whether an answer IS a document has one reading (``is_html_document``);
    cards alone hold no prose, and draw nothing.

    Args:
        content: What LIA wrote.

    Returns:
        The Markdown a surface without cards reads.
    """
    if is_html_document(content):
        cards = _CARDS_ROOT.search(content)
        return html_to_markdown(content[: cards.start()] if cards else content).strip()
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

    Strategy (applied in order):

    1. Cut everything from the card injection point (``\\n\\n<div``) onwards.
    2. Cut from the first HTML **closing** tag onwards (``</div>``, ``</span>``…).
       The LLM writes Markdown — any ``</tag>`` is a leaked card fragment.
    3. Cut from the first HTML **opening** tag with attributes onwards
       (``<a href=…>``, ``<span class=…>``…).  Plain ``<b>`` without attributes
       is left alone (rare in practice, but safe).
    4. Strip remaining self-closing tags (``<img … />``, ``<br/>``).

    Args:
        text: Agent response text that may contain appended HTML cards.

    Returns:
        Clean text with HTML card blocks removed.
    """
    # 1. Remove full card block from the injection point.
    #    response_node injects: final_content + "\n\n" + <div class="lia-...">
    cleaned = re.sub(r"\n\n<div[\s>].*", "", text, flags=re.DOTALL)

    # 2. Remove from first closing tag onwards (orphaned card fragments).
    #    LLM text is Markdown — any </tag> is injected card HTML.
    cleaned = re.sub(r"</[a-zA-Z][a-zA-Z0-9]*\s*>.*", "", cleaned, flags=re.DOTALL)

    # 3. Remove from first opening tag with attributes onwards.
    #    Card components always have attributes: <a href="...">, <span class="...">.
    cleaned = re.sub(r"<[a-zA-Z][a-zA-Z0-9]*\s+[^>]*>.*", "", cleaned, flags=re.DOTALL)

    # 4. Remove self-closing tags (<img ... />, <br/>, <hr/>).
    cleaned = re.sub(r"<[a-zA-Z][^>]*/\s*>", "", cleaned)

    return cleaned.rstrip()
