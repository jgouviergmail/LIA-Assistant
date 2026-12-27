"""Where the sweep of LIA's mailbox reads from, on real PostgreSQL.

The position is two keys of the connector's metadata. Only the database can prove that it
moves as ONE atomic merge — the other keys of the metadata untouched, whatever wrote them
meanwhile — and only from the position the reader started from.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Select, delete, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.field_names import (
    FIELD_LIA_MAILBOX_HISTORY_AT,
    FIELD_LIA_MAILBOX_HISTORY_ID,
    FIELD_OAUTH_ACCOUNT_EMAIL,
)
from src.core.security import encrypt_data
from src.domains.connectors.lia_mailbox_anchor import (
    MailboxAnchor,
    advance_anchor,
    anchor_of,
    hold_connection,
)
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.connectors.removal_commands import locked_connector_for_removal
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.lia_mailbox.models import ReceivedStatus
from src.domains.lia_mailbox.repository import LiaMailboxMessageRepository
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

CONNECTED_AT = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)
READ_AT = datetime(2026, 12, 23, 9, 30, tzinfo=UTC)


async def _mailbox(db: AsyncSession, user: User, metadata: dict[str, object] | None) -> Connector:
    connector = Connector(
        user_id=user.id,
        connector_type=ConnectorType.GOOGLE_LIA_MAILBOX,
        status=ConnectorStatus.ACTIVE,
        scopes=[],
        credentials_encrypted=encrypt_data(
            ConnectorCredentials(access_token="a", refresh_token="r").model_dump_json()
        ),
        connector_metadata=metadata,
    )
    db.add(connector)
    await db.flush()
    return connector


def _position(history_id: str, at: datetime) -> dict[str, object]:
    return {FIELD_LIA_MAILBOX_HISTORY_ID: history_id, FIELD_LIA_MAILBOX_HISTORY_AT: at.isoformat()}


async def test_the_position_moves_from_the_one_the_reader_started_from(
    async_session: AsyncSession, test_user: User
) -> None:
    connector = await _mailbox(
        async_session,
        test_user,
        {**_position("100", CONNECTED_AT), FIELD_OAUTH_ACCOUNT_EMAIL: "lia@example.com"},
    )

    moved = await advance_anchor(
        async_session, connector.id, expected="100", to=MailboxAnchor("140", READ_AT)
    )

    assert moved is True
    await async_session.refresh(connector)
    assert anchor_of(connector.connector_metadata) == MailboxAnchor("140", READ_AT)
    # One merge: what else the metadata holds is untouched.
    assert connector.connector_metadata is not None
    assert connector.connector_metadata[FIELD_OAUTH_ACCOUNT_EMAIL] == "lia@example.com"


async def test_moving_the_position_is_no_change_of_the_connection(
    async_session: AsyncSession, test_user: User
) -> None:
    connector = await _mailbox(async_session, test_user, _position("100", CONNECTED_AT))
    await async_session.commit()
    await async_session.refresh(connector)
    changed_at = connector.updated_at

    assert await advance_anchor(
        async_session, connector.id, expected="100", to=MailboxAnchor("140", READ_AT)
    )
    await async_session.commit()

    # A removal the person confirms compares this instant: a sweep must not make it stale.
    await async_session.refresh(connector)
    assert connector.updated_at == changed_at


async def test_a_reader_that_started_elsewhere_moves_nothing(
    async_session: AsyncSession, test_user: User
) -> None:
    connector = await _mailbox(async_session, test_user, _position("140", READ_AT))

    # Another sweep already moved it, or a reconnection reset it: this one read from 100.
    moved = await advance_anchor(
        async_session, connector.id, expected="100", to=MailboxAnchor("120", CONNECTED_AT)
    )

    assert moved is False
    await async_session.refresh(connector)
    assert anchor_of(connector.connector_metadata) == MailboxAnchor("140", READ_AT)


async def test_a_key_written_meanwhile_survives_the_move(
    async_session: AsyncSession, test_user: User
) -> None:
    connector = await _mailbox(async_session, test_user, _position("100", CONNECTED_AT))
    # The reader loaded the row; then another writer added a key of its own.
    loaded = dict(connector.connector_metadata or {})
    connector.connector_metadata = {**loaded, "written_meanwhile": True}
    await async_session.flush()

    assert await advance_anchor(
        async_session, connector.id, expected="100", to=MailboxAnchor("101", READ_AT)
    )

    await async_session.refresh(connector)
    assert connector.connector_metadata is not None
    assert connector.connector_metadata["written_meanwhile"] is True
    assert anchor_of(connector.connector_metadata) == MailboxAnchor("101", READ_AT)


async def test_a_mailbox_with_no_position_is_never_given_one_by_a_move(
    async_session: AsyncSession, test_user: User
) -> None:
    bare = await _mailbox(async_session, test_user, {FIELD_OAUTH_ACCOUNT_EMAIL: "lia@example.com"})

    assert (
        await advance_anchor(
            async_session, bare.id, expected="100", to=MailboxAnchor("101", READ_AT)
        )
        is False
    )
    assert (
        await advance_anchor(
            async_session, uuid4(), expected="100", to=MailboxAnchor("101", READ_AT)
        )
        is False
    )
    await async_session.refresh(bare)
    assert anchor_of(bare.connector_metadata) is None


# --- a sweep that records, an unlink that removes: two actors ------------------------------------


async def _committed_mailbox(engine: AsyncEngine, owner: UUID) -> UUID:
    """A mailbox's connector another connection can see."""
    async with AsyncSession(engine) as db:
        connector = Connector(
            user_id=owner,
            connector_type=ConnectorType.GOOGLE_LIA_MAILBOX,
            status=ConnectorStatus.ACTIVE,
            scopes=[],
            credentials_encrypted=encrypt_data(
                ConnectorCredentials(access_token="a", refresh_token="r").model_dump_json()
            ),
            connector_metadata=_position("100", CONNECTED_AT),
        )
        db.add(connector)
        await db.flush()
        connector_id = connector.id
        await db.commit()
        return connector_id


