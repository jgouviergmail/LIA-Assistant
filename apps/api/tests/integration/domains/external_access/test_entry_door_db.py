"""The entry door on PostgreSQL and the disposable Redis: who a key is, and what it may do now."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from fastapi import status
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.exceptions_domains import UsageLimitExceededError
from src.domains.external_access import admission, authentication, errors, keys
from src.domains.external_access.models import ExternalAccessGrant
from src.domains.external_access.principal import ExternalPrincipal
from src.domains.external_access.vocabulary import AccessLevel, CredentialKind
from src.domains.usage_limits.schemas import UsageLimitStatus
from src.domains.usage_limits.service import UsageLimitCheckResult, UsageLimitService
from src.domains.users.models import User
from src.infrastructure.rate_limiting.redis_limiter import RedisRateLimiter

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _one_session(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """The door's own sessions are the test's, inside its rollback; the deployment allows it."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(authentication, "get_db_context", session)
    monkeypatch.setattr(settings, "external_access_enabled", True)


async def _owner(db: AsyncSession, *, enabled: bool = True, language: str = "fr") -> User:
    user = User(
        email=f"door-{uuid4().hex[:8]}@example.test",
        hashed_password="x",
        is_active=True,
        language=language,
        timezone="Pacific/Auckland",
    )
    user.external_access_preferences = {"enabled": enabled}
    db.add(user)
    await db.flush()
    return user


async def _key(db: AsyncSession, owner: User, **overrides: object) -> keys.IssuedKey:
    arguments: dict[str, object] = {
        "label": "ESP32",
        "level": AccessLevel.READ,
        "concise_answers": True,
    }
    arguments.update(overrides)
    return await keys.issue_key(db, owner.id, **arguments)  # type: ignore[arg-type]


def _refusal(raised: pytest.ExceptionInfo[BaseAPIException]) -> tuple[int, str]:
    detail = raised.value.detail
    assert isinstance(detail, dict)
    return raised.value.status_code, str(detail["code"])


async def test_a_key_says_whose_it_is_at_which_level_and_in_which_language(
    async_session: AsyncSession,
) -> None:
    owner = await _owner(async_session, language="zh")
    issued = await _key(async_session, owner)

    principal = await authentication.authenticate_key(f"Bearer {issued.secret}")

    assert principal == ExternalPrincipal(
        user_id=owner.id,
        grant_id=issued.key.id,
        kind=CredentialKind.PERSONAL_KEY,
        level=AccessLevel.READ,
        concise_answers=True,
        language="zh-CN",
        timezone="Pacific/Auckland",
    )
    assert (await authentication.authenticate_key(issued.secret)).grant_id == issued.key.id


async def test_every_bad_key_answers_the_same_401(async_session: AsyncSession) -> None:
    owner = await _owner(async_session)
    revoked = await _key(async_session, owner)
    await keys.revoke_key(async_session, owner.id, revoked.key.id)

    for header in (
        None,
        "",
        "Bearer",
        "Basic dXNlcjpwYXNz",
        "Bearer hm_not_this_door",
        "Bearer lak_never-issued",
        f"Bearer {revoked.secret}",
    ):
        with pytest.raises(BaseAPIException) as refused:
            await authentication.authenticate_key(header)
        assert _refusal(refused) == (status.HTTP_401_UNAUTHORIZED, errors.KEY_REFUSED), header
        assert refused.value.headers == {"WWW-Authenticate": "Bearer"}


async def test_an_inactive_account_opens_nothing(async_session: AsyncSession) -> None:
    owner = await _owner(async_session)
    issued = await _key(async_session, owner)
    owner.is_active = False
    await async_session.flush()

    with pytest.raises(BaseAPIException) as refused:
        await authentication.authenticate_key(f"Bearer {issued.secret}")

    assert _refusal(refused) == (status.HTTP_401_UNAUTHORIZED, errors.KEY_REFUSED)


async def test_the_persons_switch_off_answers_403_with_its_code(
    async_session: AsyncSession,
) -> None:
    owner = await _owner(async_session, enabled=False)
    issued = await _key(async_session, owner)

    with pytest.raises(BaseAPIException) as refused:
        await authentication.authenticate_key(f"Bearer {issued.secret}")

    assert _refusal(refused) == (status.HTTP_403_FORBIDDEN, errors.DISABLED)


