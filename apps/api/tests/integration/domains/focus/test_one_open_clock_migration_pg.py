"""The revision that lets a paused Focus session wait beside a new one, on PostgreSQL.

What must hold: after it, an account may hold several paused sessions beside ONE
prepared or running session; its downgrade refuses to run while an account holds
more than one unfinished session (the previous code cannot read them), and
otherwise restores the former index.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.focus.models import FocusInterval
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[4]
    / "alembic"
    / "versions"
    / "2026_11_19_0400-c5a8e2f71d34_focus_one_open_clock.py"
)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("focus_one_open_clock", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


async def _migrate(session: AsyncSession, step: Callable[[], None]) -> None:
    """Run one direction of the revision on the test's own connection."""

    def _run(sync_session: Any) -> None:
        context = MigrationContext.configure(sync_session.connection())
        with Operations.context(context):
            step()

    await session.run_sync(_run)


async def _indexes(session: AsyncSession) -> set[str]:
    rows = await session.execute(
        text("SELECT indexname FROM pg_indexes WHERE tablename = 'focus_intervals'")
    )
    return {row[0] for row in rows}


def _interval(owner: UUID, now: datetime, phase: str) -> FocusInterval:
    """A session in the given unfinished phase, consistent with the table's checks."""
    started = None if phase == "prepared" else now - timedelta(minutes=10)
    return FocusInterval(
        id=uuid4(),
        user_id=owner,
        revision=3,
        generation=3,
        phase=phase,
        duration_seconds=1500,
        resume_seconds=0,
        started_at=started,
        deadline_at=None if phase == "prepared" else now + timedelta(minutes=15),
        paused_at=now - timedelta(minutes=5) if phase == "paused" else None,
        expires_at=now + timedelta(days=3650),
        content_encrypted="ciphertext",
        edits=0,
        created_at=now - timedelta(minutes=20),
        updated_at=now,
    )


@pytest.mark.asyncio
async def test_paused_sessions_wait_beside_one_open_clock_and_the_downgrade_refuses_them(
    async_session: AsyncSession, test_user: User
) -> None:
    session, owner, now = async_session, test_user.id, datetime.now(UTC)
    assert "uq_focus_open_clock_owner" in await _indexes(session)
    session.add_all(
        [
            _interval(owner, now, "paused"),
            _interval(owner, now, "paused"),
            _interval(owner, now, "active"),
        ]
    )
    await session.flush()
    with pytest.raises(RuntimeError, match="require_settlement"):
        await _migrate(session, MIGRATION.downgrade)
    # Nothing was dropped: the refusal comes before any change.
    assert "uq_focus_open_clock_owner" in await _indexes(session)


@pytest.mark.asyncio
async def test_one_unfinished_session_per_account_downgrades_and_upgrades_back(
    async_session: AsyncSession, test_user: User
) -> None:
    session, owner, now = async_session, test_user.id, datetime.now(UTC)
    session.add(_interval(owner, now, "paused"))
    await session.flush()
    await _migrate(session, MIGRATION.downgrade)
    indexes = await _indexes(session)
    assert "uq_focus_unfinished_owner" in indexes and "uq_focus_open_clock_owner" not in indexes
    await _migrate(session, MIGRATION.upgrade)
    indexes = await _indexes(session)
    assert "uq_focus_open_clock_owner" in indexes and "uq_focus_unfinished_owner" not in indexes
