"""Real PostgreSQL proves setting revisions and the absent-key dispatch fence."""

import asyncio
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.requests import Request

from src.domains.system_settings.fence import lock_setting
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.system_settings.service import write_setting
from src.domains.users.models import AdminAuditLog
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration
_KEY = SystemSettingKey.CAPABILITY_WORLD_ENABLED


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[UUID]:
    """Own precisely this test's global key and admin; only Redis is replaced."""
    monkeypatch.setattr("src.domains.system_settings.service.invalidate_setting_cache", AsyncMock())
    identity = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        assert await db.scalar(select(SystemSetting.id).where(SystemSetting.key == _KEY)) is None
    try:
        yield identity
    finally:
        async with AsyncSession(async_engine) as db:
            await db.execute(delete(SystemSetting).where(SystemSetting.key == _KEY))
            await db.execute(delete(AdminAuditLog).where(AdminAuditLog.admin_user_id == identity))
            await db.commit()


async def _write(db: AsyncSession, owner: UUID, value: bool) -> int:
    """Drive the actual committing administrative door."""
    row = await write_setting(
        db,
        _KEY,
        value,
        action="test_setting_changed",
        admin_user_id=owner,
        request=Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)}),
        change_reason=None,
    )
    return row.revision


async def test_concurrent_first_writers_keep_one_row_and_both_transitions(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    """Absent-row INSERT races serialize instead of losing an audit or raising uniqueness."""

    async def write(value: bool) -> None:
        async with AsyncSession(async_engine) as db:
            await _write(db, owner, value)

    await asyncio.gather(write(True), write(False))
    async with AsyncSession(async_engine) as db:
        row = (await db.scalars(select(SystemSetting).where(SystemSetting.key == _KEY))).one()
        assert row.revision == 2
        assert (
            await db.scalar(
                select(func.count())
                .select_from(AdminAuditLog)
                .where(AdminAuditLog.admin_user_id == owner)
            )
            == 2
        )


@pytest.mark.parametrize("present", [False, True])
async def test_admission_fence_blocks_operator_change_until_transaction_ends(
    async_engine: AsyncEngine, owner: UUID, present: bool
) -> None:
    """Even a default with no row has a real lock, released by rollback."""
    if present:
        async with AsyncSession(async_engine) as db:
            await _write(db, owner, True)
    async with AsyncSession(async_engine) as admission:
        await lock_setting(admission, _KEY)
        async with AsyncSession(async_engine) as writer:
            await writer.execute(text("SET LOCAL lock_timeout = '100ms'"))
            with pytest.raises(DBAPIError) as failure:
                await _write(writer, owner, False)
            assert getattr(failure.value.orig, "sqlstate", None) == "55P03"
            await writer.rollback()
        await admission.rollback()
    async with AsyncSession(async_engine) as writer:
        assert await _write(writer, owner, False) == (2 if present else 1)


async def test_off_on_persists_a_new_revision_and_rollback_keeps_the_old_one(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    """A persisted on/off/on cycle is distinguishable; an aborted change is not a revision."""
    async with AsyncSession(async_engine) as db:
        assert await _write(db, owner, True) == 1
        assert await _write(db, owner, False) == 2
        assert await _write(db, owner, True) == 3
        assert await _write(db, owner, True) == 3
        await lock_setting(db, _KEY)
        row = (await db.scalars(select(SystemSetting).where(SystemSetting.key == _KEY))).one()
        row.value = "false"
        row.revision += 1
        await db.flush()
        await db.rollback()
    async with AsyncSession(async_engine) as db:
        row = (await db.scalars(select(SystemSetting).where(SystemSetting.key == _KEY))).one()
        assert (row.value, row.revision) == ("true", 3)