async def test_the_operators_switch_closed_reads_nothing(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _owner(async_session)
    issued = await _key(async_session, owner)

    async def closed(_: object) -> bool:
        return False

    @asynccontextmanager
    async def no_read() -> AsyncIterator[AsyncSession]:
        raise AssertionError("a closed door must read no key")
        yield async_session  # pragma: no cover

    monkeypatch.setattr(authentication, "is_capability_enabled", closed)
    monkeypatch.setattr(authentication, "get_db_context", no_read)
    with pytest.raises(BaseAPIException) as refused:
        await authentication.authenticate_key(f"Bearer {issued.secret}")

    assert _refusal(refused) == (status.HTTP_403_FORBIDDEN, errors.CAPABILITY_CLOSED)


async def test_the_last_use_is_stamped_once_per_interval(async_session: AsyncSession) -> None:
    owner = await _owner(async_session)
    issued = await _key(async_session, owner)
    grant = await async_session.get(ExternalAccessGrant, issued.key.id)
    assert grant is not None and grant.last_used_at is None

    await authentication.authenticate_key(f"Bearer {issued.secret}")
    await async_session.refresh(grant)
    first = grant.last_used_at
    grant.last_used_at = None
    await async_session.flush()
    await authentication.authenticate_key(f"Bearer {issued.secret}")
    await async_session.refresh(grant)

    assert first is not None and grant.last_used_at is None


async def test_a_failed_stamp_never_fails_the_request(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _owner(async_session)
    issued = await _key(async_session, owner)

    async def unreachable() -> Redis:
        raise RedisConnectionError("down")

    monkeypatch.setattr(authentication, "get_redis_cache", unreachable)

    principal = await authentication.authenticate_key(f"Bearer {issued.secret}")

    assert principal.grant_id == issued.key.id


def _principal(user_id: object | None = None) -> ExternalPrincipal:
    return ExternalPrincipal(
        user_id=user_id or uuid4(),  # type: ignore[arg-type]
        grant_id=uuid4(),
        kind=CredentialKind.PERSONAL_KEY,
        level=AccessLevel.STANDARD,
        concise_answers=False,
        language="fr",
        timezone="Europe/Paris",
    )


@pytest.fixture
def _allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    async def allowed(_: object) -> UsageLimitCheckResult:
        return UsageLimitCheckResult(True, UsageLimitStatus.OK, None, None)

    monkeypatch.setattr(UsageLimitService, "check_user_allowed", staticmethod(allowed))


@pytest.mark.usefixtures("_allowed")
async def test_a_key_minute_window_refuses_past_its_bound() -> None:
    principal = _principal()
    for _ in range(settings.external_access_requests_per_minute_per_key):
        await admission.require_external_admission(principal)

    with pytest.raises(BaseAPIException) as refused:
        await admission.require_external_admission(principal)

    assert _refusal(refused) == (status.HTTP_429_TOO_MANY_REQUESTS, errors.RATE_LIMITED)
    assert refused.value.headers == {"Retry-After": "60"}


@pytest.mark.usefixtures("_allowed")
async def test_the_account_window_spans_its_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "external_access_requests_per_minute_per_user", 3)
    phone = _principal()
    board = _principal(phone.user_id)

    await admission.require_external_admission(phone)
    await admission.require_external_admission(board)
    await admission.require_external_admission(phone)
    with pytest.raises(BaseAPIException) as refused:
        await admission.require_external_admission(board)

    assert _refusal(refused) == (status.HTTP_429_TOO_MANY_REQUESTS, errors.RATE_LIMITED)


@pytest.mark.usefixtures("_allowed")
async def test_an_unreadable_counting_store_admits_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=1) as dead:

        async def limiter() -> RedisRateLimiter:
            return RedisRateLimiter(dead)

        monkeypatch.setattr(admission, "get_rate_limiter", limiter)
        with pytest.raises(BaseAPIException) as refused:
            await admission.require_external_admission(_principal())

    assert _refusal(refused) == (
        status.HTTP_503_SERVICE_UNAVAILABLE,
        errors.ADMISSION_UNAVAILABLE,
    )
    assert refused.value.headers == {"Retry-After": "60"}


async def test_a_spend_ceiling_refuses_before_any_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    async def blocked(_: object) -> UsageLimitCheckResult:
        return UsageLimitCheckResult(False, UsageLimitStatus.BLOCKED_LIMIT, "limit", "cost_total")

    monkeypatch.setattr(UsageLimitService, "check_user_allowed", staticmethod(blocked))

    with pytest.raises(UsageLimitExceededError):
        await admission.require_external_admission(_principal())
