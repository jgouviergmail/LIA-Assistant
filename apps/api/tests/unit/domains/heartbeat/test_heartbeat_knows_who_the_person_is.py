"""A heartbeat decides and writes knowing who the person is (ADR-412).

Its context is the person's own mail and agenda: a note they mailed themself, an event
they organise. Read without the identity, « From: <their own name> » is a stranger
writing to them — the proactive discussion's incident of 2026-12-08, one surface over.
"""

from __future__ import annotations

import pytest

from src.domains.heartbeat.prompts import decision_messages, message_prompt
from src.domains.heartbeat.schemas import HeartbeatContext
from src.infrastructure.owner_identity import OwnerIdentity, owner_identity_block
from tests.helpers.owner_identity import FICTIONAL_OWNER

pytestmark = pytest.mark.unit

_BLOCK = owner_identity_block(FICTIONAL_OWNER)


async def _writing(identity: OwnerIdentity) -> str:
    return await message_prompt(
        "Your plumber appointment is at noon.",
        HeartbeatContext(owner_identity=identity),
        "en",
        personality_instruction=None,
        user_id=None,
        facts_block=None,
        exchanges=(),
    )


def test_the_decision_reads_who_the_person_is() -> None:
    system, human = decision_messages(HeartbeatContext(owner_identity=FICTIONAL_OWNER), "en")

    assert _BLOCK in str(system.content)
    assert "robin@example.test" not in str(human.content)


async def test_the_writing_reads_who_the_person_is() -> None:
    assert _BLOCK in await _writing(FICTIONAL_OWNER)


async def test_an_account_stating_nothing_adds_nothing() -> None:
    header = _BLOCK.splitlines()[0]
    system, _ = decision_messages(HeartbeatContext(), "en")

    assert header not in str(system.content)
    assert header not in await _writing(OwnerIdentity.empty())
