"""A stopped turn closes as interrupted, its question and its signal forgotten, whatever fails."""

from __future__ import annotations

import uuid
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from src.core.conversation_execution import RunEnd
from src.core.run_authority import RunAuthority, run_authority_scope
from src.domains.agents.api import turn_stop
from src.domains.agents.api.turn_stop import settle_stop
from tests.fixtures.instruction_runtime import instruction_runtime

pytestmark = pytest.mark.unit


async def test_a_stop_declares_the_end_and_runs_every_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    forget = AsyncMock(side_effect=ConnectionError("cache down"))
    clear = AsyncMock()
    monkeypatch.setattr(turn_stop, "forget_question_of_run", forget)
    monkeypatch.setattr(turn_stop, "clear_cancel", clear)
    redis = object()

    with instruction_runtime(uuid.uuid4()) as admission:
        authority = RunAuthority(replace(admission))
        with run_authority_scope(authority):
            await settle_stop(redis, admission)  # type: ignore[arg-type]

    assert authority.end is RunEnd.INTERRUPTED
    forget.assert_awaited_once_with(admission, redis=redis)
    clear.assert_awaited_once_with(redis, admission.stream_id)
