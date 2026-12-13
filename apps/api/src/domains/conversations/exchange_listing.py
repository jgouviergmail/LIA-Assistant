"""What a person reads of their own exchange history, on the memory screen (ADR-416).

The list is the history itself, the newest first: who said it, when, and the words. It
is the person's own record, read whatever its switch says — the switch stops what
ENTERS the history, never what its owner may read of it. A turn and a search are other
readers, and they do read the switch (``exchange_recall``, ``discussion_search``).

One statement a page. The ordering ends on the row's identifier and resumes by a keyset,
and a page says whether more follow, never a count it did not take (ADR-185). A search
reads the words as the chat's own search does (``containing``: case- and
accent-insensitive, wildcards literal). A long text is listed by a piece of itself —
its beginning, or what surrounds the words searched — and the cut is said on each side;
one exchange is read whole by its identifier, for its owner alone.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Row, SQLColumnExpression, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.sql_search import containing
from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.infrastructure.database.keyset import Keyset, older_than

__all__ = [
    "ExchangeListPage",
    "ListedExchange",
    "count_exchanges",
    "list_exchanges",
    "read_exchange",
]

#: The share of a window that comes before the words it was cut around.
_LEAD_FRACTION = 4


@dataclass(frozen=True, slots=True)
class ListedExchange:
    """One exchange as its owner reads it.

    Attributes:
        id: The history's own row: what a page resumes after, and what is read whole.
        author: Who said it.
        written_at: When it was said (UTC).
        words: What was said — the whole of it, or a piece when it is long.
        cut_before: Whether text was left out before the piece.
        cut_after: Whether text was left out after it.
        automated: A routine's instruction replayed by the scheduler, not words the
            person typed then.
    """

    id: UUID
    author: ExchangeAuthor
    written_at: datetime
    words: str
    cut_before: bool
    cut_after: bool
    automated: bool


@dataclass(frozen=True, slots=True)
class ExchangeListPage:
    """A page of the list, newest first, and whether older exchanges follow."""

    items: list[ListedExchange]
    has_more: bool


def _piece(
    words: SQLColumnExpression[str], search: str | None, width: int
) -> tuple[ColumnElement[str], ColumnElement[bool], ColumnElement[bool]]:
    """The piece of a text a page carries, and whether text was left out on each side.

    Args:
        words: The text.
        search: The words searched, around which a long text is cut; None lists its
            beginning.
        width: The most characters a page carries of one text.

    Returns:
        The piece, « text before it was left out », « text after it was left out ».
    """
    length = func.char_length(words)
    # Where the words stand, read as the search reads them. The position is the folded
    # text's — close enough to place a window, which is then cut in the text itself.
    found = (
        func.strpos(func.lower(func.unaccent(words)), func.lower(func.unaccent(search)))
        if search is not None
        else literal(0)
    )
    # A share of the window before the words, the rest after; never past either end.
    begin = func.greatest(1, func.least(found - width // _LEAD_FRACTION, length - width + 1))
    return func.substr(words, begin, width), begin > 1, begin + width - 1 < length


def _of_owner(owner: UUID, search: str | None) -> list[ColumnElement[bool]]:
    """The ONE filter a page and its count read (ADR-185): the owner's, and the words."""
    clauses: list[ColumnElement[bool]] = [ExchangeRecord.user_id == owner]
    if search is not None:
        clauses.append(containing(ExchangeRecord.words, search))
    return clauses


def _listed(row: Row[Any]) -> ListedExchange:
    return ListedExchange(
        id=row.id,
        author=row.author,
        written_at=row.written_at,
        words=row.words,
        cut_before=bool(row.cut_before),
        cut_after=bool(row.cut_after),
        automated=bool(row.automated),
    )


async def list_exchanges(
    db: AsyncSession,
    owner: UUID,
    *,
    limit: int,
    width: int,
    before: Keyset | None = None,
    search: str | None = None,
    offset: int = 0,
) -> ExchangeListPage:
    """A page of what an account's history holds, the newest first.

    Args:
        db: A session; the read is one statement, no transaction is kept.
        owner: The account — and no other's.
        limit: The page size.
        width: The most characters a page carries of one text.
        before: Where the page resumes (the last exchange served), or None.
        search: The words to find, or None to list everything; a blank term is
            refused, since it would match everything.
        offset: How many exchanges the page skips: how the memory screen's search over
            every memory pages one of them (:func:`count_exchanges` beside it). Never
            with ``before``, which resumes the list by its keyset.

    Returns:
        The page and whether older exchanges follow.

    Raises:
        ValueError: ``search`` is blank, ``offset`` is negative, or both ``before`` and
            an ``offset`` were given.
    """
    if search is not None and not search.strip():
        raise ValueError("a blank search would match every exchange")
    if offset < 0 or (offset and before is not None):
        raise ValueError("a page resumes by its keyset or skips by an offset, never both")
    piece, cut_before, cut_after = _piece(ExchangeRecord.words, search, width)
    stmt = select(
        ExchangeRecord.id,
        ExchangeRecord.author,
        ExchangeRecord.written_at,
        piece.label("words"),
        cut_before.label("cut_before"),
        cut_after.label("cut_after"),
        ExchangeRecord.automated,
    ).where(*_of_owner(owner, search))
    if before is not None:
        stmt = stmt.where(older_than(ExchangeRecord.written_at, ExchangeRecord.id, before))
    stmt = stmt.order_by(ExchangeRecord.written_at.desc(), ExchangeRecord.id.desc())
    rows = (await db.execute(stmt.offset(offset).limit(limit + 1))).all()
    return ExchangeListPage(
        items=[_listed(row) for row in rows[:limit]], has_more=len(rows) > limit
    )


async def count_exchanges(db: AsyncSession, owner: UUID, search: str) -> int:
    """How many exchanges of an account's history contain the words, exactly (ADR-185).

    Args:
        db: A session; one aggregate.
        owner: The account — and no other's.
        search: The words searched, read as :func:`list_exchanges` reads them.

    Returns:
        The count over the whole history, never a page's size.

    Raises:
        ValueError: ``search`` is blank.
    """
    if not search.strip():
        raise ValueError("a blank search would match every exchange")
    count = await db.scalar(select(func.count(ExchangeRecord.id)).where(*_of_owner(owner, search)))
    return int(count or 0)


async def read_exchange(db: AsyncSession, owner: UUID, exchange_id: UUID) -> ListedExchange | None:
    """One exchange, whole, for its owner.

    Args:
        db: A session; one read.
        owner: The account the exchange must belong to.
        exchange_id: The history's row.

    Returns:
        The exchange with all its words, or None when the account holds no such one.
    """
    row = (
        await db.execute(
            select(
                ExchangeRecord.id,
                ExchangeRecord.author,
                ExchangeRecord.written_at,
                ExchangeRecord.words,
                literal(False).label("cut_before"),
                literal(False).label("cut_after"),
                ExchangeRecord.automated,
            ).where(ExchangeRecord.user_id == owner, ExchangeRecord.id == exchange_id)
        )
    ).one_or_none()
    return _listed(row) if row is not None else None