def _for_itself(connector_id: UUID) -> Select[tuple[UUID]]:
    """The row taken as an unlink takes it, refused at once when somebody holds it."""
    return select(Connector.id).where(Connector.id == connector_id).with_for_update(nowait=True)


async def _arrival(db: AsyncSession, owner: UUID, message_id: str) -> bool:
    """One e-mail recorded as the sweep records it: a row of the account's."""
    return await LiaMailboxMessageRepository(db).record_received(
        owner,
        gmail_message_id=message_id,
        gmail_thread_id="t1",
        received_at=READ_AT,
        status=ReceivedStatus.PENDING,
        now=READ_AT,
    )


async def test_a_mailbox_that_is_there_is_held(
    async_session: AsyncSession, test_user: User
) -> None:
    connector = await _mailbox(async_session, test_user, _position("100", CONNECTED_AT))

    assert await hold_connection(async_session, test_user.id, connector.id) is True
    assert await hold_connection(async_session, test_user.id, uuid4()) is False


async def test_a_connection_is_held_for_its_own_account_only(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """The rows written are the account's: another account's row would order nothing."""
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    connector_id = await _committed_mailbox(async_engine, owner)

    async with AsyncSession(async_engine) as sweeping:
        assert await hold_connection(sweeping, stranger, connector_id) is False
        await sweeping.rollback()


async def test_an_unlink_waits_for_a_sweep_that_is_recording(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """The rows a sweep is writing are removed with the connection, never left behind it."""
    owner = await commit_owner(async_engine, committed_user_ids)
    connector_id = await _committed_mailbox(async_engine, owner)

    async with AsyncSession(async_engine) as sweeping, AsyncSession(async_engine) as unlinking:
        assert await hold_connection(sweeping, owner, connector_id) is True
        with pytest.raises(DBAPIError):
            await unlinking.execute(_for_itself(connector_id))
        await unlinking.rollback()

        # The position's own move, in the transaction that holds: nothing waits on itself.
        assert await advance_anchor(
            sweeping, connector_id, expected="100", to=MailboxAnchor("140", READ_AT)
        )
        await sweeping.commit()

        assert await unlinking.scalar(_for_itself(connector_id)) == connector_id
        await unlinking.rollback()


async def test_what_is_written_beside_a_sweep_that_records_waits_for_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """The hold forbids removing. It holds back neither a token's renewal nor a turn of the
    person's, which writes rows of the same account."""
    owner = await commit_owner(async_engine, committed_user_ids)
    connector_id = await _committed_mailbox(async_engine, owner)
    renewed = encrypt_data(
        ConnectorCredentials(access_token="b", refresh_token="r").model_dump_json()
    )

    async with AsyncSession(async_engine) as sweeping, AsyncSession(async_engine) as beside:
        assert await hold_connection(sweeping, owner, connector_id) is True
        # Anything that had to wait for the hold is refused here instead of waiting.
        await beside.execute(text("SET LOCAL lock_timeout = '500ms'"))

        await beside.execute(
            update(Connector)
            .where(Connector.id == connector_id)
            .values(credentials_encrypted=renewed)
        )
        assert await _arrival(beside, owner, "m-beside") is True
        await beside.commit()
        await sweeping.rollback()


async def test_a_sweep_that_records_and_an_unlink_never_wait_on_each_other(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """The unlink takes the account's row, then the connection's. A sweep that held the
    connection and reached the account only through the foreign key of the rows it writes
    would wait for the unlink that waits for it."""
    owner = await commit_owner(async_engine, committed_user_ids)
    connector_id = await _committed_mailbox(async_engine, owner)

    async with AsyncSession(async_engine) as sweeping, AsyncSession(async_engine) as unlinking:
        assert await hold_connection(sweeping, owner, connector_id) is True
        taking = asyncio.create_task(locked_connector_for_removal(unlinking, owner, connector_id))
        await asyncio.sleep(0.3)
        assert not taking.done()

        written = await asyncio.wait_for(_arrival(sweeping, owner, "m1"), timeout=10)
        moved = await asyncio.wait_for(
            advance_anchor(
                sweeping, connector_id, expected="100", to=MailboxAnchor("140", READ_AT)
            ),
            timeout=10,
        )
        await sweeping.commit()

        assert (written, moved) == (True, True)
        assert (await asyncio.wait_for(taking, timeout=10)).id == connector_id
        await unlinking.rollback()


async def test_a_sweep_that_waited_for_whoever_removes_the_connection_finds_it_gone(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """Whatever removes the connector, even with no hold on the account: the row is waited
    for, never read as it stood before."""
    owner = await commit_owner(async_engine, committed_user_ids)
    connector_id = await _committed_mailbox(async_engine, owner)

    async with AsyncSession(async_engine) as unlinking, AsyncSession(async_engine) as sweeping:
        await unlinking.execute(delete(Connector).where(Connector.id == connector_id))
        holding = asyncio.create_task(hold_connection(sweeping, owner, connector_id))
        await asyncio.sleep(0.3)
        # It waits for the unlink's answer: a plain read would have seen the row still there.
        assert not holding.done()

        await unlinking.commit()

        assert await asyncio.wait_for(holding, timeout=10) is False
        await sweeping.rollback()
