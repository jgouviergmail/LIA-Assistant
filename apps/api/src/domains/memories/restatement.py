"""Whether one memory says, word for word, everything another one says (ADR-405).

Nearness in meaning finds the candidates of a merge and cannot decide it. Measured on
the runtime's own vectors (2026-12-21): two allergies, two births, a weekend in March
and one in May stand as near one another as two wordings of one fact, so any threshold
that merges the second kind loses facts of the first. The words tell them apart: a text
restates another when it holds all of its words, in their order, and only adds to them.

Strict on purpose. A rephrasing that changes one word stays beside the first wording,
which costs a line of context; the other error costs the fact.
"""

from __future__ import annotations

import re
import unicodedata

from src.core.constants import CJK_SCRIPT_RANGES

#: A character of a script written without spaces, or a run of anything else but spaces.
_CHUNK = re.compile(rf"[{CJK_SCRIPT_RANGES}]|[^\s{CJK_SCRIPT_RANGES}]+")
#: What surrounds a word and says nothing; a sign or a unit is part of what is said.
_PUNCTUATION = ".,;:!?…\"'“”„«»()[]。、"


def _words(text: str) -> list[str]:
    """The words of a text, case and surrounding punctuation set aside, accents kept."""
    folded = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    chunks = (chunk.strip(_PUNCTUATION) for chunk in _CHUNK.findall(folded))
    return [chunk for chunk in chunks if chunk]


def restates(text: str, other: str) -> bool:
    """Whether a text says everything another one says.

    Args:
        text: The text that may say it all.
        other: The text whose words are looked for.

    Returns:
        True when every word of ``other`` is found in ``text``, in the same order.
    """
    said = iter(_words(text))
    return all(word in said for word in _words(other))
