"""An answer's Markdown as the two bodies of an e-mail (LIA's own mailbox, spec 2026-12-23 §7).

A model writes its answer in Markdown; a mail client reads HTML, or text. One renderer:

- **the HTML body** is the Markdown rendered by a CommonMark parser (tables and
  strike-through on; raw HTML, link guessing and typography OFF, so markup a model wrote —
  or copied from a page it read — is shown as text), then REBUILT from an allowlist
  (``html_body.rebuild_html``): no attribute of the answer survives but a followable link's
  address and a list's first number, and a mark's style is this module's own constant. An
  image is its words: a mail client is shown no remote picture.
- **the text body** is the same answer through the one door of plain surfaces
  (``markdown_to_plain_text``): marks removed, lines kept, a link as « label (address) ».

The two bodies say the same LINES. A mail body is read line by line, so a line its writer
ended is ended in the HTML body too (the chat, which wraps a single newline, is where the
engine learnt to end a line with a ``<br/>`` tag): a newline breaks the line, and so does
that tag in any spelling — the one piece of markup read rather than shown, outside code.

The footer is LIA's own sentence (a cost): written as TEXT under a rule in the HTML body,
and under the signature separator (:data:`TEXT_FOOTER_SEPARATOR`) in the text body — what
a reader of LIA's own e-mail cuts to quote its words alone.

An answer is never lost to its layout: whatever the renderer raises, the words leave as
escaped text. The parser is imported where it is used (it is not needed to boot).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from functools import cache
from html import escape
from typing import TYPE_CHECKING, Final

import structlog

from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.infrastructure.email.html_body import Vocabulary, rebuild_html
from src.infrastructure.email.outgoing import plain_text_bodies

if TYPE_CHECKING:
    from markdown_it import MarkdownIt
    from markdown_it.renderer import RendererHTML
    from markdown_it.rules_core import StateCore
    from markdown_it.token import Token
    from markdown_it.utils import EnvType, OptionsDict

__all__ = [
    "EMAIL_MARKS",
    "EMAIL_STYLES",
    "FOOTER_STYLE",
    "TEXT_FOOTER_SEPARATOR",
    "email_bodies",
]

logger = structlog.get_logger(__name__)

#: The marks an e-mail of LIA's may hold: what CommonMark and its tables render to.
EMAIL_MARKS: Final = frozenset(
    {
        "a",
        "blockquote",
        "br",
        "code",
        "em",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "li",
        "ol",
        "p",
        "pre",
        "s",
        "strong",
        "table",
        "tbody",
        "td",
        "th",
        "thead",
        "tr",
        "ul",
    }
)
_RULE: Final = "border:0;border-top:1px solid #d0d0d0"
_CELL: Final = "border:1px solid #d0d0d0;padding:4px 8px;text-align:left;vertical-align:top"
#: The one style each mark is written with: a mail client applies no stylesheet of ours.
#: Borders only — a background would fight a client's dark mode.
EMAIL_STYLES: Final[Mapping[str, str]] = {
    "blockquote": "margin:0 0 0 4px;padding-left:10px;border-left:3px solid #d0d0d0",
    "hr": _RULE,
    "pre": "white-space:pre-wrap;border:1px solid #d0d0d0;padding:8px",
    "table": "border-collapse:collapse",
    "td": _CELL,
    "th": _CELL,
}
#: How the footer is written under its rule.
FOOTER_STYLE: Final = "color:#666666;font-size:12px"
#: The line a text body's footer is written under: the signature separator of RFC 3676
#: §4.3 (two dashes and a space), which a mail client and LIA's own reader of a quoted
#: message (``reply_trimming.without_signature``) both know how to leave out.
TEXT_FOOTER_SEPARATOR: Final = "-- "
#: A line break written as a tag, in the spellings writers use. Its blanks are bounded:
#: the search is linear whatever it is given (ADR-326).
_BREAK_TAG: Final = re.compile(r"<br[ \t]{0,4}/?>", re.IGNORECASE)
#: The same tag at the end of its line: with the newline after it, ONE line end.
_BREAK_TAG_ENDING_A_LINE: Final = re.compile(rf"{_BREAK_TAG.pattern}\n", re.IGNORECASE)
#: Past this many characters an answer leaves as its words, unrendered: a parser's worst
#: case grows faster than its input (a run of sixty thousand « [ » costs a second), and no
#: answer a person reads is that long.
_RENDER_MAX_CHARS: Final = 100_000

_VOCABULARY: Final = Vocabulary(kept=EMAIL_MARKS, styles=EMAIL_STYLES, list_starts=True)


def _image_as_words(
    renderer: RendererHTML, tokens: Sequence[Token], index: int, options: OptionsDict, env: EnvType
) -> str:
    """An image as its description: no remote picture is ever asked of a mail client."""
    return escape(renderer.renderInlineAsText(tokens[index].children or [], options, env))


def _with_breaks(children: list[Token]) -> list[Token]:
    """An inline run whose text holds break tags, each read as a line break."""
    from markdown_it.token import Token

    read: list[Token] = []
    ended_by_tag = False
    for child in children:
        if child.type == "softbreak" and ended_by_tag:
            # The tag ended this line already: the newline after it is the same line end.
            ended_by_tag = False
            continue
        ended_by_tag = False
        if child.type != "text" or "<" not in child.content:
            read.append(child)
            continue
        for index, words in enumerate(_BREAK_TAG.split(child.content)):
            if index:
                read.append(Token("hardbreak", "br", 0, level=child.level))
                ended_by_tag = True
            if words:
                read.append(Token("text", "", 0, level=child.level, content=words))
                ended_by_tag = False
    return read


def _break_tags(state: StateCore) -> None:
    """Read a line break written as a tag as the break it asks for.

    Runs on the parsed tokens, before escaped characters join their text: a tag inside a
    code span or a fenced block is no text token, and an escaped one (``\\<br>``) is not
    whole in any — both stay shown as typed.
    """
    for token in state.tokens:
        if token.type == "inline" and token.children:
            token.children = _with_breaks(token.children)


@cache
def _parser() -> MarkdownIt:
    """The CommonMark parser, built once per process."""
    from markdown_it import MarkdownIt

    parser = MarkdownIt(
        "commonmark", {"html": False, "linkify": False, "typographer": False, "breaks": True}
    )
    parser.enable(["table", "strikethrough"])
    parser.core.ruler.before("text_join", "lia_break_tags", _break_tags)
    parser.add_render_rule("image", _image_as_words)
    return parser


def _rendered(markdown: str) -> str:
    """The Markdown as HTML, before the allowlist; its words alone past the bound."""
    if len(markdown) > _RENDER_MAX_CHARS:
        return plain_text_bodies(markdown)[0]
    rendered = _parser().render(markdown)
    if not isinstance(rendered, str):
        # The library types a renderer's output loosely; ours writes HTML text.
        raise TypeError(type(rendered).__name__)
    return rendered


def email_bodies(markdown: str, *, footer: str | None) -> tuple[str, str]:
    """The HTML and text bodies of an e-mail whose words are an answer's Markdown.

    Args:
        markdown: The answer, as its model wrote it.
        footer: LIA's own closing sentence, as plain text; None for none.

    Returns:
        ``(html_body, text_body)``; two empty strings for an empty answer with no footer.
    """
    # The plain door reads a break tag as a line end of its own: one written at the end
    # of a line would end it twice.
    text = markdown_to_plain_text(_BREAK_TAG_ENDING_A_LINE.sub("\n", markdown))
    try:
        html = rebuild_html(_rendered(markdown), _VOCABULARY)
    except Exception as exc:  # noqa: BLE001 - an answer is never lost to its layout
        logger.warning("email_markdown_render_failed", error_type=type(exc).__name__)
        html = plain_text_bodies(markdown)[0] if markdown else ""
    if not footer:
        return html, text
    closing = f'<hr style="{_RULE}"><p style="{FOOTER_STYLE}">{escape(footer)}</p>'
    signed = f"{TEXT_FOOTER_SEPARATOR}\n{footer}"
    return html + closing, f"{text}\n\n{signed}" if text else signed
