"""The assistant's confirmed SMS card, through the one sending door, on real PostgreSQL.

Spec 2026-11-18, § 5.8: the executor hands each recipient over as the assistant; replaying the
same card sends nothing twice (the submission is named by what is sent and the card's nonce);
an edited card is a new submission.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.agents.drafts import SmsDraftInput, SmsDraftRecipient
from src.domains.agents.tools.sms_send_tools import execute_sms_draft
from src.domains.sms.sending_models import SmsOutgoing
from tests.integration.test_application_memory_independent_transactions import (
    committed_actor as committed_actor,
)
from tests.integration.test_sms_sending import _ADDRESS, _ALICE, _BOB, _Mailbox
from tests.integration.test_sms_sending import activated as activated
from tests.integration.test_sms_sending import mailbox as mailbox

pytestmark = pytest.mark.integration


def _card(body: str = "On se voit à 18 h ?") -> dict[str, object]:
    return SmsDraftInput(
        recipients=[
            SmsDraftRecipient(name="Alice", line=_ALICE),
            SmsDraftRecipient(name="Bob", line=_BOB),
        ],
        body=body,
        nonce="card-nonce",
    ).model_dump()


async def _authors(engine: AsyncEngine, owner: UUID) -> list[str]:
    async with AsyncSession(engine) as db:
        return list(
            await db.scalars(select(SmsOutgoing.author).where(SmsOutgoing.user_id == owner))
        )


async def test_a_confirmed_card_is_handed_over_once_as_the_assistant(
    mailbox: _Mailbox, activated: str, committed_actor: UUID, async_engine: AsyncEngine
) -> None:
    first = await execute_sms_draft(_card(), committed_actor, None)
    assert first["success"] is True and first["name"] == "Alice, Bob"
    assert [(to, subject) for to, subject, _ in mailbox.sent] == [
        (_ADDRESS, activated),
        (_ADDRESS, activated),
    ]
    assert await _authors(async_engine, committed_actor) == ["assistant", "assistant"]

    # The same card confirmed again (a replayed confirmation): nothing leaves twice.
    replayed = await execute_sms_draft(_card(), committed_actor, None)
    assert replayed["success"] is True
    assert len(mailbox.sent) == 2

    # An edited card is another submission.
    edited = await execute_sms_draft(_card("On se voit à 19 h ?"), committed_actor, None)
    assert edited["success"] is True
    assert len(mailbox.sent) == 4
