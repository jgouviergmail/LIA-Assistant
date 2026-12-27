"""What the connector's card counts of the mailbox — on real PostgreSQL.

One aggregate over the account's own rows (ADR-185): every e-mail received, those LIA
replied to, those set aside, and among them the ones that named the person's address
without proving it — the count that explains a silence.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import FIELD_OAUTH_ACCOUNT_EMAIL
from src.core.security import encrypt_data
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.lia_mailbox.models import LiaMailboxMessage, ReceivedStatus
from src.domains.lia_mailbox.schemas import LiaMailboxCounts
from src.domains.lia_mailbox.view import read_mailbox_view
from src.domains.users.models import User

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 23, 9, 30, tzinfo=UTC)


async def _mailbox(
    db: AsyncSession, user_id: UUID, status: ConnectorStatus = ConnectorStatus.ACTIVE
) -> None:
    db.add(
        Connector(
            user_id=user_id,
            connector_type=ConnectorType.GOOGLE_LIA_MAILBOX,
            status=status,
            scopes=[],
            credentials_encrypted=encrypt_data(
                ConnectorCredentials(access_token="a", refresh_token="r").model_dump_json()
            ),
            connector_metadata={FIELD_OAUTH_ACCOUNT_EMAIL: "lia@example.com"},
        )
    )
    await db.flush()


async def _received(
    db: AsyncSession, user_id: UUID, status: ReceivedStatus, reason: str | None = None
) -> None:
    waits = status is ReceivedStatus.PENDING
    db.add(
        LiaMailboxMessage(
            user_id=user_id,
            gmail_message_id=uuid4().hex,
            gmail_thread_id="thread",
            received_at=NOW,
            status=status,
            reason=reason,
            settled_at=None if waits else NOW,
        )
    )
    await db.flush()


async def test_the_card_counts_exactly_what_the_ledger_holds(
    async_session: AsyncSession, test_user: User
) -> None:
    await _mailbox(async_session, test_user.id)
    for status, reason in [
        (ReceivedStatus.ANSWERED, None),
        (ReceivedStatus.ANSWERED, None),
        # A question LIA asked is a reply too.
        (ReceivedStatus.ASKED, None),
        (ReceivedStatus.PENDING, None),
        (ReceivedStatus.REFUSED, "quota"),
        (ReceivedStatus.FAILED, "TimeoutError"),
        (ReceivedStatus.DISCARDED, "not_owner_address"),
        (ReceivedStatus.DISCARDED, "auto_submitted"),
        # Named the person's address, and proved nothing.
        (ReceivedStatus.DISCARDED, "dmarc_not_pass"),
        (ReceivedStatus.DISCARDED, "several_from"),
    ]:
        await _received(async_session, test_user.id, status, reason)

    view = await read_mailbox_view(async_session, test_user.id)

    assert view.counts == LiaMailboxCounts(received=10, answered=3, set_aside=4, unproven=2)


async def test_another_account_s_emails_are_never_counted(
    async_session: AsyncSession, test_user: User
) -> None:
    await _mailbox(async_session, test_user.id)
    other = User(email="other@example.com", hashed_password="x", is_active=True)
    async_session.add(other)
    await async_session.flush()
    await _received(async_session, other.id, ReceivedStatus.ANSWERED)
    await _received(async_session, test_user.id, ReceivedStatus.DISCARDED, "unknown_block_header")

    view = await read_mailbox_view(async_session, test_user.id)

    assert view.counts == LiaMailboxCounts(received=1, answered=0, set_aside=1, unproven=1)


async def test_a_mailbox_nothing_arrived_in_counts_zero(
    async_session: AsyncSession, test_user: User
) -> None:
    await _mailbox(async_session, test_user.id, ConnectorStatus.ERROR)

    view = await read_mailbox_view(async_session, test_user.id)

    # In error it is still a mailbox the person sees: its counts stay shown.
    assert view.state == "error"
    assert view.counts == LiaMailboxCounts(received=0, answered=0, set_aside=0, unproven=0)


async def test_no_mailbox_has_no_counts(async_session: AsyncSession, test_user: User) -> None:
    assert (await read_mailbox_view(async_session, test_user.id)).counts is None
