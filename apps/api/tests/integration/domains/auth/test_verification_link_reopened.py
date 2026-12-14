"""A verification link opened again reads its verified address, on PostgreSQL and Redis.

Demonstrator, 2026-12-14: the link's first use verified and activated the account,
a second request with the same token was refused as reused, and the person read
« invalid or expired » on a verified account. Production mode mints a JTI and
spends it in the real blacklist; the second opening must answer the address, write
nothing, and never turn back on an account an administrator turned off since. A
spent link for an address still unverified stays refused.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from uuid import UUID, uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import JTI_BLACKLIST_REDIS_PREFIX
from src.core.exceptions import BaseAPIException
from src.core.security.utils import create_verification_token, mark_token_used, verify_token
from src.domains.auth.service import AuthService
from src.domains.users.models import User
from src.infrastructure.cache import redis as redis_module

pytestmark = pytest.mark.integration


@dataclass
class Blacklist:
    """The JTI blacklist on the disposable test Redis, and the JTIs a test minted."""

    client: Redis
    minted: list[str] = field(default_factory=list)

    def token_for(self, email: str) -> str:
        """Mint a verification token whose JTI this test owns."""
        token = create_verification_token(email)
        payload = verify_token(token)
        assert payload is not None and payload.get("jti"), "production mints a JTI"
        self.minted.append(str(payload["jti"]))
        return token


@pytest.fixture
async def blacklist(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Blacklist]:
    """Production mode on a demonstrator, its blacklist on the test Redis."""
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "demo_mode_enabled", True)
    client = Redis.from_url(str(settings.redis_url), decode_responses=True)

    async def session() -> Redis:
        return client

    monkeypatch.setattr(redis_module, "get_redis_session", session)
    state = Blacklist(client)
    try:
        yield state
    finally:
        for jti in state.minted:
            await client.delete(f"{JTI_BLACKLIST_REDIS_PREFIX}{jti}")
        await client.aclose()


async def _unverified_account(engine: AsyncEngine, identities: list[UUID]) -> str:
    identity = uuid4()
    email = f"verify-{identity}@example.com"
    async with AsyncSession(engine) as db:
        db.add(
            User(
                id=identity,
                email=email,
                full_name="Fictional signup",
                is_active=False,
                is_verified=False,
                is_superuser=False,
                timezone="UTC",
            )
        )
        await db.flush()
        identities.append(identity)
        await db.commit()
    return email


async def _account(engine: AsyncEngine, email: str) -> User:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        return (await db.execute(select(User).where(User.email == email))).scalar_one()


async def test_a_reopened_link_reads_the_verified_address_and_writes_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], blacklist: Blacklist
) -> None:
    email = await _unverified_account(async_engine, committed_user_ids)
    token = blacklist.token_for(email)

    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        first = await AuthService(db).verify_email(token)
    assert first.is_verified is True
    assert first.is_active is True  # the demonstrator's verified mail is the approval
    verified = await _account(async_engine, email)

    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        again = await AuthService(db).verify_email(token)
    assert again.is_verified is True
    assert again.is_active is True
    assert (await _account(async_engine, email)).updated_at == verified.updated_at


async def test_a_reopened_link_never_turns_a_disabled_account_back_on(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], blacklist: Blacklist
) -> None:
    email = await _unverified_account(async_engine, committed_user_ids)
    token = blacklist.token_for(email)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        await AuthService(db).verify_email(token)
    async with AsyncSession(async_engine) as db:
        await db.execute(update(User).where(User.email == email).values(is_active=False))
        await db.commit()

    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        again = await AuthService(db).verify_email(token)
    assert again.is_active is False
    assert (await _account(async_engine, email)).is_active is False


async def test_a_spent_link_for_an_unverified_address_stays_refused(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], blacklist: Blacklist
) -> None:
    email = await _unverified_account(async_engine, committed_user_ids)
    token = blacklist.token_for(email)
    await mark_token_used(blacklist.minted[-1], "email_verification")

    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        with pytest.raises(BaseAPIException) as refused:
            await AuthService(db).verify_email(token)
    assert refused.value.status_code == 401
    assert (await _account(async_engine, email)).is_verified is False
