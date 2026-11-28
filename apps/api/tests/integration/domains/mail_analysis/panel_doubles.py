"""What a reading of the panel stands on in a PostgreSQL test: sealed words, an open mailbox.

Shared by the panel's tests and the assistant's tool that reads the same panel
(``test_panel_pg``, ``test_inbox_analysis_tool_pg``): a row analysed and ready, its words sealed
as the analysis seals them; the mailbox a double — opened (or not, and why), its answers given
by the test —, the instance offering the analysis, no ceiling, the clock at :data:`rows.NOW`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.time_utils import resolve_user_timezone
from src.domains.connectors.active_client import ActiveClient, ClientUnavailable
from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis import panel
from src.domains.mail_analysis.privacy import MailHeader, seal_header
from src.domains.mail_analysis.record import recorded, seal_record
from src.domains.mail_analysis.sender import MailSender
from src.domains.mail_analysis.sort import SortedMail
from src.domains.mail_analysis.vocabulary import MailAnalysisStatus, MailNature, MailPriority
from src.domains.users.models import User
from tests.integration.domains.mail_analysis.rows import GMAIL, NOW


def sealed_header(subject: str) -> str:
    """A mail's header as the analysis seals it, from Claire."""
    return seal_header(
        MailHeader(sender_name="Claire", sender_address="claire@example.com", subject=subject)
    )


def sealed_analysis(summary: str, nature: MailNature) -> str:
    """A sort's record as the analysis seals it, saying ``summary``."""
    sorted_mail = SortedMail(
        nature=nature,
        priority=MailPriority.NORMAL,
        summary=summary,
        deadline=None,
        needs=(),
        items=(),
        event_start=None,
        event_on=None,
        event_was=None,
        bill=None,
        amount_refused=False,
        copy_settled=False,
        pay_settled=False,
        start_refused=False,
    )
    return seal_record(recorded(sorted_mail, None, MailSender("unknown")))


def ready(nature: MailNature, priority: MailPriority, subject: str, **values: Any) -> dict:
    """The columns of a row whose analysis is done, about ``subject``."""
    return {
        "status": MailAnalysisStatus.READY,
        "nature": nature,
        "priority": priority,
        "header_encrypted": sealed_header(subject),
        "analysis_encrypted": sealed_analysis(f"About {subject}.", nature),
        **values,
    }


def install_mailbox(
    monkeypatch: pytest.MonkeyPatch,
    *,
    answered: dict[str, Any] | None = None,
    unavailable: ClientUnavailable | None = None,
) -> AsyncMock:
    """The panel's mailbox a double: open on :data:`rows.GMAIL`, or not, and why.

    Returns:
        The reply-state door, answering ``answered``.
    """
    door = AsyncMock(return_value=answered or {})

    @asynccontextmanager
    async def opened(_category: str, _user_id: UUID) -> AsyncIterator[object]:
        if unavailable is not None:
            yield unavailable
            return
        yield ActiveClient(
            client=object(), connector_type=ConnectorType.GOOGLE_GMAIL, preferred_name=None
        )

    monkeypatch.setattr(panel, "open_active_client", opened)
    monkeypatch.setattr(panel, "source_of", lambda _opened: GMAIL)
    monkeypatch.setattr(panel, "answered_of", door)
    monkeypatch.setattr(panel, "analysis_available", AsyncMock(return_value=True))
    monkeypatch.setattr(panel, "spend_blocked", AsyncMock(return_value=False))
    monkeypatch.setattr(panel, "_now", lambda: NOW)
    return door


async def reader_of(engine: AsyncEngine, owner: UUID) -> tuple[UUID, ZoneInfo]:
    """Who reads the panel, and on which wall: the account and its display zone."""
    async with AsyncSession(engine) as db:
        user = await db.get(User, owner)
        assert user is not None
        return user.id, resolve_user_timezone(user)


__all__ = [
    "install_mailbox",
    "reader_of",
    "ready",
    "sealed_analysis",
    "sealed_header",
]
