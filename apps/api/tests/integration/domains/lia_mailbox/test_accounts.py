"""Whose mailbox for LIA is swept — on real PostgreSQL.

A mailbox is swept while its connector is active, each account being read its own, with
the position its sweep stands at and the account's verified address (the one door,
``users.verified_address``): an account that has none is answered by nobody.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import FIELD_LIA_MAILBOX_HISTORY_AT, FIELD_LIA_MAILBOX_HISTORY_ID
from src.core.security import encrypt_data
from src.domains.connectors.lia_mailbox_anchor import MailboxAnchor
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.lia_mailbox.accounts import (
    NotSwept,
    SweptMailbox,
    mailbox_of,
    swept_accounts,
)
from src.domains.users.models import User

pytestmark = pytest.mark.integration

CONNECTED_AT = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)
POSITION = {
    FIELD_LIA_MAILBOX_HISTORY_ID: "100",
    FIELD_LIA_MAILBOX_HISTORY_AT: CONNECTED_AT.isoformat(),
}


async def _account(db: AsyncSession, **fields: object) -> User:
    values: dict[str, object] = {
        "email": f"owner-{uuid4()}@example.com",
        "hashed_password": "x",
        "is_active": True,
        "is_verified": True,
        **fields,
    }
    user = User(**values)
    db.add(user)
    await db.flush()
    return user


async def _connector(
    db: AsyncSession,
    user_id: UUID,
    *,
    kind: ConnectorType = ConnectorType.GOOGLE_LIA_MAILBOX,
    status: ConnectorStatus = ConnectorStatus.ACTIVE,
    metadata: dict[str, object] | None = None,
) -> Connector:
    connector = Connector(
        user_id=user_id,
        connector_type=kind,
        status=status,
        scopes=[],
        credentials_encrypted=encrypt_data(
            ConnectorCredentials(access_token="a", refresh_token="r").model_dump_json()
        ),
        connector_metadata=POSITION if metadata is None else metadata,
    )
    db.add(connector)
    await db.flush()
    return connector


# --- one mailbox ---------------------------------------------------------------------


async def test_a_connected_mailbox_is_read_with_its_position_and_its_owners_address(
    async_session: AsyncSession,
) -> None:
    user = await _account(async_session)
    connector = await _connector(async_session, user.id)

    assert await mailbox_of(async_session, user.id) == SweptMailbox(
        user_id=user.id,
        connector_id=connector.id,
        anchor=MailboxAnchor("100", CONNECTED_AT),
        owner_address=user.email,
    )


@pytest.mark.parametrize(
    "status", [ConnectorStatus.ERROR, ConnectorStatus.REVOKED, ConnectorStatus.INACTIVE]
)
async def test_a_mailbox_that_is_not_active_is_not_swept(
    async_session: AsyncSession, status: ConnectorStatus
) -> None:
    user = await _account(async_session)
    await _connector(async_session, user.id, status=status)

    assert await mailbox_of(async_session, user.id) is NotSwept.NO_MAILBOX


async def test_the_persons_own_gmail_is_not_lias_mailbox(async_session: AsyncSession) -> None:
    user = await _account(async_session)
    await _connector(async_session, user.id, kind=ConnectorType.GOOGLE_GMAIL)

    assert await mailbox_of(async_session, user.id) is NotSwept.NO_MAILBOX
    assert await mailbox_of(async_session, uuid4()) is NotSwept.NO_MAILBOX


async def test_each_account_is_read_its_own_mailbox(async_session: AsyncSession) -> None:
    first, second, without = [await _account(async_session) for _ in range(3)]
    theirs = await _connector(async_session, first.id)
    other = await _connector(async_session, second.id)

    found_first = await mailbox_of(async_session, first.id)
    found_second = await mailbox_of(async_session, second.id)

    assert isinstance(found_first, SweptMailbox) and found_first.connector_id == theirs.id
    assert isinstance(found_second, SweptMailbox) and found_second.connector_id == other.id
    # Somebody else's mailbox is nobody's own.
    assert await mailbox_of(async_session, without.id) is NotSwept.NO_MAILBOX


async def test_a_mailbox_whose_position_cannot_be_read_says_so(
    async_session: AsyncSession,
) -> None:
    user = await _account(async_session)
    await _connector(async_session, user.id, metadata={FIELD_LIA_MAILBOX_HISTORY_ID: "100"})

    # Half a position is none: a sweep with nowhere to read from reads nothing.
    assert await mailbox_of(async_session, user.id) is NotSwept.NO_POSITION


async def test_a_mailbox_of_an_unverified_account_has_nobody_to_answer(
    async_session: AsyncSession,
) -> None:
    user = await _account(async_session, is_verified=False)
    await _connector(async_session, user.id)

    # Nobody to judge a sender against: reading would set the person's own mail aside.
    assert await mailbox_of(async_session, user.id) is NotSwept.UNVERIFIED


# --- every mailbox --------------------------------------------------------------------


async def test_the_accounts_swept_are_those_with_an_active_mailbox(
    async_session: AsyncSession,
) -> None:
    swept = [await _account(async_session) for _ in range(3)]
    for user in swept:
        await _connector(async_session, user.id)
    broken = await _account(async_session)
    await _connector(async_session, broken.id, status=ConnectorStatus.ERROR)
    other = await _account(async_session)
    await _connector(async_session, other.id, kind=ConnectorType.GOOGLE_GMAIL)
    await _account(async_session)

    found = await swept_accounts(async_session)

    mine = [user_id for user_id in found if user_id in {user.id for user in swept}]
    assert sorted(mine, key=str) == sorted((user.id for user in swept), key=str)
    assert broken.id not in found and other.id not in found
    # The same order at every sweep: nobody is always served last by chance.
    assert found == await swept_accounts(async_session)
    assert found == sorted(found, key=str)
