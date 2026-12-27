"""What a person typed, turned into literal SQL search needles.

``LIKE``'s two metacharacters are ordinary text to whoever typed them: ``_``
is what a person writes in a snake_case title, ``%`` what they write in a rate.
Measured on a real PostgreSQL server (ADR-276 cold review, 2026-09-10): a board
search for ``_`` returned EVERY ticket, and ``100%`` matched « Budget 1000
euros ».

A search over what was said or remembered reads its WORDS (ADR-417 amendment
2026-12-24): a text is found when every word of the search is in it, in any order.
Measured on a development account's exchange history (2026-12-23): two words drawn
from ONE message, read as the single string they were until then, found nothing in
81 to 87 % of the cases. A name stays one string (``containing``): two other people
sharing its two words are not that person.

In ``core`` rather than in ``domains/shared`` for one reason, and it is not
taste: ``shared`` already imports ``conversations`` (the provenance
repository), so a conversations module importing back would close a runtime
cycle the F009 ratchet counts. This is a primitive with no domain — every layer
may import ``core``, and ``core`` imports no domain — which is exactly what a
helper four domains need has to be.
"""

from __future__ import annotations

from typing import Final

from sqlalchemy import ColumnElement, SQLColumnExpression, all_, func, select
from sqlalchemy.dialects.postgresql import array

#: The character ``LIKE`` escapes with. It must be passed to the comparison as
#: ``escape=`` alongside every term prepared here: a pattern escaped with one
#: character and matched with another means nothing at all. It is also PostgreSQL's
#: DEFAULT escape, which the every-word form relies on: ``ILIKE ALL (…)`` takes no
#: ``ESCAPE`` clause.
LIKE_ESCAPE = "\\"

#: What surrounds a word and says nothing of it. A sign or a unit INSIDE a word is the
#: person's: ``c++``, ``50%``, ``rendez-vous`` and ``aujourd'hui`` are read whole.
SEARCH_WORD_EDGES: Final = ".,;:!?¿¡…\"'“”„«»()[]{}‘’。、，；：！？"
#: What stands between two columns read as one text: a blank, which no word holds, so
#: no word is ever made of the end of one column and the start of the next.
_COLUMN_BREAK: Final = "\n"
#: How a search's words are read, for a route that publishes it: one sentence for
#: every route, so that none goes on describing a reading the code no longer has.
SEARCH_WORDS_DESCRIPTION: Final = (
    "Words to find: every one of them, in any order (case- and accent-insensitive; "
    "a word is also found inside a longer one; wildcards are literals)"
)


def escape_like(term: str) -> str:
    """Turn a search term into a literal ``LIKE`` needle.

    The escape character is escaped FIRST, or a backslash the person typed
    would escape the character after it and hand the wildcard back.

    Args:
        term: What the person typed.

    Returns:
        The term with every ``LIKE`` metacharacter escaped. The caller must
        pass ``escape=LIKE_ESCAPE`` to the comparison. Never for a term the server
        then folds with ``unaccent()``: the fold makes wildcards of its own
        (:func:`_folded_needle`).
    """
    return (
        term.replace(LIKE_ESCAPE, LIKE_ESCAPE * 2)
        .replace("%", f"{LIKE_ESCAPE}%")
        .replace("_", f"{LIKE_ESCAPE}_")
    )


def _folded_needle(term: str) -> ColumnElement[str]:
    """``term`` as the pattern « found anywhere in a folded text »: folded, THEN literal.

    The order is the point. ``unaccent()`` folds the full-width signs an East Asian
    keyboard types to their ASCII form — ``％`` to ``%``, ``＿`` to ``_``, ``＼`` to the
    escape character itself. A term escaped before the fold came out of it with
    wildcards (measured on PostgreSQL, 2026-12-24: ``50％`` found « 500 euros »). So
    the server folds what was typed, then escapes what the fold produced.

    A scalar subquery, so that the pattern is computed ONCE a statement: written
    inline, PostgreSQL recomputes it for every row it reads (``unaccent()`` is not
    immutable), a cost that grew with the number of words — measured on the
    development database, 2026-12-24.
    """
    needle: ColumnElement[str] = func.unaccent(term)
    # The escape character first, or it would escape the escapes added after it.
    for sign in (LIKE_ESCAPE, "%", "_"):
        needle = func.replace(needle, sign, LIKE_ESCAPE + sign)
    return select(func.concat("%", needle, "%")).scalar_subquery()


def folded(text: SQLColumnExpression[str | None]) -> ColumnElement[str]:
    """A text as a search compares it: its accents and character widths folded away.

    Folding a text is what a search costs. A statement that reads one text against
    several words folds it ONCE and asks :func:`holds` of the result — as
    :func:`containing_every_word` does, or a read of its own behind an optimisation
    fence (``conversations.discussion_search.words_never_said``).

    Args:
        text: The text column.

    Returns:
        The folded text.
    """
    return func.unaccent(text)


