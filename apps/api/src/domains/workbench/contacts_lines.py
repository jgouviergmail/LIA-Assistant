"""What a contact and the person exchanged by phone (2026-11-07).

Calls use the contact's saved numbers. Text previews match those numbers and the SMS identity
used in Relations. Each reader owns its sessions and reports its status independently. A call
shows when it happened, its purpose and outcome. A text shows its time and an excerpt.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import structlog
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import WORKBENCH_CONTACT_HISTORY_CALLS_SCAN, WORKBENCH_CONTACT_HISTORY_ITEMS
from src.core.exceptions import AuthorizationError, BaseAPIException
from src.domains.sms.constants import SMS_CARD_EXCERPT_CHARS
from src.domains.sms.relation_reader import LineText, texts_from_contact, texts_from_lines
from src.domains.telephony.number_calls import PlacedCall, calls_to_lines
from src.domains.workbench.schemas.contacts import HistoryCall, HistorySource, HistoryText
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

#: What ``require_capability_fresh`` raises for a switched-off capability: the SMS page's and the
#: calls list's own refusal, read here as « not offered », never as a failure.
_SWITCHED_OFF: Final = "CAPABILITY_DISABLED"


@dataclass(frozen=True, slots=True)
class PhoneHistory:
    """The calls and texts with a contact, each source saying why it has nothing."""

    telephony: HistorySource
    calls: list[HistoryCall]
    calls_window: int
    calls_cut: bool
    sms: HistorySource
    texts: list[HistoryText]
    texts_window: int
    texts_cut: bool


async def phone_history(
    user_id: UUID, phones: list[str], *, name: str | None = None
) -> PhoneHistory:
    """The latest calls and texts associated with a contact.

    Args:
        user_id: The account.
        phones: The contact's saved numbers.
        name: The contact's saved name for SMS resolution.

    Returns:
        The latest exchanges and status of each source.
    """
    calls_source: HistorySource = "not_requested"
    texts_source: HistorySource = "not_requested"
    calls: list[HistoryCall] = []
    texts: list[HistoryText] = []
    calls_cut = texts_cut = False
    if phones:
        placed, calls_source = await _read(
            "telephony",
            _in_session(
                lambda db: calls_to_lines(
                    db,
                    user_id,
                    phones,
                    limit=WORKBENCH_CONTACT_HISTORY_ITEMS,
                    scan=WORKBENCH_CONTACT_HISTORY_CALLS_SCAN,
                )
            ),
        )
        if placed is not None:
            calls, calls_cut = [_call_line(call) for call in placed.calls], placed.cut
    if name is not None or phones:
        reading = (
            texts_from_contact(user_id, phones, name=name, limit=WORKBENCH_CONTACT_HISTORY_ITEMS)
            if name is not None
            else _in_session(
                lambda db: texts_from_lines(
                    db, user_id, phones, limit=WORKBENCH_CONTACT_HISTORY_ITEMS
                )
            )
        )
        received, texts_source = await _read("sms", reading)
        if received is not None:
            texts, texts_cut = [_text_line(text) for text in received.texts], received.cut
    return PhoneHistory(
        telephony=calls_source,
        calls=calls,
        calls_window=WORKBENCH_CONTACT_HISTORY_CALLS_SCAN,
        calls_cut=calls_cut,
        sms=texts_source,
        texts=texts,
        texts_window=settings.sms_directory_max_contacts,
        texts_cut=texts_cut,
    )


async def _in_session[T](reading: Callable[[AsyncSession], Awaitable[T | None]]) -> T | None:
    """Open a session for a reader that only queries local records."""
    async with get_db_context() as db:
        return await reading(db)


async def _read[T](source: str, reading: Awaitable[T | None]) -> tuple[T | None, HistorySource]:
    """Report a source's result or the reason it could not be read."""
    try:
        found = await reading
    except AuthorizationError as refusal:
        if _code_of(refusal) == _SWITCHED_OFF:
            return None, "disabled"
        _say_unavailable(source, refusal)
        return None, "unavailable"
    except (BaseAPIException, SQLAlchemyError) as failure:
        _say_unavailable(source, failure)
        return None, "unavailable"
    return found, ("disabled" if found is None else "used")


def _code_of(refusal: BaseAPIException) -> str | None:
    detail = refusal.detail
    code = detail.get("error_code") if isinstance(detail, dict) else None
    return code if isinstance(code, str) else None


def _say_unavailable(source: str, failure: Exception) -> None:
    error_code = _code_of(failure) if isinstance(failure, BaseAPIException) else None
    logger.warning(
        "contact_history_source_unavailable",
        source=source,
        error_type=type(failure).__name__,
        error_code=error_code,
    )


def _call_line(call: PlacedCall) -> HistoryCall:
    return HistoryCall(
        id=call.id,
        at=call.at,
        status=call.status,
        outcome=call.outcome,
        seconds=call.seconds,
        purpose=call.purpose,
    )


def _text_line(text: LineText) -> HistoryText:
    return HistoryText(
        id=text.id,
        at=text.at,
        excerpt=text.body[:SMS_CARD_EXCERPT_CHARS],
        truncated=len(text.body) > SMS_CARD_EXCERPT_CHARS,
    )


__all__ = ["PhoneHistory", "phone_history"]
