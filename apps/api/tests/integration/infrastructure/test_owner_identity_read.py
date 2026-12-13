"""Who the person is, read from what the account holds on real PostgreSQL (ADR-412).

The identity every model call is told comes from four places the account already
stores — the profile's name and login address, every OAuth grant's address, every
Apple connector's Apple ID, the declared phone number and its verification — and from
no provider call. These tests read them back through the real ORM and SQL.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.security.utils import encrypt_data
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType, OAuthGrant
from src.domains.connectors.schemas import AppleCredentials
from src.domains.users.models import User
from src.infrastructure.owner_identity import OwnerIdentity
from src.infrastructure.owner_identity_reader import read_owner_identity
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _grant(db: AsyncSession, owner: UUID, *, email: str | None, subject: str) -> UUID:
    grant = OAuthGrant(
        id=uuid4(),
        user_id=owner,
        provider="google",
        client_id="identity-test",
        subject=subject,
        email=email,
        scopes=[],
        credentials_encrypted="not-read",
    )
    db.add(grant)
    await db.flush()
    return grant.id


@pytest.fixture
async def owner(async_engine: AsyncEngine, committed_user_ids: list[UUID]) -> AsyncIterator[UUID]:
    identity = await commit_owner(async_engine, committed_user_ids, full_name="Robin Fictional")
    try:
        yield identity
    finally:
        async with AsyncSession(async_engine) as db:
            await db.execute(delete(Connector).where(Connector.user_id == identity))
            await db.execute(delete(OAuthGrant).where(OAuthGrant.user_id == identity))
            await db.commit()


async def test_every_account_address_is_the_persons_and_the_login_comes_first(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    async with AsyncSession(async_engine) as db:
        gmail = await _grant(db, owner, email="Robin.Mail@Example.test", subject="a")
        # A disconnected account still names the person in what it sent before.
        old = await _grant(db, owner, email="robin.old@example.test", subject="b")
        await _grant(db, owner, email=None, subject="c")
        db.add_all(
            [
                Connector(
                    user_id=owner,
                    connector_type=ConnectorType.GOOGLE_GMAIL,
                    status=ConnectorStatus.ACTIVE,
                    oauth_grant_id=gmail,
                    scopes=[],
                    credentials_encrypted="not-read-for-a-grant",
                ),
                Connector(
                    user_id=owner,
                    connector_type=ConnectorType.MICROSOFT_OUTLOOK,
                    status=ConnectorStatus.REVOKED,
                    oauth_grant_id=old,
                    scopes=[],
                    credentials_encrypted="not-read-for-a-grant",
                ),
                Connector(
                    user_id=owner,
                    connector_type=ConnectorType.APPLE_EMAIL,
                    status=ConnectorStatus.ACTIVE,
                    scopes=[],
                    credentials_encrypted=encrypt_data(
                        AppleCredentials(
                            apple_id="Robin@iCloud.example", app_password="x"
                        ).model_dump_json()
                    ),
                ),
                Connector(
                    user_id=owner,
                    connector_type=ConnectorType.APPLE_CALENDAR,
                    status=ConnectorStatus.ACTIVE,
                    scopes=[],
                    credentials_encrypted="unreadable-ciphertext",
                ),
            ]
        )
        await db.commit()

    async with AsyncSession(async_engine) as db:
        identity = await read_owner_identity(db, owner)

    assert identity.full_name == "Robin Fictional"
    assert identity.display_name == "Robin"
    assert identity.addresses == (
        f"owner-{owner}@example.test",
        "robin.mail@example.test",
        "robin.old@example.test",
        "robin@icloud.example",
    )
    assert identity.owns_address("Robin <ROBIN.MAIL@example.test>")


async def test_the_declared_number_and_its_verification_are_read(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(User)
            .where(User.id == owner)
            .values(phone_number_encrypted=encrypt_data("+33612345678"))
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        declared = await read_owner_identity(db, owner)

    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(User).where(User.id == owner).values(phone_number_verified_at=datetime.now(UTC))
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        verified = await read_owner_identity(db, owner)

    assert (declared.phone_number, declared.phone_verified) == ("+33612345678", False)
    assert (verified.phone_number, verified.phone_verified) == ("+33612345678", True)


async def test_an_unknown_or_deleted_account_states_nothing(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    async with AsyncSession(async_engine) as db:
        unknown = await read_owner_identity(db, uuid4())
        await db.execute(update(User).where(User.id == owner).values(deleted_at=datetime.now(UTC)))
        await db.commit()
    async with AsyncSession(async_engine) as db:
        deleted = await read_owner_identity(db, owner)

    assert unknown == OwnerIdentity.empty()
    assert deleted == OwnerIdentity.empty()


async def test_a_caller_s_partly_loaded_account_is_read_whole(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    """A caller's session may already hold the account loaded with a few columns (the
    discussions' policy repository loads five): the reader reads its own columns,
    whatever that session holds, and never lazy-loads one in an async session."""
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(User)
            .where(User.id == owner)
            .values(phone_number_encrypted=encrypt_data("+33612345678"))
        )
        await db.commit()
    async with AsyncSession(async_engine) as db:
        # The caller's session holds the account with some columns expired (a re-read
        # over the same instance, a write): touching one would load it lazily.
        held = await db.get(User, owner)
        assert held is not None
        db.expire(held, ["full_name", "email", "phone_number_encrypted"])

        identity = await read_owner_identity(db, owner)

    assert identity.full_name == "Robin Fictional"
    assert identity.phone_number == "+33612345678"
