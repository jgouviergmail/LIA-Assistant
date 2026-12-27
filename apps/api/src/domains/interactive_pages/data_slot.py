"""The data element of a page: the host's to fill, never the writer's to type (ADR-370).

A page built on a dataset does not hold the data in its code. A writer asked to copy the
figures of thirteen documents into a page left most of them out (measured 2026-12-23), and
a page that carries a hundred kilobytes of data cannot be handed back to a writer to be
revised. So the writer writes ONE element, a data block no browser runs, holding a
placeholder; the page's own script reads it; and the host:

- fills it with the whole data once the page is written (``with_data``);
- takes the data out again before a writer reads the page (``without_data``), which is
  also how a revision finds the data the page already carries.

The data is JSON whose every ``<`` is written as an escape (``encoded``): nothing in it can
end the element or open a comment, whatever a document says, and ``JSON.parse`` reads it
back to the character.

A second element, a text block no browser runs either, is the writer's to say what its
page shows of the data (``declared``): the run of the page holds it to that, and a page
that says nothing is held to all of it (``interactive_pages.run_check``). It is an element
and not an attribute: what it holds is text up to the closing tag, with nothing to escape.

An element is found the way a browser finds it: the FIRST ``script`` whose ``id`` is the
one looked for, up to the first closing ``script`` tag. An opening tag is read over a
bounded span, so a page made of thousands of unclosed tags costs what its size costs
(ADR-326).
"""

from __future__ import annotations

import json
import re
from typing import Final

#: The ``id`` the page's script reads the data by.
DATA_ELEMENT_ID: Final = "lia-data"
#: What the writer leaves in the element, for the host to replace.
DATA_PLACEHOLDER: Final = "__LIA_DATA__"
#: The element as the writer is told to write it: a data block, which no browser runs and
#: no content policy refuses.
DATA_ELEMENT: Final = (
    f'<script type="application/json" id="{DATA_ELEMENT_ID}">{DATA_PLACEHOLDER}</script>'
)
#: The ``id`` of the element that says what the page shows of the data: a text block, which
#: no browser runs either (``<script type="text/plain">``).
SHOWS_ELEMENT_ID: Final = "lia-shows"
#: What that element holds for a page that shows a part of the data its own code chooses.
SHOWS_PART: Final = "part"

#: The longest opening tag looked at: a script tag's attributes are a few dozen characters.
_TAG_MAX_CHARS: Final = 300
_CLOSING: Final = re.compile(r"</script\b", re.IGNORECASE)


def _opening(element_id: str) -> re.Pattern[str]:
    """The opening tag of the ``script`` element that has one ``id``."""
    return re.compile(
        rf"<script\b[^>]{{0,{_TAG_MAX_CHARS}}}?\sid\s*=\s*([\"']?){re.escape(element_id)}\1"
        rf"(?=[\s>/])[^>]{{0,{_TAG_MAX_CHARS}}}>",
        re.IGNORECASE,
    )


_DATA_OPENING: Final = _opening(DATA_ELEMENT_ID)
_SHOWS_OPENING: Final = _opening(SHOWS_ELEMENT_ID)


def encoded(data: object) -> str:
    """Data as the text of the page's data element.

    Args:
        data: JSON values.

    Returns:
        Their JSON, in which no ``<`` is written: it cannot end the element nor open a
        comment inside it, and ``JSON.parse`` reads the same values back.
    """
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def _slot(source: str, opening: re.Pattern[str]) -> tuple[int, int] | None:
    """Where the text of one of the page's elements starts and ends, or None for no element."""
    found = opening.search(source)
    if found is None:
        return None
    closing = _CLOSING.search(source, found.end())
    return (found.end(), closing.start()) if closing is not None else None


def with_data(source: str, data: str) -> str | None:
    """A page with its data in its data element.

    Args:
        source: The page as written.
        data: The text to put in the element (``encoded``).

    Returns:
        The page, the text of its data element replaced whatever it held; None when the
        page has no data element, so nothing of it would read the data.
    """
    slot = _slot(source, _DATA_OPENING)
    if slot is None:
        return None
    start, end = slot
    return f"{source[:start]}{data}{source[end:]}"


def without_data(source: str) -> tuple[str, str | None]:
    """A page as its writer wrote it, and the data it carries.

    Args:
        source: A page, filled or not.

    Returns:
        The page with the placeholder back in its data element, and the text the element
        held; the page unchanged and None when it has no data element, or an element
        nobody filled.
    """
    slot = _slot(source, _DATA_OPENING)
    if slot is None:
        return source, None
    start, end = slot
    held = source[start:end]
    if held.strip() == DATA_PLACEHOLDER:
        return source, None
    return f"{source[:start]}{DATA_PLACEHOLDER}{source[end:]}", held


def declared(source: str) -> str | None:
    """What a page says it shows of its data.

    Args:
        source: A page, filled or not.

    Returns:
        The text of the page's declaration, as written; None for a page that declares
        nothing.
    """
    slot = _slot(source, _SHOWS_OPENING)
    if slot is None:
        return None
    start, end = slot
    return source[start:end].strip()
