"""The person's grants answer a draft, and the card's button grants, on PostgreSQL (ADR-418)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.agents.authority import standing
from src.domains.agents.authority.acts import Act, Target, TargetKind
from src.domains.agents.authority.repository import ActAuthorizationRepository
from src.domains.agents.authority.standing import (
    StandingApproval,
    grant_from_card,
    standing_approval,
)
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

ALICE = Target(TargetKind.ADDRESS, "alice@example.com")
BOB = Target(TargetKind.ADDRESS, "bob@example.com")
TO_BOTH = {"to": "Alice <alice@example.com>", "cc": "bob@example.com", "subject": "s"}


@pytest.fixture(autouse=True)
def _one_session(async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """The module's own sessions are the test's, inside its rollback."""

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session

    monkeypatch.setattr(standing, "get_db_context", session)
    monkeypatch.setattr(settings, "act_authorizations_enabled", True)


async def _account(db: AsyncSession) -> User:
    user = User(
        email=f"standing-{uuid4().hex[:8]}@example.test", hashed_password="x", is_active=True
    )
    db.add(user)
    await db.flush()
    return user


async def test_every_target_granted_answers_the_draft(async_session: AsyncSession) -> None:
    owner = await _account(async_session)
    repo = ActAuthorizationRepository(async_session)
    await repo.grant(owner.id, Act.MAIL, [ALICE], granted_from="settings")

    assert await standing_approval(owner.id, "email", TO_BOTH) is None

    await repo.grant(owner.id, Act.MAIL, [BOB], granted_from="settings")
    assert await standing_approval(owner.id, "email", TO_BOTH) == StandingApproval(Act.MAIL)
    assert await standing_approval(owner.id, "email_reply", {"to": "alice@example.com"}) == (
        StandingApproval(Act.MAIL)
    )


async def test_a_grant_answers_nothing_once_switched_off_or_revoked(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await _account(async_session)
    repo = ActAuthorizationRepository(async_session)
    [granted] = await repo.grant(owner.id, Act.MAIL, [ALICE], granted_from="card")
    to_alice = {"to": "alice@example.com"}

    monkeypatch.setattr(settings, "act_authorizations_enabled", False)
    assert await standing_approval(owner.id, "email", to_alice) is None

    monkeypatch.setattr(settings, "act_authorizations_enabled", True)
    assert await standing_approval(owner.id, "email", to_alice) == StandingApproval(Act.MAIL)
    await repo.revoke(owner.id, granted.id)
    assert await standing_approval(owner.id, "email", to_alice) is None


async def test_another_account_s_grant_answers_nothing(async_session: AsyncSession) -> None:
    owner, other = await _account(async_session), await _account(async_session)
    await ActAuthorizationRepository(async_session).grant(
        other.id, Act.MAIL, [ALICE], granted_from="card"
    )

    assert await standing_approval(owner.id, "email", {"to": "alice@example.com"}) is None


async def test_the_card_grants_every_target_it_showed_once(async_session: AsyncSession) -> None:
    owner = await _account(async_session)
    repo = ActAuthorizationRepository(async_session)

    assert await grant_from_card(owner.id, "email", TO_BOTH) == Act.MAIL
    assert await grant_from_card(owner.id, "email", TO_BOTH) == Act.MAIL

    granted = await repo.list_active(owner.id)
    assert [(row.act, row.target, row.granted_from) for row in granted] == [
        ("mail", "alice@example.com", "card"),
        ("mail", "bob@example.com", "card"),
    ]
    assert await standing_approval(owner.id, "email", TO_BOTH) == StandingApproval(Act.MAIL)


async def test_a_sign_in_card_grants_its_site_and_the_grant_answers_that_site_alone(
    async_session: AsyncSession,
) -> None:
    """ADR-419: « sign in with your vault » toward a site, as PostgreSQL's CHECK takes it."""
    owner = await _account(async_session)
    sign_in = {"site": "shop.example", "identifier": "p@example.org", "login_id": str(uuid4())}

    assert await grant_from_card(owner.id, "browser_sign_in", sign_in) == Act.SIGN_IN

    [granted] = await ActAuthorizationRepository(async_session).list_active(owner.id)
    assert (granted.act, granted.target_kind, granted.target) == ("sign_in", "site", "shop.example")
    assert await standing_approval(owner.id, "browser_sign_in", sign_in) == StandingApproval(
        Act.SIGN_IN
    )
    elsewhere = {**sign_in, "site": "accounts.shop.example"}
    assert await standing_approval(owner.id, "browser_sign_in", elsewhere) is None


async def test_a_card_that_always_asks_grants_nothing(async_session: AsyncSession) -> None:
    owner = await _account(async_session)

    assert await grant_from_card(owner.id, "email_delete", {"to": "alice@example.com"}) is None
    assert await grant_from_card(owner.id, "email", {"to": "not an address"}) is None
    assert await ActAuthorizationRepository(async_session).list_active(owner.id) == []
