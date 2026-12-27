"""The account's verified e-mail address, read through one door — on real PostgreSQL.

It is the only address LIA writes to on its own, and the only one a message is judged
against as « the person's »: an account that is unverified, switched off or deleted has
none, whatever its row still spells.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.users.models import User
from src.domains.users.verified_address import verified_address_of

pytestmark = pytest.mark.integration

THEN = datetime(2026, 12, 23, 8, 0, tzinfo=UTC)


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


async def test_a_verified_account_has_its_address(async_session: AsyncSession) -> None:
    user = await _account(async_session)

    assert await verified_address_of(async_session, user.id) == user.email


@pytest.mark.parametrize(
    "fields",
    [
        {"is_verified": False},
        {"is_active": False},
        {"is_active": False, "deletion_started_at": THEN},
        # No constraint of the table ties a deleted row to an inactive one: said apart.
        {"deleted_at": THEN},
    ],
    ids=["unverified", "switched-off", "being-deleted", "deleted"],
)
async def test_an_account_with_no_verified_address_has_none(
    async_session: AsyncSession, fields: dict[str, object]
) -> None:
    user = await _account(async_session, **fields)

    assert await verified_address_of(async_session, user.id) is None


async def test_an_unknown_account_has_no_address(async_session: AsyncSession) -> None:
    assert await verified_address_of(async_session, uuid4()) is None


async def test_each_account_has_its_own_address_and_nobody_elses(
    async_session: AsyncSession,
) -> None:
    first, second = await _account(async_session), await _account(async_session)
    unverified = await _account(async_session, is_verified=False)

    assert await verified_address_of(async_session, first.id) == first.email
    assert await verified_address_of(async_session, second.id) == second.email
    # Another account's verified address is never this one's.
    assert await verified_address_of(async_session, unverified.id) is None
    assert await verified_address_of(async_session, uuid4()) is None


async def test_the_address_is_read_at_the_act_never_kept(async_session: AsyncSession) -> None:
    user = await _account(async_session)
    assert await verified_address_of(async_session, user.id) == user.email

    user.email = f"moved-{uuid4()}@example.com"
    user.is_verified = False
    await async_session.flush()
    assert await verified_address_of(async_session, user.id) is None

    user.is_verified = True
    await async_session.flush()
    assert await verified_address_of(async_session, user.id) == user.email
