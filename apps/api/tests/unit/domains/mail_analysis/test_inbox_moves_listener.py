"""What LIA's acts did to the person's mailbox, applied by the analysis (2026-12-03, 2026-12-12).

The mails moved go through the database (``tests/integration/.../test_service_pg.py`` proves it
on PostgreSQL). Pinned here: a label or folder of the person's own made, renamed or deleted
forgets the listing kept of that mailbox, and opens no database for it; a move alone forgets
nothing.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis.inbox_moves import apply_inbox_moves
from src.domains.mail_analysis.source import MailSource
from src.domains.shared.inbox_moves import InboxMoves

pytestmark = pytest.mark.unit

_MODULE = "src.domains.mail_analysis.inbox_moves"
USER = uuid4()
BINDING = "camille@gmail.example"
SOURCE = MailSource(provider=ConnectorType.GOOGLE_GMAIL, binding=BINDING)


def _repository() -> MagicMock:
    items = MagicMock()
    items.mark_left = AsyncMock(return_value=0)
    items.bring_back = AsyncMock(return_value=0)
    items.settle_labels = AsyncMock(return_value=0)
    return items


@asynccontextmanager
async def _session() -> AsyncIterator[object]:
    yield object()


class TestTheLabelsChanged:
    async def test_the_listing_kept_is_forgotten_and_no_database_opened(self) -> None:
        forget = AsyncMock()
        opened = MagicMock(side_effect=_session)

        with (
            patch(f"{_MODULE}.forget_labels", new=forget),
            patch(f"{_MODULE}.get_db_context", new=opened),
        ):
            await apply_inbox_moves(InboxMoves(USER, "google_gmail", BINDING, labels_changed=True))

        forget.assert_awaited_once_with(USER, SOURCE)
        opened.assert_not_called()

    async def test_mails_moved_alone_forget_nothing(self) -> None:
        forget = AsyncMock()
        items = _repository()

        with (
            patch(f"{_MODULE}.forget_labels", new=forget),
            patch(f"{_MODULE}.get_db_context", new=_session),
            patch(f"{_MODULE}.MailAnalysisItemRepository", return_value=items),
        ):
            await apply_inbox_moves(InboxMoves(USER, "google_gmail", BINDING, left=("m1",)))

        forget.assert_not_awaited()
        items.mark_left.assert_awaited_once()
