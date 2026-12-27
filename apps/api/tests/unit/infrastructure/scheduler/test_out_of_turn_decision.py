"""A structured decision rides the engine to the chat's turn, as a card's click does.

The engine ran instructions and words; a door that answers a waiting card with a decision
(the holder of a lived-in account) hands it the decision too, and the turn receives it the
way the chat's own route passes it.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.infrastructure.scheduler.out_of_turn_run import StreamRequest, _one_attempt

pytestmark = pytest.mark.unit


def _request(**overrides: Any) -> StreamRequest:
    base: dict[str, Any] = {
        "user_id": uuid4(),
        "prompt": "Confirmer",
        "session_id": "resident_test",
        "language": "fr",
        "timezone": "Europe/Paris",
        "display_name": "Camille",
        "display_mode": "markdown",
        "timeout_seconds": 30,
        "max_attempts": 1,
        "retry_delay_seconds": 0,
    }
    return StreamRequest(**{**base, **overrides})


async def _seen_by_the_turn(request: StreamRequest) -> dict[str, Any]:
    seen: dict[str, Any] = {}

    async def response(**kwargs: Any):
        seen.update(kwargs)
        yield SimpleNamespace(type="token", content="ok")

    with patch("src.domains.agents.api.service.AgentService") as service:
        service.return_value.stream_chat_response = response
        await _one_attempt(request, 1)
    return seen


async def test_a_decision_reaches_the_turn_as_a_dict_of_its_own() -> None:
    decision = {"message_id": "q-1", "action": "edit", "modification_instructions": "plus court"}

    seen = await _seen_by_the_turn(_request(hitl_decision=decision))

    assert seen["hitl_decision"] == decision
    # A copy: the turn may not write into what its caller still holds.
    assert seen["hitl_decision"] is not decision


async def test_a_run_that_carries_no_decision_sends_none() -> None:
    seen = await _seen_by_the_turn(_request())

    assert seen["hitl_decision"] is None
