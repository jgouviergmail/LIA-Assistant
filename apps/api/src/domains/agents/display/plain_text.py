"""Rich assistant content → plain text, for surfaces that cannot render markup.

The assistant's reply is authored as *rich* content: an HTML document wrapped
in ``<div class="lia-response">`` when the user's display mode is ``html``,
server-rendered data cards and interactive widgets appended post-LLM, Markdown
otherwise. Every surface that renders the text verbatim — the TTS engine, FCM
push bodies (the service worker passes ``body`` straight to
``showNotification``), toast previews, plain-text channels — must flatten that
markup first, or the user hears tags read aloud and reads ``<div
class="lia-response">`` on their lock screen.

This module re-exports the shared *detection* half from ``core.markup_detection``:
:func:`html_to_text` ends with ``re.sub(r"<[^<>]+>", "", text)``,
which would happily delete ``"< 5 and y >"`` from the prose
``"x < 5 and y > 3"``. Stripping therefore runs only when genuine HTML element
tags are present, so the helpers are safe to apply unconditionally at any
entry point.

``html_to_text`` is imported lazily so this module keeps no import-time
dependency on the display package — that is what lets ``infrastructure``
callers import it at module level without inverting the layer graph.

It owns the MARKDOWN half for the same reason. A surface that renders neither
vocabulary renders both literally, and the two arrive together: a HITL
confirmation is Markdown written by our own renderer around a value that may be
HTML written by a mail client. :func:`markdown_to_plain_text` runs both, in that
order, and is the ONE door for such a surface — a ticket comment, where
``**Titre**`` and ``<br/>`` were read out exactly as typed (ADR-276, lot 13).
"""

import re

from src.core.constants import MARKDOWN_SPAN_MAX_CHARS
from src.core.markup_detection import ICON_SPAN_RE
from src.core.markup_detection import looks_like_html as looks_like_html
from src.domains.shared.markdown_literal import read_as_markdown

#: The icon-span rule, read through its one home (``core/markup_detection``)
#: under the name this module's readers and its differential test know.
_ICON_SPAN_RE = ICON_SPAN_RE


def strip_html_if_markup(text: str) -> str:
    """Strip HTML to readable plain text, but only when markup is present.

    A no-op on Markdown and plain prose, so it is safe to apply unconditionally
    at any surface entry point without mangling normal replies.

    Icon spans are dropped whole beforehand — their text is a font ligature
    name, not content (see :data:`_ICON_SPAN_RE`).

    Args:
        text: Assistant content, possibly HTML.

    Returns:
        The text with markup flattened, or the input unchanged when it carries
        no recognised HTML element tag.
    """
    if not text or not looks_like_html(text):
        return text
    from src.domains.agents.display.components.base import html_to_text

    return html_to_text(_ICON_SPAN_RE.sub(" ", text), preserve_links=False)


#: Every span a rule below PAIRS — a link label and its target, an emphasis, a
#: code span — is bounded by ``MARKDOWN_SPAN_MAX_CHARS`` (ADR-326). An unbounded
#: lazy span made each opening mark rescan the whole rest of the text: 30 KB of
#: « *a » cost 3.6 s, 120 KB of « [a](http://x » 9 s, on the event loop. Under
#: the bound the rules accept exactly what they accepted (proved on every short
#: string of each rule's alphabet, ``test_flatteners_differential.py``); past
#: it a span keeps its marks and reads as prose.
_SPAN = MARKDOWN_SPAN_MAX_CHARS
#: ``[label](url)`` — the label is what a reader needs, the URL what they lose.
#: The target must be an http(s) URL with no space in it: ``[le devis](voir
#: plus bas)`` is prose, and flattening it would invent a link that is not one.
_MD_LINK_RE = re.compile(rf"\[([^\]]{{1,{_SPAN}}})\]\((https?://[^)\s]{{1,{_SPAN}}})\)")
#: A fenced block's delimiter line, with or without a language tag.
_MD_FENCE_RE = re.compile(r"^[ \t]*(?:```|~~~)[^\n]*\n?", re.MULTILINE)
#: Emphasis, which always comes in pairs: bold, italic, strike-through, code.
#: ``_`` is deliberately absent — in the text these surfaces carry it lives
#: inside identifiers (``run_id``, ``in_progress``) far more often than around
#: emphasis, and stripping it there would corrupt the value being confirmed.
_MD_EMPHASIS_RE = re.compile(rf"(\*\*|\*|~~|`)(?=\S)(.{{1,{_SPAN}}}?)(?<=\S)\1", re.DOTALL)
#: A heading's leading hashes, and a blockquote's mark.
_MD_HEADING_RE = re.compile(r"^[ \t]*#{1,6}[ \t]+", re.MULTILINE)
_MD_QUOTE_RE = re.compile(r"^[ \t]*>[ \t]?", re.MULTILINE)
#: An unordered list marker. A bullet REPLACES it rather than being dropped: a
#: list with no mark at all reads as prose that lost its punctuation.
_MD_BULLET_RE = re.compile(r"^([ \t]*)[-*+][ \t]+", re.MULTILINE)
#: A table's delimiter row (``|---|:--:|``). The header and the rows are data a
#: reader wants; this line only tells a renderer where the head stops, and it
#: must go BEFORE the bullet rule, which would read its dashes as a list.
#:
#: Written so that no blank can belong to two neighbouring classes (ADR-326):
#: the former ``[ \t]*(\|[ \t]*:?-*:?[ \t]*)*`` let the blanks of an EMPTY cell
#: be split between the cell's two runs, and a row of n empty cells that fails
#: at its end was retried 2^n ways — 51 characters of « --| | | … x » cost 4.5 s
#: (exponential, measured 2026-09-30). Here a cell's dashes are entered only
#: when one is there (the ``(?=[:\-])`` guard), so each blank has one owner.
#: Same language, proved on every string up to 8 characters of the row's alphabet.
_MD_TABLE_RULE_RE = re.compile(
    r"^[ \t]*(?:\|[ \t]*)?:?-{2,}:?[ \t]*(?:\|[ \t]*(?:(?=[:\-])(?::?-*:?)[ \t]*)?)*$\n?",
    re.MULTILINE,
)
#: Three line breaks or more — a gap nothing renders and every surface shows.
_MD_BLANK_RUN_RE = re.compile(r"\n{3,}")
#: ``<br>`` in any spelling: a line break someone wrote as markup.
_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)


