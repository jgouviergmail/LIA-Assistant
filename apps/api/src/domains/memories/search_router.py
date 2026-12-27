"""The memory screen's search over every memory (owner request 2026-12-12).

Mounted by the memories router ahead of ``/{memory_id}`` (``search`` would otherwise read as
a memory's identifier). One search answers every part's first page beside its exact count
(``screen_search``); a part is paged further on its own route.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    CONVERSATION_SEARCH_MAX_LENGTH,
    CONVERSATION_SEARCH_MIN_LENGTH,
    MEMORY_SEARCH_OFFSET_MAX,
    MEMORY_SEARCH_PAGE_SIZE_DEFAULT,
    MEMORY_SEARCH_PAGE_SIZE_MAX,
    NOT_BLANK_PATTERN,
)
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.core.sql_search import SEARCH_WORDS_DESCRIPTION
from src.domains.conversations.exchange_history_schemas import ExchangeListItem
from src.domains.conversations.exchange_listing import ListedExchange
from src.domains.journals.models import JournalEntry
from src.domains.journals.schemas import JournalEntryResponse
from src.domains.memories.forgetting import fading_days_of
from src.domains.memories.models import Memory, MemoryPart
from src.domains.memories.read_models import memory_to_response
from src.domains.memories.schemas import (
    MemorySearchExchanges,
    MemorySearchJournal,
    MemorySearchMemories,
    MemorySearchResponse,
)
from src.domains.memories.screen_search import (
    Found,
    search_exchanges,
    search_journal,
    search_memory_part,
    search_screen,
)
from src.domains.users.models import User
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()


# The words a search over every memory reads: the bounds the chat's search holds, and at
# least one character that is no blank (« two spaces » would match every row).
_SearchWords = Annotated[
    str,
    Query(
        min_length=CONVERSATION_SEARCH_MIN_LENGTH,
        max_length=CONVERSATION_SEARCH_MAX_LENGTH,
        pattern=NOT_BLANK_PATTERN,
        description=SEARCH_WORDS_DESCRIPTION,
    ),
]
_SearchLimit = Annotated[
    int,
    Query(ge=1, le=MEMORY_SEARCH_PAGE_SIZE_MAX, description="Matches in a page of a part"),
]
_SearchOffset = Annotated[
    int, Query(ge=0, le=MEMORY_SEARCH_OFFSET_MAX, description="Matches the page skips")
]


@router.get(
    "/search",
    response_model=MemorySearchResponse,
    summary="Search every memory",
    description=(
        "One search over every memory the person holds — the rules and directives, the "
        "facts that last, the facts that pass, what was said (the exchange history) and "
        "LIA's journal — read as the chat's search reads words. Each part answers a page "
        "of its matches, the newest first, beside the exact count of them all."
    ),
)
async def search_every_memory(
    q: _SearchWords,
    limit: _SearchLimit = MEMORY_SEARCH_PAGE_SIZE_DEFAULT,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> MemorySearchResponse:
    """Search every memory of the current user at once."""
    found = await search_screen(db, user.id, q, limit=limit)
    days = fading_days_of(user)
    logger.info(
        "memories_searched",
        user_id=str(user.id),
        directives=found.directives.total,
        lasting=found.lasting.total,
        passing=found.passing.total,
        exchanges=found.exchanges.total,
        journal=found.journal.total,
    )
    return MemorySearchResponse(
        query=q,
        directives=_memories_found(found.directives, days),
        lasting=_memories_found(found.lasting, days),
        passing=_memories_found(found.passing, days),
        exchanges=_exchanges_found(found.exchanges),
        journal=_journal_found(found.journal),
    )


@router.get(
    "/search/exchanges",
    response_model=MemorySearchExchanges,
    summary="Search what was said, a page further",
)
async def search_exchanges_further(
    q: _SearchWords,
    limit: _SearchLimit = MEMORY_SEARCH_PAGE_SIZE_DEFAULT,
    offset: _SearchOffset = 0,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> MemorySearchExchanges:
    """A further page of the exchanges the search finds."""
    return _exchanges_found(await search_exchanges(db, user.id, q, limit=limit, offset=offset))


@router.get(
    "/search/journal",
    response_model=MemorySearchJournal,
    summary="Search LIA's journal, a page further",
)
async def search_journal_further(
    q: _SearchWords,
    limit: _SearchLimit = MEMORY_SEARCH_PAGE_SIZE_DEFAULT,
    offset: _SearchOffset = 0,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> MemorySearchJournal:
    """A further page of LIA's journal entries the search finds."""
    return _journal_found(await search_journal(db, user.id, q, limit=limit, offset=offset))


@router.get(
    "/search/{part}",
    response_model=MemorySearchMemories,
    summary="Search one memory part, a page further",
)
async def search_memory_part_further(
    part: MemoryPart,
    q: _SearchWords,
    limit: _SearchLimit = MEMORY_SEARCH_PAGE_SIZE_DEFAULT,
    offset: _SearchOffset = 0,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> MemorySearchMemories:
    """A further page of one memory part the search finds."""
    found = await search_memory_part(db, user.id, part, q, limit=limit, offset=offset)
    return _memories_found(found, fading_days_of(user))


def _memories_found(found: Found[Memory], days: int | None) -> MemorySearchMemories:
    return MemorySearchMemories(
        items=[memory_to_response(memory, days) for memory in found.items], total=found.total
    )


def _exchanges_found(found: Found[ListedExchange]) -> MemorySearchExchanges:
    return MemorySearchExchanges(
        items=[ExchangeListItem.model_validate(item) for item in found.items], total=found.total
    )


def _journal_found(found: Found[JournalEntry]) -> MemorySearchJournal:
    return MemorySearchJournal(
        items=[JournalEntryResponse.model_validate(entry) for entry in found.items],
        total=found.total,
    )
