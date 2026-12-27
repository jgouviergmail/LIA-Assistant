"""One search over every memory the person holds, for the memory screen (owner request 2026-12-12).

The person's guideline names four memories: the facts, the rules and directives, what was
said, and LIA's journal. The memory screen shows the first in two parts by lifetime and the
rules beside them (ADR-415), the exchange history under them (ADR-416), and the journal has
a section of its own. One search reads them all, with the ONE reading every search over the
person's records uses (``core.sql_search.containing_every_word``: every word, in any order,
case- and accent-insensitive, wildcards literal), and answers for each part a page of its
matches, the newest first, beside the exact count of them all (ADR-185). A part is paged
further on its own.

What is read is the live set the screen shows: a forgotten fact is in the trail, not among
the memories; the history is its owner's to read whatever its switch says (ADR-416); an
archived journal entry is still the journal's, and says so.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import EXCHANGE_HISTORY_LIST_WORDS_MAX_CHARS
from src.domains.conversations.exchange_listing import (
    ListedExchange,
    count_exchanges,
    list_exchanges,
)
from src.domains.journals.models import JournalEntry
from src.domains.journals.repository import JournalEntryRepository
from src.domains.memories.models import Memory, MemoryPart
from src.domains.memories.repository import MemoryRepository

__all__ = [
    "MEMORY_PARTS",
    "Found",
    "MemoryScreenSearch",
    "search_exchanges",
    "search_journal",
    "search_memory_part",
    "search_screen",
]

#: The memory parts, from the strongest to the weakest — the screen's own order.
MEMORY_PARTS: Final[tuple[MemoryPart, ...]] = ("directives", "lasting", "passing")


@dataclass(frozen=True, slots=True)
class Found[T]:
    """A page of one part's matches and the exact count of them all."""

    items: list[T]
    total: int


@dataclass(frozen=True, slots=True)
class MemoryScreenSearch:
    """The first page of every part, each beside its exact count."""

    directives: Found[Memory]
    lasting: Found[Memory]
    passing: Found[Memory]
    exchanges: Found[ListedExchange]
    journal: Found[JournalEntry]


async def search_memory_part(
    db: AsyncSession, owner: UUID, part: MemoryPart, words: str, *, limit: int, offset: int = 0
) -> Found[Memory]:
    """A page of one memory part's matches and their count.

    Args:
        db: A read session.
        owner: The account — and no other's.
        part: The part of the screen.
        words: What the person typed; a blank term is refused.
        limit: The page size.
        offset: How many matches the page skips.

    Returns:
        The page and the count.
    """
    items, total = await MemoryRepository(db).search_part(
        owner, part, words, limit=limit, offset=offset
    )
    return Found(items=items, total=total)


async def search_exchanges(
    db: AsyncSession, owner: UUID, words: str, *, limit: int, offset: int = 0
) -> Found[ListedExchange]:
    """A page of the exchanges that contain the words, and their count.

    A long exchange is listed by the piece around the first word found, the cut said,
    as the history's own list shows it.

    Args:
        db: A read session.
        owner: The account — and no other's.
        words: What the person typed; a blank term is refused.
        limit: The page size.
        offset: How many matches the page skips.

    Returns:
        The page and the count.
    """
    total = await count_exchanges(db, owner, words)
    page = await list_exchanges(
        db,
        owner,
        limit=limit,
        width=EXCHANGE_HISTORY_LIST_WORDS_MAX_CHARS,
        search=words,
        offset=offset,
    )
    return Found(items=page.items, total=total)


async def search_journal(
    db: AsyncSession, owner: UUID, words: str, *, limit: int, offset: int = 0
) -> Found[JournalEntry]:
    """A page of LIA's journal entries whose title or content holds the words, and their count.

    Args:
        db: A read session.
        owner: The account — and no other's.
        words: What the person typed; a blank term is refused.
        limit: The page size.
        offset: How many matches the page skips.

    Returns:
        The page and the count.
    """
    entries, total = await JournalEntryRepository(db).get_for_user(
        owner, limit=limit, offset=offset, words=words
    )
    return Found(items=entries, total=total)


async def search_screen(
    db: AsyncSession, owner: UUID, words: str, *, limit: int
) -> MemoryScreenSearch:
    """The first page of every part of the memory screen for one search.

    The parts are read one after the other on ONE session, which SQLAlchemy forbids to
    share between concurrent tasks; each read narrows to the owner's rows by their index
    before the words are read.

    Args:
        db: A read session.
        owner: The account — and no other's.
        words: What the person typed; a blank term is refused.
        limit: The page size of each part.

    Returns:
        Every part's first page and count.
    """
    directives, lasting, passing = [
        await search_memory_part(db, owner, part, words, limit=limit) for part in MEMORY_PARTS
    ]
    return MemoryScreenSearch(
        directives=directives,
        lasting=lasting,
        passing=passing,
        exchanges=await search_exchanges(db, owner, words, limit=limit),
        journal=await search_journal(db, owner, words, limit=limit),
    )
