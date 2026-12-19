"""The revision that adds Audio Direct keys, on PostgreSQL.

What must hold: after it, an Audio Direct key is stored with no level; its downgrade removes the
Audio Direct keys and their secrets (the former code cannot read a key without a level), keeps
the API keys, and restores the former checks; the upgrade brings the new ones back.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from src.core.security.bearer_tokens import hash_token
from src.domains.external_access.models import ExternalAccessGrant, ExternalAccessToken
from src.domains.external_access.vocabulary import CredentialKind, TokenKind
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[4]
    / "alembic"
    / "versions"
    / "2026_12_16_0230-df366dd4c359_external_access_audio_direct_keys.py"
)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("external_access_audio_direct_keys", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


async def _migrate(session: AsyncSession, step: Callable[[], None]) -> None:
    """Run one direction of the revision on the test's own connection."""

    def _run(sync_session: Session) -> None:
        context = MigrationContext.configure(sync_session.connection())
        with Operations.context(context):
            step()

    await session.run_sync(_run)


async def _key(session: AsyncSession, owner: User, kind: CredentialKind) -> ExternalAccessGrant:
    grant = ExternalAccessGrant(
        id=uuid4(),
        user_id=owner.id,
        kind=kind.value,
        label_encrypted="ciphertext",
        access_level="standard" if kind is CredentialKind.PERSONAL_KEY else None,
        concise_answers=False,
    )
    session.add(grant)
    await session.flush()
    session.add(
        ExternalAccessToken(
            id=uuid4(),
            user_id=owner.id,
            grant_id=grant.id,
            kind=TokenKind.PERSONAL.value,
            token_hash=hash_token(uuid4().hex),
            token_prefix="lak_test",
        )
    )
    await session.flush()
    return grant


async def _count(session: AsyncSession, model: type[ExternalAccessToken]) -> int:
    return int(await session.scalar(select(func.count()).select_from(model)) or 0)


async def _accepts(session: AsyncSession, statement: str, **values: object) -> bool:
    savepoint = await session.begin_nested()
    try:
        await session.execute(text(statement), values)
    except IntegrityError:
        await savepoint.rollback()
        return False
    await savepoint.rollback()
    return True


_INSERT = (
    "INSERT INTO external_access_grants (id, created_at, updated_at, user_id, kind, "
    "label_encrypted, access_level, concise_answers) VALUES (:id, now(), now(), :user_id, "
    ":kind, 'x', :level, false)"
)


@pytest.mark.asyncio
async def test_the_downgrade_removes_audio_keys_keeps_api_keys_and_the_upgrade_returns(
    async_session: AsyncSession, test_user: User
) -> None:
    session = async_session
    api = await _key(session, test_user, CredentialKind.PERSONAL_KEY)
    await _key(session, test_user, CredentialKind.AUDIO_DIRECT_KEY)
    tokens_before = await _count(session, ExternalAccessToken)

    await _migrate(session, MIGRATION.downgrade)

    grants = (await session.execute(text("SELECT id, kind FROM external_access_grants"))).all()
    assert [(row[0], row[1]) for row in grants] == [(api.id, "personal_key")]
    assert await _count(session, ExternalAccessToken) == tokens_before - 1
    # The former checks: a level is required again, and only the API kind exists.
    assert not await _accepts(
        session, _INSERT, id=uuid4(), user_id=test_user.id, kind="personal_key", level=None
    )
    assert not await _accepts(
        session, _INSERT, id=uuid4(), user_id=test_user.id, kind="audio_direct_key", level=None
    )

    await _migrate(session, MIGRATION.upgrade)

    assert await _accepts(
        session, _INSERT, id=uuid4(), user_id=test_user.id, kind="audio_direct_key", level=None
    )
    assert not await _accepts(
        session, _INSERT, id=uuid4(), user_id=test_user.id, kind="audio_direct_key", level="read"
    )
