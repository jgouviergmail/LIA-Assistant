"""Whether an account is lived in, read on a real server (spec 2026-12-22).

``lived_in`` is one SQL statement: only a server proves what it reads. An account is lived
in when its row says so AND the account is active, not deleted and not an administrator —
each condition is proven alone, on an account that satisfies every other one.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.resident.authority import lived_in, lived_in_among
from src.domains.resident.models import Resident
from src.domains.users.models import User

pytestmark = pytest.mark.integration


async def _account(session: AsyncSession, *, enabled: bool | None = True, **flags: object) -> User:
    """An ordinary active account, declared lived in unless ``enabled`` is None."""
    values: dict[str, object] = {
        "email": f"lived_in_{uuid.uuid4().hex[:8]}@test.local",
        "hashed_password": "x",
        "is_active": True,
        "is_verified": True,
        "is_superuser": False,
        "full_name": "An account",
    }
    user = User(**{**values, **flags})
    session.add(user)
    await session.flush()
    if enabled is not None:
        session.add(Resident(user_id=user.id, enabled=enabled, last_read_at=datetime.now(UTC)))
        await session.flush()
    return user


async def test_an_ordinary_active_account_declared_lived_in_is(
    async_session: AsyncSession,
) -> None:
    user = await _account(async_session)
    assert await lived_in(async_session, user.id) is True


@pytest.mark.parametrize(
    ("enabled", "flags"),
    [
        (False, {}),
        (None, {}),
        (True, {"is_superuser": True}),
        (True, {"is_active": False}),
        (True, {"is_active": False, "deleted_at": datetime(2026, 12, 1, tzinfo=UTC)}),
    ],
    ids=[
        "switched off",
        "never declared",
        "an administrator",
        "a deactivated account",
        "a deleted account",
    ],
)
async def test_one_condition_missing_and_it_is_not(
    async_session: AsyncSession, enabled: bool | None, flags: dict[str, object]
) -> None:
    user = await _account(async_session, enabled=enabled, **flags)
    assert await lived_in(async_session, user.id) is False


async def test_a_deleted_account_is_not_lived_in_whatever_its_other_flags(
    async_session: AsyncSession,
) -> None:
    # The deletion's own condition, alone: nothing else of this account says « no ».
    user = await _account(async_session, deleted_at=datetime(2026, 12, 1, tzinfo=UTC))
    assert await lived_in(async_session, user.id) is False


async def test_an_account_nobody_knows_is_not_lived_in(async_session: AsyncSession) -> None:
    assert await lived_in(async_session, uuid.uuid4()) is False


async def test_a_promotion_is_read_at_once(async_session: AsyncSession) -> None:
    user = await _account(async_session)
    assert await lived_in(async_session, user.id) is True

    user.is_superuser = True
    await async_session.flush()

    assert await lived_in(async_session, user.id) is False


async def test_several_accounts_are_read_by_one_statement(async_session: AsyncSession) -> None:
    here, promoted, left, person = [
        await _account(async_session),
        await _account(async_session, is_superuser=True),
        await _account(async_session, enabled=False),
        await _account(async_session, enabled=None),
    ]
    elsewhere = await _account(async_session)
    asked: list[str] = []
    async with _statements(async_session, asked):
        found = await lived_in_among(async_session, {here.id, promoted.id, left.id, person.id})

    assert found == {here.id}, "nobody the caller did not name"
    assert elsewhere.id not in found
    assert len(asked) == 1


async def test_nobody_named_asks_nothing(async_session: AsyncSession) -> None:
    asked: list[str] = []
    async with _statements(async_session, asked):
        assert await lived_in_among(async_session, set()) == set()
    assert asked == []


@asynccontextmanager
async def _statements(session: AsyncSession, asked: list[str]) -> AsyncIterator[None]:
    """Record every statement the session's own connection sends."""
    connection = (await session.connection()).sync_connection

    def sent(_: object, __: object, statement: str, *___: object) -> None:
        asked.append(statement)

    event.listen(connection, "before_cursor_execute", sent)
    try:
        yield
    finally:
        event.remove(connection, "before_cursor_execute", sent)
