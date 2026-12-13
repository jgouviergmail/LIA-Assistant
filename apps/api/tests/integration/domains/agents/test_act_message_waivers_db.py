"""The words that dispensed an act, on PostgreSQL: kept once, shown to their account alone.

ADR-418 C4: when the person's own message dispensed a draft from its card, its words are
kept (encrypted) so the register shows them beside the act, whose ``approval_ref`` is the
draft; they leave with the account.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.authority.acts import Act
from src.domains.agents.authority.models import ActMessageWaiver
from src.domains.agents.authority.repository import ActMessageWaiverRepository
from src.domains.agents.effects.draft_approval import (
    DRAFT_CRITIQUE_KIND,
    MESSAGE_WAIVER_KIND,
)
from src.domains.agents.effects.router import _entries
from src.domains.users.account_deletion_service import build_purge_statements
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

WORDS = "no need to confirm"


async def _account(db: AsyncSession) -> User:
    user = User(email=f"waiver-{uuid4().hex[:8]}@example.test", hashed_password="x", is_active=True)
    db.add(user)
    await db.flush()
    return user


def _effect(user_id: object, draft_id: str, kind: str) -> SimpleNamespace:
    """A ledger row as the register reads it (the columns ``_entry`` reads)."""
    return SimpleNamespace(
        id=uuid4(),
        user_id=user_id,
        label=None,
        tool_name="draft:email",
        mutation_policy="draft",
        status="succeeded",
        source="user",
        execution_mode="pipeline",
        approval_kind=kind,
        approval_ref=draft_id,
        error_code=None,
        claimed_at=datetime.now(UTC),
        closed_at=None,
    )


async def test_the_words_are_kept_encrypted_once_per_draft(async_session: AsyncSession) -> None:
    owner = await _account(async_session)
    repo = ActMessageWaiverRepository(async_session)

    await repo.record(owner.id, "draft-1", Act.MAIL, WORDS)
    await repo.record(owner.id, "draft-1", Act.MAIL, "another answer of the same draft")

    rows = (
        (
            await async_session.execute(
                select(ActMessageWaiver).where(ActMessageWaiver.user_id == owner.id)
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].passage_encrypted != WORDS
    assert await repo.passages_for(owner.id, ["draft-1", "draft-2"]) == {"draft-1": WORDS}


async def test_an_account_reads_its_own_words_alone(async_session: AsyncSession) -> None:
    owner, other = await _account(async_session), await _account(async_session)
    await ActMessageWaiverRepository(async_session).record(other.id, "draft-1", Act.MAIL, WORDS)

    assert await ActMessageWaiverRepository(async_session).passages_for(owner.id, ["draft-1"]) == {}


async def test_the_register_shows_the_words_beside_the_act_they_answered(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    await ActMessageWaiverRepository(async_session).record(owner.id, "draft-1", Act.MAIL, WORDS)
    waived = _effect(owner.id, "draft-1", MESSAGE_WAIVER_KIND)
    carded = _effect(owner.id, "draft-2", DRAFT_CRITIQUE_KIND)

    entries = await _entries(async_session, owner.id, [waived, carded])

    assert [entry.approval_words for entry in entries] == [WORDS, None]


async def test_the_account_purge_takes_its_words_and_no_one_else_s(
    async_session: AsyncSession,
) -> None:
    owner, other = await _account(async_session), await _account(async_session)
    repo = ActMessageWaiverRepository(async_session)
    await repo.record(owner.id, "draft-1", Act.MAIL, WORDS)
    await repo.record(other.id, "draft-1", Act.MAIL, WORDS)

    await async_session.execute(dict(build_purge_statements(owner.id))["act_message_waivers"])

    left = await async_session.execute(
        select(ActMessageWaiver.user_id).where(ActMessageWaiver.user_id.in_([owner.id, other.id]))
    )
    assert left.scalars().all() == [other.id]
