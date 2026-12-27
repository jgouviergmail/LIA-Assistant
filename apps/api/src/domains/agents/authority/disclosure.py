"""The sentence saying that a model wrote what leaves a lived-in account (spec 2026-12-22).

Nobody a lived-in account writes to may take its holder for a person. ONE sentence says it,
in the account's language, added by the code and never asked of the model: where a draft is
built (``drafts/disclosure.py``), where an operation of the application is prepared
(``application/outward_words.py``) and where a message between two accounts is relayed
(``infrastructure/scheduler/peer_delivery_runner.py``).

It is said once. Words that say it already — in any of the six languages, on a line or in a
paragraph of its own — are left as they are: an edit, an event signed at its creation or a
model that signs of itself never repeat it. Words that only QUOTE it do not say it: the
quotation is somebody else's text, or an earlier message.
"""

from __future__ import annotations

import html as markup
import re
from functools import lru_cache
from typing import Final, NamedTuple

from src.core.constants import SUPPORTED_LANGUAGES
from src.core.html_markdown import is_html_document
from src.core.i18n import _
from src.domains.agents.api.resident_scope import a_model_speaks

#: What stands between the words and the sentence of a plain text.
_APART: Final = "\n\n"
_PAGE_END_RE: Final = re.compile(r"</body\s*>", re.IGNORECASE)
_QUOTATION_RE: Final = re.compile(r"<(/?)blockquote\b", re.IGNORECASE)


class _Signature(NamedTuple):
    """How the sentence is recognised, whatever the language it was said in."""

    #: Alone on its line, or alone between two tags. A quoted line opens on « > ».
    said: re.Pattern[str]
    #: As this module writes it: what taking it away takes.
    written: re.Pattern[str]


@lru_cache(maxsize=1)
def _signature() -> _Signature:
    """The two patterns, built once from the six translations."""
    any_of_them = "|".join(
        re.escape(disclosure_sentence(language)) for language in SUPPORTED_LANGUAGES
    )
    return _Signature(
        said=re.compile(
            rf"(?:^[ \t]*|[^\s>]>\s*)(?P<at>{any_of_them})(?=[ \t]*(?:\r?$|<))", re.MULTILINE
        ),
        written=re.compile(
            rf"<p>(?:{any_of_them})</p>"
            rf"|\A(?:{any_of_them})(?:(?:\r?\n)+|\Z)"
            rf"|\r?\n\r?\n(?:{any_of_them})(?=\r?\n|\Z)"
        ),
    )


def disclosure_sentence(language: str) -> str:
    """What a lived-in account's recipients read, in one language.

    Args:
        language: The account's language, in any spelling.

    Returns:
        The sentence, with no markup.
    """
    return _(
        "Written by an artificial intelligence. This account is not run by a person.", language
    )


def _says_it(text: str) -> bool:
    """Whether words say, of themselves, that a model wrote them.

    A quoted LINE never matches; in a page, what stands inside a quotation is not its own. The
    page is read once, its quotations opened and closed on the way.
    """
    tags = _QUOTATION_RE.finditer(text)
    tag = next(tags, None)
    depth = 0
    for said in _signature().said.finditer(text):
        while tag is not None and tag.start() < said.start("at"):
            depth = max(0, depth - 1) if tag[1] else depth + 1
            tag = next(tags, None)
        if depth == 0:
            return True
    return False


def with_disclosure(text: str | None, language: str, *, html: bool = False) -> str:
    """The words followed, once, by the sentence that says a model wrote them.

    Args:
        text: The words; nothing at all is a message too, which then holds the sentence alone.
        language: The account's language.
        html: Whether the words are markup. A whole page is recognised without being told.

    Returns:
        The same words when they say it already. Otherwise the words, a blank line and the
        sentence; in markup, a paragraph of its own at the end of the page.
    """
    words = text or ""
    if _says_it(words):
        return words
    sentence = disclosure_sentence(language)
    if html or is_html_document(words):
        ends = [end.start() for end in _PAGE_END_RE.finditer(words)]
        at = ends[-1] if ends else len(words)
        return f"{words[:at]}<p>{markup.escape(sentence, quote=False)}</p>{words[at:]}"
    return f"{words}{_APART}{sentence}" if words else sentence


def without_disclosure(text: str) -> str:
    """The words alone, as they were before :func:`with_disclosure`.

    Args:
        text: Words that may say a model wrote them.

    Returns:
        The words without the sentence this module wrote; the same words when it wrote none.
    """
    return _signature().written.sub("", text, count=1)


def room_for_words(limit: int, language: str) -> int:
    """How many characters a turn may write in a text that leaves the account.

    A bound is on what LEAVES: a lived-in account's words share it with the sentence, and the
    bound told to the model is the one it is held to (ADR-184).

    Args:
        limit: How many characters the text itself may have.
        language: The account's language.

    Returns:
        ``limit`` for a person; for a model, what is left beside the sentence.
    """
    if not a_model_speaks():
        return limit
    return max(0, limit - len(_APART) - len(disclosure_sentence(language)))
