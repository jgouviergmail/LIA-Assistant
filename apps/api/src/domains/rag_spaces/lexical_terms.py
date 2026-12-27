"""Words of a passage, for the lexical road of RAG retrieval (ADR-242).

ONE tokenizer decides what a word is, on both sides: the terms a passage is
stored with (``rag_chunks.lexemes``) and the terms a question is searched by.
PostgreSQL's own text-search parser is deliberately not used: it splits
identifiers (``AZ-4471``) and has no Chinese, so the measured recall of the road
fell to 25 % on identifier questions (2026-12-18 bench, ADR-242 amendment
2026-12-21). The database only stores and matches the terms this module writes,
through the literals below, which PostgreSQL's ``tsvector`` and ``tsquery``
inputs read as written: no stemming, no stop words, no normalisation.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from src.core.constants import (
    CJK_SCRIPT_RANGES,
    RAG_LEXICAL_QUERY_MAX_TERMS,
    RAG_LEXICAL_TERM_MAX_CHARS,
)

# `\w` matches every space-less script, so a whole Chinese sentence came out as
# ONE token and BM25 degenerated into exact-sentence matching (ADR-242). The
# range list lives in core.constants because the embedding token estimator needs
# exactly the same one.
_CJK_RANGES = CJK_SCRIPT_RANGES

# One alternation per token family, so a single pass keeps their relative order:
#   group 1 = a run of space-less script, split into bigrams below
#   group 2 = a word in a space-separated script. An apostrophe ends it, the keyboard's
#             as the typographic one: ``l'urssaf`` is searched as ``urssaf``, so an elided
#             article or a possessive never hides its word from a passage that writes it
#             alone, and one question has one set of words whoever typed it. Until
#             2026-12-22 the keyboard's alone stayed inside the word (measured on the
#             frozen bench: the right passage among the lexical best for 163 then 164 of
#             374 questions, 88 then 89 of 125; ADR-242 amendment 2026-12-22).
_TOKEN_PATTERN = re.compile(rf"([{_CJK_RANGES}]+)|([^\W{_CJK_RANGES}]+)", re.UNICODE)

# Character n-gram width for space-less scripts. 2 is the standard choice for
# CJK retrieval: it needs no dictionary or segmenter (no extra dependency, no
# per-language model to ship on the Pi) and it makes any substring of the query
# share tokens with the document. Measured on a zh corpus of 98 chunks with 80
# native queries: BM25-only hit@5 0.062 -> 0.487 (2026-08-22).
_CJK_NGRAM = 2


def tokenize_text(text: str) -> list[str]:
    """
    Tokenize text for lexical scoring, across all 6 supported languages.

    Space-separated scripts (fr, en, de, es, it) are split on word boundaries,
    accents preserved via the UNICODE flag, an apostrophe being a boundary.
    Space-less scripts (zh, and any Japanese/Korean content a user uploads) are
    split into overlapping character bigrams, because word boundaries do not
    exist there and a whole sentence would otherwise be a single token.

    Single-character tokens are dropped as noise in space-separated scripts; a
    lone CJK character is kept, since one ideograph is already a full morpheme
    and there is no bigram to form.

    Args:
        text: Input text to tokenize

    Returns:
        List of lowercase tokens
    """
    tokens: list[str] = []
    for cjk_run, word in _TOKEN_PATTERN.findall(text.lower()):
        if cjk_run:
            if len(cjk_run) <= _CJK_NGRAM:
                tokens.append(cjk_run)
            else:
                tokens.extend(
                    cjk_run[i : i + _CJK_NGRAM] for i in range(len(cjk_run) - _CJK_NGRAM + 1)
                )
        elif len(word) > 1:
            tokens.append(word)
    return tokens


def lexical_terms(text: str) -> tuple[str, ...]:
    """Return the distinct terms of a text, sorted, each within the term bound.

    Args:
        text: A passage or a question.

    Returns:
        The distinct tokens of ``text`` no longer than
        ``RAG_LEXICAL_TERM_MAX_CHARS``, in code-point order; empty when the text
        holds no word.
    """
    return tuple(
        sorted({term for term in tokenize_text(text) if len(term) <= RAG_LEXICAL_TERM_MAX_CHARS})
    )


def query_terms(query: str) -> tuple[str, ...]:
    """Return the terms a question is searched by, at most ``RAG_LEXICAL_QUERY_MAX_TERMS``.

    Each term costs one count in the database. A question keeps every term; a
    pasted page keeps its longest ones, the likeliest to be rare (names,
    identifiers), equal lengths taken in code-point order.

    Args:
        query: The question.

    Returns:
        The kept terms, distinct, in code-point order.
    """
    terms = lexical_terms(query)
    if len(terms) <= RAG_LEXICAL_QUERY_MAX_TERMS:
        return terms
    longest = sorted(terms, key=lambda term: (-len(term), term))
    return tuple(sorted(longest[:RAG_LEXICAL_QUERY_MAX_TERMS]))


def _quoted(term: str) -> str:
    """Quote one term as PostgreSQL's text-search inputs read a lexeme.

    Inside quotes, a quote and a backslash are the two characters the input
    interprets: both are doubled, so the lexeme stored is the term itself.
    """
    return "'" + term.replace("\\", "\\\\").replace("'", "''") + "'"


def tsvector_literal(terms: Iterable[str]) -> str:
    """Write terms as a ``tsvector`` literal, one quoted lexeme per distinct term.

    Args:
        terms: The terms of one passage.

    Returns:
        The literal, its lexemes in code-point order; ``""`` (the EMPTY vector,
        never NULL) when there is no term.
    """
    return " ".join(_quoted(term) for term in sorted(set(terms)))


def tsquery_literal(terms: Iterable[str]) -> str:
    """Write terms as a ``tsquery`` literal matching a passage holding ANY of them.

    Args:
        terms: The terms of a question, or the one term a count is about.

    Returns:
        The quoted terms joined by ``|``, in code-point order.

    Raises:
        ValueError: When there is no term: an empty query matches nothing and
            PostgreSQL only warns about it, so the caller must not send one.
    """
    distinct = sorted(set(terms))
    if not distinct:
        raise ValueError("a lexical query needs at least one term")
    return " | ".join(_quoted(term) for term in distinct)


def lexeme_literals(texts: Sequence[str]) -> list[str]:
    """Write the ``tsvector`` literal of each text, in the order given.

    CPU work proportional to the texts: an async caller runs it in a thread.

    Args:
        texts: Passage contents.

    Returns:
        One literal per text; ``""`` for a text without a word.
    """
    return [tsvector_literal(lexical_terms(text)) for text in texts]