def markdown_links_to_plain(text: str) -> str:
    """Convert markdown links to "label (url)" for surfaces without markdown.

    FCM push bodies and Telegram (HTML parse_mode with escaping) would render
    raw markdown syntax; this keeps appended source links readable there
    (ADR-131). Chat archive and SSE keep the original markdown.

    Args:
        text: Content, possibly containing markdown links.

    Returns:
        The text with every markdown link flattened to "label (url)".
    """
    return _MD_LINK_RE.sub(r"\1 (\2)", text)


def markdown_to_plain_text(text: str) -> str:
    """Flatten Markdown *and* HTML into text a bare surface can render.

    For a surface that renders neither vocabulary — a ticket comment is a
    paragraph of escaped text — and where both arrive: LIA's own words are
    Markdown, and the value inside a HITL confirmation may be HTML written by
    somebody else's mail client. Line structure is PRESERVED (such a surface
    honours newlines); only the marks go.

    Order is load-bearing. ``<br/>`` becomes a real break BEFORE the HTML
    stripper runs, since a text whose only markup is ``<br/>`` would otherwise
    be flattened onto one line; the fences go before the emphasis, so a code
    fence's language tag is never mistaken for content; a table's delimiter row
    goes before the bullet rule, which would otherwise read its dashes as a
    list; the emphasis pass runs twice, because a nested pair (``**a `b`**``)
    only becomes a pair of its own once the outer one is gone. Character
    references are read as the chat reads them (``read_as_markdown``): a
    valid one outside code is its character — a value drawn as itself
    (``markdown_data_literal``) and LIA's own « &#233; » alike —, one
    inside a code span stays as typed, and none of them is ever read as a
    mark by the steps below or decoded a second time by the HTML stripper.

    Args:
        text: Content, possibly Markdown, possibly HTML, possibly both.

    Returns:
        The same text, marks removed and lines kept.
    """
    if not text:
        return text
    return read_as_markdown(text, _flatten_markup)


def _flatten_markup(text: str) -> str:
    """The steps of :func:`markdown_to_plain_text`, in their load-bearing order.

    Args:
        text: Content whose character references were read and shielded.

    Returns:
        The same text, marks removed and lines kept.
    """
    out = strip_html_if_markup(_BR_RE.sub("\n", text))
    out = _MD_FENCE_RE.sub("", out)
    out = _MD_HEADING_RE.sub("", out)
    out = _MD_QUOTE_RE.sub("", out)
    out = _MD_TABLE_RULE_RE.sub("", out)
    out = _MD_BULLET_RE.sub(r"\1• ", out)
    out = markdown_links_to_plain(out)
    out = _MD_EMPHASIS_RE.sub(r"\2", _MD_EMPHASIS_RE.sub(r"\2", out))
    return _MD_BLANK_RUN_RE.sub("\n\n", out).strip()


_WHITESPACE_RE = re.compile(r"\s+")


def plain_text_for_notification(text: str) -> str:
    """Flatten rich assistant content into a one-line plain-text notification body.

    Notification surfaces render their body verbatim: the service worker hands
    ``body`` straight to ``showNotification``, and the frontend toast renders
    the description as escaped React children. Content produced by the agent
    pipeline is rich — an HTML document wrapped in ``<div class="lia-response">``
    in HTML display mode, server-rendered data cards appended post-LLM, Markdown
    otherwise — so without this flattening the user reads literal
    ``<div class="lia-response"><h2>`` on their lock screen.

    Order is load-bearing:

    0. read character references as the chat reads them
       (``read_as_markdown``) — a peer's comment quoted as « &#60;3 » reads
       « <3 » on the lock screen, never « &#60;3 » —, then
    1. strip HTML (Markdown/plain prose passes through untouched),
    2. flatten Markdown links to ``label (url)``,
    3. collapse the newlines the HTML stripper introduces for block elements,
       since a notification body is a single line.

    Note the deliberate asymmetry on links: HTML anchors keep only their text
    (``preserve_links=False``), while Markdown links keep ``label (url)``. A
    notification body is unclickable, and spelling out every href of a rich
    HTML answer would blow the character budget; the Markdown case is the
    interest sources block (ADR-131), where the URL *is* the payload.

    Callers MUST truncate *after* this, never before: truncating raw HTML cuts
    mid-tag and wastes the character budget on the wrapper (``<div
    class="lia-response">`` alone is 26 of the default 150 characters).

    Args:
        text: Assistant content, possibly HTML and/or Markdown.

    Returns:
        Single-line plain text, ready to be truncated for a notification body.
    """
    if not text:
        return text
    flat = read_as_markdown(text, lambda part: markdown_links_to_plain(strip_html_if_markup(part)))
    return _WHITESPACE_RE.sub(" ", flat).strip()
