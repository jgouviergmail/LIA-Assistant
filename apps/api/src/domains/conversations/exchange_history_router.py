"""The person's exchange history, at their hand (ADR-416).

Three operations: read whether what is said is kept, for how many days and how much
the history holds; switch it or set the count; empty it. Each answers the state after
the act, read from the database, so the screen never works a figure out.

The history has no instance switch and no capability of its own: it is on for every
account (owner decision of 2026-12-10), and each person switches theirs here.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    CONVERSATION_HISTORY_CURSOR_MAX_LENGTH,
    CONVERSATION_SEARCH_MAX_LENGTH,
    CONVERSATION_SEARCH_MIN_LENGTH,
    EXCHANGE_HISTORY_LIST_PAGE_SIZE_DEFAULT,
    EXCHANGE_HISTORY_LIST_PAGE_SIZE_MAX,
    EXCHANGE_HISTORY_LIST_WORDS_MAX_CHARS,
    NOT_BLANK_PATTERN,
)
from src.core.dependencies import get_db
from src.core.exceptions import raise_not_found_or_unauthorized
from src.core.session_dependencies import get_current_active_session
from src.core.sql_search import SEARCH_WORDS_DESCRIPTION
from src.domains.conversations.exchange_history import (
    erase_exchanges,
    exchange_history_state,
    set_exchange_history,
)
from src.domains.conversations.exchange_history_schemas import (
    ExchangeHistorySettingsResponse,
    ExchangeHistorySettingsUpdate,
    ExchangeListItem,
    ExchangeListResponse,
)
from src.domains.conversations.exchange_listing import list_exchanges, read_exchange
from src.domains.conversations.history_cursor import encode_exchange_cursor, exchange_position
from src.domains.users.models import User
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/exchange-history", tags=["Exchange history"])


async def _settings(db: AsyncSession, owner: UUID) -> ExchangeHistorySettingsResponse:
    """The history's state as the database holds it now."""
    state = await exchange_history_state(db, owner)
    return ExchangeHistorySettingsResponse(
        enabled=state.enabled, retention_days=state.retention_days, total=state.total
    )


@router.get(
    "/settings",
    response_model=ExchangeHistorySettingsResponse,
    summary="Read the exchange history's settings",
    description=(
        "Whether what is said in the person's discussions is kept, their count of days "
        "with its bounds, and the exact number of exchanges the history holds."
    ),
)
async def get_exchange_history_settings(
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ExchangeHistorySettingsResponse:
    """Read the person's exchange history settings."""
    return await _settings(db, user.id)


@router.patch(
    "/settings",
    response_model=ExchangeHistorySettingsResponse,
    summary="Switch the exchange history or set its count of days",
    description=(
        "Switched off, nothing new enters the history and what it holds ages out. A "
        "shorter count erases, at the next nightly pass, the exchanges it leaves behind."
    ),
)
async def update_exchange_history_settings(
    data: ExchangeHistorySettingsUpdate,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ExchangeHistorySettingsResponse:
    """Write the person's switch, their count of days, or both."""
    await set_exchange_history(
        db, user.id, enabled=data.enabled, retention_days=data.retention_days
    )
    await db.commit()
    logger.info(
        "exchange_history_settings_set",
        user_id=str(user.id),
        enabled=data.enabled,
        retention_days=data.retention_days,
    )
    return await _settings(db, user.id)


@router.get(
    "",
    response_model=ExchangeListResponse,
    summary="List the exchange history",
    description=(
        "What the person's history holds, the newest first: who said it, when, and the "
        "words — a piece of them when they are long, the cut said on each side. `q` keeps "
        "the exchanges that contain every word of it, in any order, a long one listed by "
        "the piece around the first word found. The history is listed to its owner "
        "whatever its switch says."
    ),
)
async def list_exchange_history(
    q: Annotated[
        str | None,
        Query(
            min_length=CONVERSATION_SEARCH_MIN_LENGTH,
            max_length=CONVERSATION_SEARCH_MAX_LENGTH,
            pattern=NOT_BLANK_PATTERN,
            description=f"{SEARCH_WORDS_DESCRIPTION}. Omitted, every exchange is listed",
        ),
    ] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=EXCHANGE_HISTORY_LIST_PAGE_SIZE_MAX, description="Exchanges in a page"),
    ] = EXCHANGE_HISTORY_LIST_PAGE_SIZE_DEFAULT,
    cursor: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=CONVERSATION_HISTORY_CURSOR_MAX_LENGTH,
            description="Opaque next_cursor of the preceding page.",
        ),
    ] = None,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ExchangeListResponse:
    """List a page of the person's exchange history."""
    page = await list_exchanges(
        db,
        user.id,
        limit=limit,
        width=EXCHANGE_HISTORY_LIST_WORDS_MAX_CHARS,
        before=exchange_position(cursor),
        search=q,
    )
    last = page.items[-1] if page.has_more and page.items else None
    return ExchangeListResponse(
        items=[ExchangeListItem.model_validate(item) for item in page.items],
        has_more=page.has_more,
        next_cursor=encode_exchange_cursor(last.written_at, last.id) if last else None,
    )


@router.get(
    "/{exchange_id}",
    response_model=ExchangeListItem,
    summary="Read one exchange whole",
    description=(
        "Everything that was said in one exchange of the person's history, for a text "
        "the list cut. Another account's exchange and an unknown one answer alike."
    ),
)
async def read_exchange_whole(
    exchange_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ExchangeListItem:
    """Read one exchange of the person's history with all its words."""
    exchange = await read_exchange(db, user.id, exchange_id)
    if exchange is None:
        raise_not_found_or_unauthorized("exchange", exchange_id)
    return ExchangeListItem.model_validate(exchange)


@router.delete(
    "",
    response_model=ExchangeHistorySettingsResponse,
    summary="Empty the exchange history",
    description=(
        "Erase, for good, everything the person's exchange history holds. Their "
        "discussions, memories and journal are not touched; the switch and the count "
        "stay as they are."
    ),
)
async def erase_exchange_history(
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ExchangeHistorySettingsResponse:
    """Erase everything the person's exchange history holds."""
    erased = await erase_exchanges(db, user.id)
    await db.commit()
    logger.info("exchange_history_erased", user_id=str(user.id), erased=erased)
    return await _settings(db, user.id)
