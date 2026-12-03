"""How an explicit topic term matches prepared words: where a word starts, never inside one.

A term the person typed is matched against the normalized words LIA prepared (title and
preview, in the reader's language). A plain substring made « IA » match « média » and « eau »
match « bureau »: a subject then gathered what it never named. The rule is one, and it is
written once for the two places that apply it — the feed's SQL filter and the assistant's
evidence (the same pattern is handed to PostgreSQL and to Python, which read it alike):

- a term matches where a word STARTS with it, so « élection » still finds « élections »;
- a term of at most ``NEWS_TOPIC_WHOLE_WORD_MAX_CHARS`` characters must be the whole word:
  so short a start is shared by too many words (« or », « organisation »);
- an edge of the term that is not a letter or a digit is matched as written (« c++ »);
- a script written without spaces between words (Chinese, Japanese) has no word edge: a term
  written in it keeps the plain substring, and its characters are an edge for a word written
  beside them (« AI » inside a Chinese sentence is a word).
"""

import re
from typing import Final

from src.core.constants import NEWS_TOPIC_WHOLE_WORD_MAX_CHARS
from src.domains.news.search import news_search_text

# Scripts written without a space between words, as (first, last) code points: kana, the
# CJK extension A and the CJK unified ideographs.
_UNSPACED_RANGES: Final = ((0x3040, 0x30FF), (0x3400, 0x4DBF), (0x4E00, 0x9FFF))
_UNSPACED_CLASS: Final = (
    "[" + "".join(f"{chr(first)}-{chr(last)}" for first, last in _UNSPACED_RANGES) + "]"
)
# Lookarounds over one character: PostgreSQL's regular expressions and Python's read them
# alike. A word starts after anything that is not a word character, and after an unspaced
# character; it ends the same way.
_WORD_STARTS: Final = rf"(?:(?<!\w)|(?<={_UNSPACED_CLASS}))"
_WORD_ENDS: Final = rf"(?:(?!\w)|(?={_UNSPACED_CLASS}))"


def _unspaced(text: str) -> bool:
    """Whether a text holds a character of a script written without word spaces."""
    return any(first <= ord(char) <= last for char in text for first, last in _UNSPACED_RANGES)


def term_pattern(term: str) -> str:
    """The regular expression a topic term matches with.

    Args:
        term: The term as the person typed it; normalized here as the prepared words are.

    Returns:
        A pattern for ``search_text ~ pattern`` in PostgreSQL and ``re.search`` in Python.
        It always holds the normalized term literally, so a literal substring test is a
        narrowing that never loses a match.

    Raises:
        ValueError: The term holds no word once normalized (the schema refuses it earlier).
    """
    needle = news_search_text(term)
    if not needle:
        raise ValueError("news_topic_term_empty")
    escaped = re.escape(needle)
    if _unspaced(needle):
        return escaped
    starts = _WORD_STARTS if needle[0].isalnum() else ""
    whole = len(needle) <= NEWS_TOPIC_WHOLE_WORD_MAX_CHARS and needle[-1].isalnum()
    return f"{starts}{escaped}{_WORD_ENDS if whole else ''}"


def term_matches(term: str, text: str) -> bool:
    """Whether a term matches a text, as the feed's SQL filter decides it.

    Args:
        term: The term as the person typed it.
        text: Words already normalized by ``news_search_text``.

    Returns:
        True when the term matches under the rule above.
    """
    return re.search(term_pattern(term), text) is not None
