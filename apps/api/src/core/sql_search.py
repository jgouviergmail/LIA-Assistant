"""What a person typed, turned into a literal SQL search needle.

``LIKE``'s two metacharacters are ordinary text to whoever typed them: ``_``
is what a person writes in a snake_case title, ``%`` what they write in a rate.
Measured on a real PostgreSQL server (ADR-276 cold review, 2026-09-10): a board
search for ``_`` returned EVERY ticket, and ``100%`` matched « Budget 1000
euros ».

In ``core`` rather than in ``domains/shared`` for one reason, and it is not
taste: ``shared`` already imports ``conversations`` (the provenance
repository), so a conversations module importing back would close a runtime
cycle the F009 ratchet counts. This is a primitive with no domain — every layer
may import ``core``, and ``core`` imports no domain — which is exactly what a
helper four domains need has to be.
"""

from __future__ import annotations

from sqlalchemy import ColumnElement, SQLColumnExpression, func

#: The character ``LIKE`` escapes with. It must be passed to the comparison as
#: ``escape=`` alongside every term prepared here: a pattern escaped with one
#: character and matched with another means nothing at all.
LIKE_ESCAPE = "\\"


def escape_like(term: str) -> str:
    """Turn a search term into a literal ``LIKE`` needle.

    The escape character is escaped FIRST, or a backslash the person typed
    would escape the character after it and hand the wildcard back.

    Args:
        term: What the person typed.

    Returns:
        The term with every ``LIKE`` metacharacter escaped. The caller must
        pass ``escape=LIKE_ESCAPE`` to the comparison.
    """
    return (
        term.replace(LIKE_ESCAPE, LIKE_ESCAPE * 2)
        .replace("%", f"{LIKE_ESCAPE}%")
        .replace("_", f"{LIKE_ESCAPE}_")
    )


def containing(words: SQLColumnExpression[str], search: str) -> ColumnElement[bool]:
    """The condition « these words contain ``search`` »: how a person's search reads words.

    ONE reading for every search over the person's own words — the chat's history, the
    exchange history, the memory screen across all its memories — so two of them never
    disagree about what a word matches. Case-insensitive AND accent-insensitive:
    ``unaccent()`` on both sides, the approach the admin user search already uses (the
    extension is installed by migration ``add_unaccent_ext_001``). LIKE wildcards in the
    reader's term are escaped through :func:`escape_like`, so ``50%`` matches the literal
    text rather than everything.

    Args:
        words: The text column searched.
        search: What the reader typed.

    Returns:
        The SQL condition.
    """
    escaped = escape_like(search)
    return func.unaccent(words).ilike(func.unaccent(f"%{escaped}%"), escape=LIKE_ESCAPE)


__all__ = ["LIKE_ESCAPE", "containing", "escape_like"]
