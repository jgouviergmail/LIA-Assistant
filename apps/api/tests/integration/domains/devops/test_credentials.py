"""What the Claude CLI authenticates with, against REAL PostgreSQL (ADR-408).

The administrator's credential lives in one encrypted row and overrides the
environment's; what the administration screen is told about it is a state —
whether one is set, of which kind, from where, and whether the host's kit can
carry it — never the value.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.security.utils import decrypt_data
from src.domains.devops.credentials import (
    CliCredential,
    CredentialState,
    clear_credential,
    credential_state,
    read_credential,
    store_credential,
)
from src.domains.devops.models import CREDENTIAL_ROW_ID, DevOpsCredential
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration

_FROM_ENV = "sk-ant-oat01-" + "E" * 40
_FROM_ADMIN = "sk-ant-oat01-" + "A" * 40
_API_KEY = "sk-ant-api03-" + "K" * 40


@pytest.fixture(autouse=True)
def _no_environment_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "claude_code_oauth_token", None)


async def _administrator(db: AsyncSession) -> UUID:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    return user.id


async def _rows(db: AsyncSession) -> list[DevOpsCredential]:
    db.expire_all()
    return list((await db.scalars(select(DevOpsCredential))).all())


class TestReadingTheCredential:
    async def test_with_nothing_set_there_is_none(self, async_session: AsyncSession) -> None:
        assert await read_credential(async_session) is None

    async def test_the_environments_token_is_the_fallback(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "claude_code_oauth_token", SecretStr(f"  {_FROM_ENV}\n"))

        credential = await read_credential(async_session)

        assert credential == CliCredential("oauth_token", _FROM_ENV, "environment")

    async def test_an_empty_environment_token_is_no_credential(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "claude_code_oauth_token", SecretStr("   "))

        assert await read_credential(async_session) is None

    async def test_the_administrators_credential_overrides_the_environments(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "claude_code_oauth_token", SecretStr(_FROM_ENV))
        admin = await _administrator(async_session)

        await store_credential(async_session, kind="api_key", value=_API_KEY, updated_by=admin)

        credential = await read_credential(async_session)
        assert credential == CliCredential("api_key", _API_KEY, "database")

    async def test_its_value_never_shows_in_a_representation(self) -> None:
        credential = CliCredential("oauth_token", _FROM_ADMIN, "database")

        assert _FROM_ADMIN not in repr(credential) and _FROM_ADMIN not in str(credential)
        assert credential.for_gate() == {"kind": "oauth_token", "value": _FROM_ADMIN}


class TestSettingTheCredential:
    async def test_it_is_stored_encrypted_in_one_row(self, async_session: AsyncSession) -> None:
        admin = await _administrator(async_session)

        await store_credential(
            async_session, kind="oauth_token", value=_FROM_ADMIN, updated_by=admin
        )

        (row,) = await _rows(async_session)
        assert (row.id, row.kind, row.updated_by) == (CREDENTIAL_ROW_ID, "oauth_token", admin)
        assert _FROM_ADMIN not in row.value_encrypted
        assert decrypt_data(row.value_encrypted) == _FROM_ADMIN

    async def test_a_new_one_replaces_the_one_before(self, async_session: AsyncSession) -> None:
        first, second = await _administrator(async_session), await _administrator(async_session)
        await store_credential(
            async_session, kind="oauth_token", value=_FROM_ADMIN, updated_by=first
        )

        await store_credential(async_session, kind="api_key", value=_API_KEY, updated_by=second)

        (row,) = await _rows(async_session)
        assert (row.kind, row.updated_by) == ("api_key", second)
        assert decrypt_data(row.value_encrypted) == _API_KEY

    async def test_the_table_holds_one_row_whatever_is_inserted(
        self, async_session: AsyncSession
    ) -> None:
        admin = await _administrator(async_session)
        await store_credential(
            async_session, kind="oauth_token", value=_FROM_ADMIN, updated_by=admin
        )
        async_session.add(DevOpsCredential(kind="api_key", value_encrypted="x"))

        with pytest.raises(IntegrityError):
            await async_session.flush()

    async def test_removing_it_gives_the_environments_back(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "claude_code_oauth_token", SecretStr(_FROM_ENV))
        admin = await _administrator(async_session)
        await store_credential(
            async_session, kind="oauth_token", value=_FROM_ADMIN, updated_by=admin
        )

        await clear_credential(async_session)

        assert await _rows(async_session) == []
        credential = await read_credential(async_session)
        assert credential is not None and credential.source == "environment"

    async def test_removing_what_was_never_set_changes_nothing(
        self, async_session: AsyncSession
    ) -> None:
        await clear_credential(async_session)

        assert await _rows(async_session) == []


class TestWhatTheScreenIsTold:
    async def test_with_nothing_set_it_says_so(self, async_session: AsyncSession) -> None:
        state = await credential_state(async_session)

        assert state == CredentialState(
            configured=False, kind=None, source=None, usable=False, updated_at=None
        )

    async def test_the_administrators_credential_is_a_kind_a_source_and_an_instant(
        self, async_session: AsyncSession
    ) -> None:
        admin = await _administrator(async_session)
        await store_credential(async_session, kind="api_key", value=_API_KEY, updated_by=admin)

        state = await credential_state(async_session)

        assert (state.configured, state.kind, state.source) == (True, "api_key", "database")
        assert state.usable and state.updated_at is not None
        assert _API_KEY not in repr(state)

    async def test_the_environments_token_has_no_instant(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "claude_code_oauth_token", SecretStr(_FROM_ENV))

        state = await credential_state(async_session)

        assert state == CredentialState(
            configured=True, kind="oauth_token", source="environment", usable=True, updated_at=None
        )

    async def test_a_token_the_kit_cannot_carry_is_said_unusable(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A deployment's token with a quote in it would be refused at the first run:
        the screen says it before anything is asked of a host."""
        monkeypatch.setattr(settings, "claude_code_oauth_token", SecretStr('sk-"quoted"-token-x'))

        state = await credential_state(async_session)

        assert state.configured and not state.usable
