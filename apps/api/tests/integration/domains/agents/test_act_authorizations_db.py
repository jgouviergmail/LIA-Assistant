"""Act authorizations on PostgreSQL: what a grant holds, when, and for whom (ADR-418)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.authority.acts import OWN_SPACE, Act, Target, TargetKind
from src.domains.agents.authority.models import ActAuthorization
from src.domains.agents.authority.repository import ActAuthorizationRepository
from src.domains.users.account_deletion_service import build_purge_statements
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

ALICE = Target(TargetKind.ADDRESS, "alice@example.com")
BOB = Target(TargetKind.ADDRESS, "bob@example.com")


async def _account(db: AsyncSession) -> User:
    user = User(email=f"grants-{uuid4().hex[:8]}@example.test", hashed_password="x", is_active=True)
    db.add(user)
    await db.flush()
    return user


def _later() -> datetime:
    return datetime.now(UTC) + timedelta(seconds=1)


async def test_a_grant_holds_for_its_act_and_target_alone(async_session: AsyncSession) -> None:
    owner, other = await _account(async_session), await _account(async_session)
    repo = ActAuthorizationRepository(async_session)
    await repo.grant(owner.id, Act.MAIL, [ALICE], granted_from="card")

    assert await repo.held_at(owner.id, Act.MAIL, [ALICE, BOB], _later()) == frozenset({ALICE})
    assert await repo.held_at(owner.id, Act.SMS, [ALICE], _later()) == frozenset()
    assert await repo.held_at(other.id, Act.MAIL, [ALICE], _later()) == frozenset()


async def test_granting_twice_keeps_one_active_grant(async_session: AsyncSession) -> None:
    owner = await _account(async_session)
    repo = ActAuthorizationRepository(async_session)

    first = await repo.grant(owner.id, Act.MAIL, [ALICE], granted_from="card")
    second = await repo.grant(owner.id, Act.MAIL, [ALICE, BOB], granted_from="settings")

    assert [row.id for row in first] == [second[0].id]
    assert {(row.target, row.granted_from) for row in second} == {
        ("alice@example.com", "card"),
        ("bob@example.com", "settings"),
    }
    assert len(await repo.list_active(owner.id)) == 2


async def test_a_revoked_grant_holds_no_more_and_its_row_stays(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    repo = ActAuthorizationRepository(async_session)
    [granted] = await repo.grant(owner.id, Act.TASK, [OWN_SPACE], granted_from="settings")

    revoked = await repo.revoke(owner.id, granted.id)

    assert revoked is not None and revoked.revoked_at is not None
    assert await repo.held_at(owner.id, Act.TASK, [OWN_SPACE], _later()) == frozenset()
    assert await repo.list_active(owner.id) == []
    kept = await async_session.get(ActAuthorization, granted.id)
    assert kept is not None and kept.revoked_at is not None
    [again] = await repo.grant(owner.id, Act.TASK, [OWN_SPACE], granted_from="card")
    assert again.id != granted.id and again.revoked_at is None


async def test_a_grant_holds_from_its_creation_until_its_revocation(
    async_session: AsyncSession,
) -> None:
    """A draft is judged against the grants active when it was built, never later ones."""
    owner = await _account(async_session)
    repo = ActAuthorizationRepository(async_session)
    built_before = datetime.now(UTC) - timedelta(seconds=1)
    [granted] = await repo.grant(owner.id, Act.MAIL, [ALICE], granted_from="settings")
    # A draft built the instant the grant was made, before anyone revoked it.
    built_while_held = granted.created_at

    assert await repo.held_at(owner.id, Act.MAIL, [ALICE], built_before) == frozenset()
    assert await repo.held_at(owner.id, Act.MAIL, [ALICE], built_while_held) == frozenset({ALICE})

    await repo.revoke(owner.id, granted.id)
    built_after = datetime.now(UTC) + timedelta(seconds=2)
    assert await repo.held_at(owner.id, Act.MAIL, [ALICE], built_while_held) == frozenset({ALICE})
    assert await repo.held_at(owner.id, Act.MAIL, [ALICE], built_after) == frozenset()


async def test_nobody_revokes_another_account_s_grant(async_session: AsyncSession) -> None:
    owner, other = await _account(async_session), await _account(async_session)
    repo = ActAuthorizationRepository(async_session)
    [granted] = await repo.grant(owner.id, Act.MAIL, [ALICE], granted_from="card")

    assert await repo.revoke(other.id, granted.id) is None
    assert await repo.revoke(owner.id, uuid4()) is None
    assert await repo.held_at(owner.id, Act.MAIL, [ALICE], _later()) == frozenset({ALICE})


async def test_the_list_is_the_account_s_active_grants_in_a_stable_order(
    async_session: AsyncSession,
) -> None:
    owner, other = await _account(async_session), await _account(async_session)
    repo = ActAuthorizationRepository(async_session)
    await repo.grant(owner.id, Act.MAIL, [BOB, ALICE], granted_from="card")
    await repo.grant(owner.id, Act.EVENT, [OWN_SPACE], granted_from="settings")
    [gone] = await repo.grant(
        owner.id, Act.SMS, [Target(TargetKind.PHONE, "+33612345678")], granted_from="card"
    )
    await repo.revoke(owner.id, gone.id)
    await repo.grant(other.id, Act.MAIL, [ALICE], granted_from="card")

    listed = await repo.list_active(owner.id)

    assert [(row.act, row.target) for row in listed] == [
        ("event", "own"),
        ("mail", "alice@example.com"),
        ("mail", "bob@example.com"),
    ]


async def test_holding_a_grant_of_an_act_is_one_read_of_the_account_s_active_grants(
    async_session: AsyncSession,
) -> None:
    """What lets a routine build a draft: an ACTIVE grant of one of the acts, its own."""
    owner, other = await _account(async_session), await _account(async_session)
    repo = ActAuthorizationRepository(async_session)
    [granted] = await repo.grant(owner.id, Act.MAIL, [ALICE], granted_from="card")
    await repo.grant(
        other.id, Act.SMS, [Target(TargetKind.PHONE, "+33612345678")], granted_from="card"
    )

    assert await repo.holds_any_of(owner.id, [Act.MAIL, Act.EVENT]) is True
    assert await repo.holds_any_of(owner.id, [Act.SMS]) is False
    assert await repo.holds_any_of(owner.id, []) is False

    await repo.revoke(owner.id, granted.id)
    assert await repo.holds_any_of(owner.id, [Act.MAIL]) is False


async def test_the_account_purge_takes_its_grants_and_no_one_else_s(
    async_session: AsyncSession,
) -> None:
    """Account deletion soft-deletes the user row: no cascade fires, the purge deletes them."""
    owner, other = await _account(async_session), await _account(async_session)
    repo = ActAuthorizationRepository(async_session)
    await repo.grant(owner.id, Act.MAIL, [ALICE], granted_from="card")
    await repo.grant(other.id, Act.MAIL, [ALICE], granted_from="card")

    statements = dict(build_purge_statements(owner.id))
    await async_session.execute(statements["act_authorizations"])

    left = await async_session.execute(
        select(ActAuthorization.user_id).where(ActAuthorization.user_id.in_([owner.id, other.id]))
    )
    assert left.scalars().all() == [other.id]
