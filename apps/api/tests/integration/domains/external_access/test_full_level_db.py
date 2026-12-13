"""An act a Complete key dispensed, on PostgreSQL: filed under the key's kind (ADR-420).

The ledger's ``approval_kind`` is a 30-character column: the kind is claimed, read back and
shown by the register with nothing beside it (a key's dispensation carries no words), bound to
its draft as the card's would be (the strict families' check: ``test_draft_approval``).
"""

from __future__ import annotations

import hashlib
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.effects.digest import draft_digest
from src.domains.agents.effects.draft_approval import EXTERNAL_KEY_AUTHORIZATION_KIND
from src.domains.agents.effects.repository import EffectLedgerRepository
from src.domains.agents.effects.router import _entries
from src.domains.agents.effects.schemas import ClaimRequest
from src.domains.users.models import User

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

CONTENT = {"to": "paul@example.com", "subject": "Demain", "body": "J'arrive."}


async def _account(db: AsyncSession) -> User:
    user = User(email=f"full-{uuid4().hex[:8]}@example.com", hashed_password="x", is_active=True)
    db.add(user)
    await db.flush()
    return user


async def test_a_dispensed_act_is_filed_and_shown_under_the_key_s_kind(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session)
    draft_id = f"draft-{uuid4().hex[:8]}"

    outcome = await EffectLedgerRepository(async_session).claim(
        ClaimRequest(
            user_id=owner.id,
            thread_id="thread-full",
            run_id="run-full",
            source="user",
            execution_mode="pipeline",
            tool_name="draft:email",
            mutation_policy="draft",
            idempotency_key=f"draft:{draft_id}",
            args_digest=hashlib.sha256(draft_id.encode()).hexdigest(),
            approval_kind=EXTERNAL_KEY_AUTHORIZATION_KIND,
            approval_ref=draft_id,
            draft_digest=draft_digest(CONTENT),
        )
    )
    await async_session.flush()

    assert outcome.claimed
    assert (outcome.effect.approval_kind, outcome.effect.approval_ref) == (
        EXTERNAL_KEY_AUTHORIZATION_KIND,
        draft_id,
    )
    [entry] = await _entries(async_session, owner.id, [outcome.effect])
    assert (entry.approval_kind, entry.approval_words) == (EXTERNAL_KEY_AUTHORIZATION_KIND, None)
