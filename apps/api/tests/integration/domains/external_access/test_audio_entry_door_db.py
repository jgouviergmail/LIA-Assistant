"""The Live door's key on PostgreSQL: whose an Audio Direct key is, and what it never opens."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.external_access import authentication, errors, keys
from src.domains.external_access.principal import AudioDirectPrincipal
from src.domains.external_access.vocabulary import AccessLevel
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _one_session(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """The door's own sessions are the test's, inside its rollback; the deployment allows its
    two capabilities, external access and Live."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(authentication, "get_db_context", session)
    monkeypatch.setattr(settings, "external_access_enabled", True)
    monkeypatch.setattr(settings, "live_enabled", True)


async def _owner(db: AsyncSession, *, api_switch: bool = True, language: str = "fr") -> User:
    user = User(
        email=f"audio-door-{uuid4().hex[:8]}@example.test",
        hashed_password="x",
        is_active=True,
        language=language,
        timezone="Pacific/Auckland",
    )
    user.external_access_preferences = {"enabled": api_switch}
    db.add(user)
    await db.flush()
    return user


def _refusal(raised: pytest.ExceptionInfo[BaseAPIException]) -> tuple[int, str]:
    detail = raised.value.detail
    assert isinstance(detail, dict)
    return raised.value.status_code, str(detail["code"])


async def test_an_audio_key_says_whose_it_is_and_in_which_language(
    async_session: AsyncSession,
) -> None:
    owner = await _owner(async_session, language="zh")
    issued = await keys.issue_audio_key(async_session, owner.id, label="Companion")

    principal = await authentication.authenticate_audio_key(f"Bearer {issued.secret}")

    assert principal == AudioDirectPrincipal(
        user_id=owner.id, grant_id=issued.key.id, language="zh-CN", timezone="Pacific/Auckland"
    )
    assert (await authentication.authenticate_audio_key(issued.secret)).grant_id == issued.key.id


async def test_each_door_reads_the_other_kind_as_an_unknown_key(
    async_session: AsyncSession,
) -> None:
    owner = await _owner(async_session)
    api = await keys.issue_key(
        async_session, owner.id, label="Phone", level=AccessLevel.FULL, concise_answers=False
    )
    audio = await keys.issue_audio_key(async_session, owner.id, label="Companion")

    with pytest.raises(BaseAPIException) as at_live_door:
        await authentication.authenticate_audio_key(f"Bearer {api.secret}")
    with pytest.raises(BaseAPIException) as at_text_door:
        await authentication.authenticate_key(f"Bearer {audio.secret}")

    for refused in (at_live_door, at_text_door):
        assert _refusal(refused) == (status.HTTP_401_UNAUTHORIZED, errors.KEY_REFUSED)
        assert refused.value.headers == {"WWW-Authenticate": "Bearer"}


async def test_every_bad_key_answers_the_same_401(async_session: AsyncSession) -> None:
    owner = await _owner(async_session)
    revoked = await keys.issue_audio_key(async_session, owner.id, label="Gone")
    await keys.revoke_audio_key(async_session, owner.id, revoked.key.id)

    for header in (
        None,
        "",
        "Bearer",
        "Basic dXNlcjpwYXNz",
        "Bearer lak_never-issued",
        f"Bearer {revoked.secret}",
    ):
        with pytest.raises(BaseAPIException) as refused:
            await authentication.authenticate_audio_key(header)
        assert _refusal(refused) == (status.HTTP_401_UNAUTHORIZED, errors.KEY_REFUSED), header


async def test_the_persons_api_switch_is_not_this_doors(async_session: AsyncSession) -> None:
    owner = await _owner(async_session, api_switch=False)
    issued = await keys.issue_audio_key(async_session, owner.id, label="Companion")

    principal = await authentication.authenticate_audio_key(f"Bearer {issued.secret}")

    assert principal.user_id == owner.id


@pytest.mark.parametrize("shut", [PlatformCapability.EXTERNAL_ACCESS, PlatformCapability.LIVE])
async def test_the_operators_switch_closed_reads_nothing(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, shut: PlatformCapability
) -> None:
    owner = await _owner(async_session)
    issued = await keys.issue_audio_key(async_session, owner.id, label="Companion")

    async def closed(capability: PlatformCapability) -> bool:
        return capability is not shut

    @asynccontextmanager
    async def no_read() -> AsyncIterator[AsyncSession]:
        raise AssertionError("a closed door must read no key")
        yield async_session  # pragma: no cover

    monkeypatch.setattr(authentication, "is_capability_enabled", closed)
    monkeypatch.setattr(authentication, "get_db_context", no_read)
    with pytest.raises(BaseAPIException) as refused:
        await authentication.authenticate_audio_key(f"Bearer {issued.secret}")

    assert _refusal(refused) == (status.HTTP_403_FORBIDDEN, errors.CAPABILITY_CLOSED)
