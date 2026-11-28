"""How a typed answer is read: one reading, held equal to the browser's by shared vectors.

``apps/web/src/lib/language-quarter/__tests__/answer-vectors.json`` is read by this
module's tests and by the browser's: a learner is graded the same way whether the page or
the server checks the answer. The same normal form names a notebook entry once.
"""

import hashlib
import hmac
import unicodedata
from collections.abc import Sequence
from typing import Final, Literal
from uuid import UUID

from src.core.config import settings

Grade = Literal["exact", "close", "typo", "wrong"]

#: The scheduler rating a grade stands for: an answer right but for its form is « Hard ».
RATING_OF: Final[dict[Grade, int]] = {"exact": 3, "close": 2, "typo": 2, "wrong": 1}

_APOSTROPHES: Final = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "`": "'"})
_DASHES: Final = str.maketrans({"‐": "-", "‑": "-", "–": "-", "—": "-"})
#: Languages whose words are not spelled letter by letter: one wrong sign is another word.
_NO_TYPO_LANGUAGES: Final = frozenset({"zh-CN"})
#: Languages whose words are not separated by spaces: a term is found as written.
_UNSPACED_LANGUAGES: Final = frozenset({"zh-CN"})
#: Articles a notebook term carries for its gender or form, never what makes it used.
_ARTICLES: Final[dict[str, frozenset[str]]] = {
    "fr": frozenset({"le", "la", "l", "les", "un", "une", "des", "du", "de"}),
    "en": frozenset({"the", "a", "an", "to"}),
    "es": frozenset({"el", "la", "los", "las", "un", "una", "unos", "unas"}),
    "de": frozenset(
        {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "einer"}
    ),
    "it": frozenset({"il", "lo", "la", "l", "i", "gli", "le", "un", "uno", "una"}),
    "zh-CN": frozenset(),
}
#: Two forms of one word share at least this many first letters (« binario », « binari »)…
_STEM_MIN: Final = 4
#: …and differ by at most this many final ones (« cambiare », « cambio »).
_ENDING_MAX: Final = 3


def _is_punctuation(char: str) -> bool:
    return unicodedata.category(char).startswith(("P", "S"))


def normalize(text: str) -> str:
    """The form an answer is compared in: case, spacing and outer punctuation dropped."""
    lowered = unicodedata.normalize("NFKC", text).translate(_APOSTROPHES).translate(_DASHES)
    words = " ".join(lowered.lower().split())
    start, end = 0, len(words)
    while start < end and (_is_punctuation(words[start]) or words[start].isspace()):
        start += 1
    while end > start and (_is_punctuation(words[end - 1]) or words[end - 1].isspace()):
        end -= 1
    return words[start:end]


def fold(text: str) -> str:
    """The form an answer is ALMOST right in: no diacritic, no punctuation, ß as ss."""
    decomposed = unicodedata.normalize("NFKD", normalize(text).replace("ß", "ss"))
    kept = (
        " " if _is_punctuation(char) else char
        for char in decomposed
        if unicodedata.category(char) != "Mn"
    )
    return " ".join("".join(kept).split())


def _distance(left: str, right: str, limit: int) -> int:
    """Visit only the diagonal band that can still be a typo, with bounded memory."""
    beyond = limit + 1
    if abs(len(left) - len(right)) > limit:
        return beyond
    previous = {column: column for column in range(min(limit, len(right)) + 1)}
    for row, left_char in enumerate(left, start=1):
        current = {0: row} if row <= limit else {}
        for column in range(max(1, row - limit), min(len(right), row + limit) + 1):
            current[column] = min(
                previous.get(column, beyond) + 1,
                current.get(column - 1, beyond) + 1,
                previous.get(column - 1, beyond) + (left_char != right[column - 1]),
            )
        if min(current.values(), default=beyond) > limit:
            return beyond
        previous = current
    return previous.get(len(right), beyond)


def _typo_allowance(length: int) -> int:
    if length < 5:
        return 0
    return 1 if length < 12 else 2


def grade(expected: Sequence[str], given: str, language: str) -> Grade:
    """Grade a typed answer against every accepted form.

    Args:
        expected: Accepted answers, in the practised language.
        given: What the learner typed.
        language: The practised language; a language not spelled letter by letter
            admits no typo.

    Returns:
        ``exact``; ``close`` when only diacritics, case or punctuation differ; ``typo``
        for one slip (two in a long answer); ``wrong`` otherwise, an empty answer included.
    """
    if not normalize(given):
        return "wrong"
    if any(normalize(item) == normalize(given) for item in expected):
        return "exact"
    folded = fold(given)
    if any(fold(item) == folded for item in expected):
        return "close"
    if language not in _NO_TYPO_LANGUAGES:
        for item in expected:
            target = fold(item)
            allowance = _typo_allowance(len(target))
            if allowance > 0 and _distance(target, folded, allowance) <= allowance:
                return "typo"
    return "wrong"


def _same_word(form: str, word: str) -> bool:
    """Whether a written form is the word itself or one of its inflections."""
    if form == word:
        return True
    if len(word) < _STEM_MIN:
        return False
    stem = max(_STEM_MIN, len(word) - _ENDING_MAX, len(form) - _ENDING_MAX)
    return form[:stem] == word[:stem]


def holds_term(quote: str, term: str, language: str) -> bool:
    """Whether a learner's quoted words use a notebook term (server only: no browser twin).

    Every word of the term, its articles aside, appears in the quote, inflected or not, so
    a noun used without its article or a verb conjugated counts; where words are not
    separated by spaces, the term must appear as written.

    Args:
        quote: The learner's exact words, as a debrief quotes them.
        term: The notebook term, in the practised language.
        language: The practised language.

    Returns:
        True when the quote holds the term's words.
    """
    said, kept = fold(quote), fold(term)
    if not kept:
        return False
    if language in _UNSPACED_LANGUAGES:
        return kept.replace(" ", "") in said.replace(" ", "")
    words = [word for word in kept.split() if word not in _ARTICLES[language]] or kept.split()
    forms = said.split()
    return all(any(_same_word(form, word) for form in forms) for word in words)


def entry_fingerprint(owner: UUID, language: str, term: str) -> str:
    """The keyed identity of a notebook term: the same words, written any way, once per account."""
    value = f"language_notebook:{owner}:{language}:{normalize(term)}"
    return hmac.new(settings.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()