def holds(folded_text: SQLColumnExpression[str | None], term: str) -> ColumnElement[bool]:
    """The condition « this text, already :func:`folded`, holds ``term`` ».

    ``term`` is read as ONE literal string, case-insensitively, folded as the text was.

    Args:
        folded_text: What :func:`folded` returned, or a column carrying it.
        term: The string looked for.

    Returns:
        The SQL condition.
    """
    return folded_text.ilike(_folded_needle(term), escape=LIKE_ESCAPE)


def containing(words: SQLColumnExpression[str | None], search: str) -> ColumnElement[bool]:
    """The condition « these words contain ``search`` », read as ONE literal string.

    How a NAME is looked for (a person's, in what LIA remembers or among the accounts):
    its words in their order, never apart. A search a person or a model types over what
    was said or remembered reads every word instead (:func:`containing_every_word`).
    Case-insensitive AND accent-insensitive: ``unaccent()`` on both sides (the extension
    is installed by migration ``add_unaccent_ext_001``). LIKE wildcards in the reader's
    term are literal, so ``50%`` matches the text rather than everything
    (:func:`_folded_needle`).

    Args:
        words: The text column searched; a row holding no text there matches nothing.
        search: The string looked for.

    Returns:
        The SQL condition.
    """
    return holds(folded(words), search)


def search_words(search: str) -> tuple[str, ...]:
    """The words of a search: what stands between blanks, each once, in the order typed.

    A blank is what Python reads as whitespace (``str.split()``), the definition the
    routes' own check holds (``NOT_BLANK_PATTERN``). The punctuation around a word is
    set aside (:data:`SEARCH_WORD_EDGES`), and a word holds at least one letter or
    digit: a sign standing alone between two words (a dash, « & », a bullet) is not
    one, or « devis - toiture » would ask every message for a dash. A search holding
    no word at all is read as it stands, as one needle. The page cuts a search the
    same way, held equal by one table of cases
    (``apps/web/src/lib/__tests__/search-words.cases.json``), so it marks what the
    server found.

    Args:
        search: What the person, or a model, typed.

    Returns:
        The words; none for a blank search.
    """
    words: list[str] = []
    for chunk in search.split():
        word = chunk.strip(SEARCH_WORD_EDGES)
        if any(map(str.isalnum, word)) and word not in words:
            words.append(word)
    if words:
        return tuple(words)
    whole = search.strip()
    return (whole,) if whole else ()


def _words_or_refuse(search: str) -> tuple[str, ...]:
    """The words of a search, which holds at least one."""
    words = search_words(search)
    if not words:
        # ``ALL`` over no pattern is true of every row.
        raise ValueError("a blank search would match every row")
    return words


def containing_every_word(
    search: str, *columns: SQLColumnExpression[str | None]
) -> ColumnElement[bool]:
    """The condition « these columns contain every word of ``search`` », in any order.

    ONE reading for every search over what was said or remembered — the chat's search
    and the assistant's, the exchange history, the memory screen across all its
    memories, the journal — so two of them never disagree about what a search finds.
    Case- and accent-insensitive, a word being found inside a longer one; LIKE
    wildcards typed are literal. It never finds less than the one string the search
    was read as until 2026-12-24: a text holding that string holds each of its words.

    Several columns are read as one text: a word in a row's title and another in its
    content are both in what the row shows. The text is folded ONCE whatever the
    number of words (``unaccent(text) ILIKE ALL (ARRAY[…])``): measured on the
    development database, faster than one condition a word.

    Args:
        search: What the person, or a model, typed.
        columns: The text columns the row shows, at least one; a column holding no
            text for a row adds nothing to what that row shows.

    Returns:
        The SQL condition.

    Raises:
        ValueError: ``search`` is blank, or no column was given.
    """
    if not columns:
        raise ValueError("a search reads at least one text")
    patterns = [_folded_needle(word) for word in _words_or_refuse(search)]
    text = columns[0] if len(columns) == 1 else func.concat_ws(_COLUMN_BREAK, *columns)
    # No ESCAPE clause exists in this form: the backslash is PostgreSQL's default.
    return folded(text).ilike(all_(array(patterns)))


def first_position(words: SQLColumnExpression[str | None], search: str) -> ColumnElement[int]:
    """Where the first word of ``search`` a text holds stands in it, counted from one.

    The earliest of the words' positions, whichever word it is: where a piece of a
    long text is cut around what was searched. The position is the folded text's —
    close enough to place a window, which is then cut in the text itself.

    Args:
        words: The text column.
        search: What the person typed.

    Returns:
        The position; 0 when the text holds none of the words.

    Raises:
        ValueError: ``search`` is blank.
    """
    text = func.lower(folded(words))
    places = [
        func.nullif(func.strpos(text, func.lower(func.unaccent(word))), 0)
        for word in _words_or_refuse(search)
    ]
    # ``least`` ignores what a text does not hold; all absent, it answers NULL.
    return func.coalesce(func.least(*places), 0)


__all__ = [
    "LIKE_ESCAPE",
    "SEARCH_WORDS_DESCRIPTION",
    "SEARCH_WORD_EDGES",
    "containing",
    "containing_every_word",
    "escape_like",
    "first_position",
    "folded",
    "holds",
    "search_words",
]
