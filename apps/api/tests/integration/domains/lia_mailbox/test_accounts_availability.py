"""What an account's mailbox for LIA is to the rest of the application — real PostgreSQL.

A notification may leave by e-mail only while the capability is offered and the mailbox
is active; the address LIA writes from stays LIA's while its connector exists, whatever
its state, because the person's mailbox still holds what it sent.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.field_names import FIELD_OAUTH_ACCOUNT_EMAIL
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.lia_mailbox import capability as capability_switch
from src.domains.lia_mailbox.accounts import (
    email_channel_available,
    has_active_mailbox,
    mailbox_addresses,
    read_lia_addresses,
)
from tests.helpers.lia_mailbox_bench import Bench

pytestmark = pytest.mark.integration


@pytest.fixture
def bench(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> Bench:
    async def offered(*_: Any) -> bool:
        return True

    monkeypatch.setattr(settings, "lia_mailbox_enabled", True)
    monkeypatch.setattr(capability_switch, "is_capability_enabled", offered)
    return Bench(async_engine, committed_user_ids)


async def _set_connector(bench: Bench, owner: UUID, **values: Any) -> None:
    async with AsyncSession(bench.engine) as db:
        await db.execute(update(Connector).where(Connector.user_id == owner).values(**values))
        await db.commit()


# --- may a notification leave by e-mail ----------------------------------------------------


async def test_an_account_with_an_active_mailbox_may_be_written_to(bench: Bench) -> None:
    owner = await bench.connect()

    async with AsyncSession(bench.engine) as db:
        assert await has_active_mailbox(db, owner)
        assert await email_channel_available(db, owner)
        # Another account has none.
        assert not await has_active_mailbox(db, uuid4())


@pytest.mark.parametrize("status", [ConnectorStatus.ERROR, ConnectorStatus.REVOKED])
async def test_a_mailbox_that_is_not_active_carries_no_notification(
    bench: Bench, status: ConnectorStatus
) -> None:
    owner = await bench.connect()
    await _set_connector(bench, owner, status=status)

    async with AsyncSession(bench.engine) as db:
        assert not await has_active_mailbox(db, owner)
        assert not await email_channel_available(db, owner)


async def test_another_connector_of_the_account_is_no_mailbox_for_lia(bench: Bench) -> None:
    owner = await bench.connect()
    await _set_connector(bench, owner, connector_type=ConnectorType.GOOGLE_GMAIL)

    async with AsyncSession(bench.engine) as db:
        assert not await has_active_mailbox(db, owner)
        assert await mailbox_addresses(db, owner) == frozenset()


async def test_a_capability_that_is_off_carries_no_notification_and_reads_no_mailbox(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await bench.connect()
    monkeypatch.setattr(settings, "lia_mailbox_enabled", False)

    class _Unread:
        async def scalar(self, *_: object) -> None:
            raise AssertionError("the mailbox was read though the capability is off")

    assert not await email_channel_available(_Unread(), owner)  # type: ignore[arg-type]
    # And nobody's address is read for the mail listers either.
    assert await read_lia_addresses(owner) == frozenset()


# --- which address is LIA's ---------------------------------------------------------------


async def test_the_address_of_the_mailbox_is_lia_s_for_this_account(bench: Bench) -> None:
    owner = await bench.connect()
    address = bench.mailboxes[owner].address

    assert await read_lia_addresses(owner) == frozenset({address})
    assert await read_lia_addresses(uuid4()) == frozenset()


async def test_a_mailbox_waiting_for_its_reconnection_keeps_its_address(bench: Bench) -> None:
    owner = await bench.connect()
    await _set_connector(bench, owner, status=ConnectorStatus.ERROR)

    # What it sent is still in the person's mailbox: it is still LIA's.
    assert await read_lia_addresses(owner) == frozenset({bench.mailboxes[owner].address})


@pytest.mark.parametrize("stored", [None, 42, "", "   "])
async def test_a_connection_that_recorded_no_address_names_no_mailbox(
    bench: Bench, stored: object
) -> None:
    owner = await bench.connect()
    kept = dict((await bench.connector(owner)).connector_metadata or {})
    kept.pop(FIELD_OAUTH_ACCOUNT_EMAIL)
    if stored is not None:
        kept[FIELD_OAUTH_ACCOUNT_EMAIL] = stored
    await _set_connector(bench, owner, connector_metadata=kept)

    assert await read_lia_addresses(owner) == frozenset()
