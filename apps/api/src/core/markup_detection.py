"""Linear HTML-markup detection shared by rich text, saved-answer projections and the
readers of an answer (the model's history of it, a reply quoting it)."""

import re

# Recognised HTML element tags emitted by the response/display layer.
_TAGS = (
    r"div|p|span|style|script|h[1-6]|ul|ol|li|table|thead|tbody|tr|td|th"
    r"|a|strong|em|b|i|blockquote|code|pre"
)
_OPEN_TAG_RE = re.compile(rf"<({_TAGS})\b[^<>]*>", re.IGNORECASE)
_CLOSE_TAG_RE = re.compile(rf"</({_TAGS})\s*>", re.IGNORECASE)
_VOID_TAG_RE = re.compile(r"<(?:br|hr|img)\b[^<>]*/?>", re.IGNORECASE)
# ``<tag attr="value">`` — an attribute is a signal prose never produces, and it
# is what keeps a *truncated* document (opening tags, no closing ones) detected.
_ATTR_TAG_RE = re.compile(rf"""<(?:{_TAGS})\s+[a-z-]+\s*=\s*["']""", re.IGNORECASE)

# Material Symbols icons render as <span class="material-symbols-outlined">NAME
# </span>, where NAME is a LIGATURE IDENTIFIER ("event", "mail", "star") that the
# font turns into a glyph — it is never prose. A flattener keeps element text,
# so without this the icon name leaks into what it writes: a data card became
# "event Déjeuner avec Marie 12:30" on a lock screen, the TTS engine read
# "event" aloud before the sentence, and a kept answer's Markdown read
# « ## calendar_monthAgenda » (2026-11-23). Dropped whole, content included, by
# every reader that turns markup into text (``display/plain_text``,
# ``core/html_markdown``).
#
# The body is ``[^<]*``, not ``.*?``: an icon's text is a bare ligature name and
# cannot contain '<', so this is both exact and unable to swallow neighbouring
# markup when a span is left unclosed. Either quote style is accepted — the
# server renders double quotes, but the pattern must not silently miss an icon
# over a quoting detail.
#
# Linear by construction (ADR-326): the class value is read up to the FIRST
# occurrence of the ligature family (a tempered ``[^"']``), and every run after
# it is possessive (``*+``) — a run that can never be handed back is never
# rescanned. The former ``[^"']*`` on both sides of the keyword split a value
# holding the keyword n times in n ways (quadratic, measured 4.9 s on 208 KB).
ICON_SPAN_RE = re.compile(
    r"""<span[^<>]*?class=["'](?:(?!material-symbols-outlined)[^"'])*+"""
    r"""material-symbols-outlined[^"']*+["'][^<>]*+>[^<]*+</span\s*+>""",
    re.IGNORECASE,
)


#: LIA's own display markup names itself: every class of its vocabulary (the
#: response root, a card, an app's placeholder) opens on ``lia-``. Its renderers
#: write double quotes; a model's HTML sometimes single ones.
_LIA_CLASS_MARKERS = ('class="lia-', "class='lia-")


def carries_lia_markup(text: str) -> bool:
    """Whether a text carries LIA's display markup: a card, an app, the response root.

    The one test the readers of an answer share — the model's history of it, a
    reply quoting it — for « this answer holds what LIA drew, not only what it
    wrote ». Linear: two substring searches.

    Args:
        text: An answer, or any text.

    Returns:
        True when the text holds a ``lia-`` class attribute (``class="lia-…`` or
        ``class='lia-…``), the only way LIA's renderers write one; a reader that
        needs the tag itself asks :func:`lia_markup_start`.
    """
    return any(marker in text for marker in _LIA_CLASS_MARKERS)


def lia_markup_start(text: str) -> int | None:
    """Where LIA's display markup starts in a text: the tag holding its first ``lia-`` class.

    Args:
        text: An answer, or any text.

    Returns:
        The offset of that tag's ``<``, or None when the text carries no such tag.
    """
    found = [at for at in (text.find(marker) for marker in _LIA_CLASS_MARKERS) if at >= 0]
    if not found:
        return None
    tag = text.rfind("<", 0, min(found))
    return tag if tag >= 0 else None


def looks_like_html(text: str) -> bool:
    """Cheaply detect genuine HTML markup (not a bare '<' in prose or code).

    Guards :func:`strip_html_if_markup`, whose stripper ends with
    ``re.sub(r"<[^<>]+>", "", text)`` and would otherwise delete chunks of prose.
    Merely spotting a lone ``<tag`` is not enough: single-letter element names
    collide with ordinary comparisons and generics, so ``"if x<a and b>c"``,
    ``"count<b et total>i"`` and ``"vector<i> v; map<p,tr> m;"`` were all
    detected as HTML and silently mutilated ("if xc", "counti", "vector v").

    Markup is therefore accepted on three signals, any of which suffices:

    1. a **matched pair** — the same tag name opened and closed;
    2. a **void element** (``<br>``, ``<hr>``, ``<img>``), which never closes;
    3. a **tag carrying an attribute** (``<div class="…">``), which prose does
       not produce — this is what keeps a truncated document, all opening tags
       and no closing ones, correctly detected.

    Implemented as full scans plus a set intersection rather than a
    backreference (``<(tag)…>.*?</\\1>``): the backreference form is
    super-linear on a run of unclosed opening tags (24 KB of ``<p>`` cost
    448 ms), and this runs synchronously on the event loop.

    Args:
        text: Candidate text, possibly containing markup.

    Returns:
        True when the text carries genuine HTML markup.
    """
    if not text:
        return False
    opened = {name.lower() for name in _OPEN_TAG_RE.findall(text)}
    if opened and opened & {name.lower() for name in _CLOSE_TAG_RE.findall(text)}:
        return True
    return bool(_VOID_TAG_RE.search(text)) or bool(_ATTR_TAG_RE.search(text))
