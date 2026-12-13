"""A turn a person started from their own device: its position reaches the tools, and the Stop ends it.

A routine, a ticket and a voice delegation are unchanged: nothing watches a Stop for them.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.config import settings
from src.core.conversation_execution import RunAdmission, RunEnd
from src.core.run_authority import RunAuthority, current_run_authority
from src.core.stream_codes import RUN_STOPPED_ERROR_CODE
from src.domains.agents.api.schemas import BrowserContext, BrowserGeolocation
from src.infrastructure.scheduler import out_of_turn_run
from src.infrastructure.scheduler.out_of_turn_run import (
    RunOutcome,
    StreamRequest,
    stream_instruction,
)
from tests.fixtures.instruction_runtime import instruction_runtime

pytestmark = pytest.mark.unit

USER = uuid.uuid4()
_STOP = "src.domains.agents.api.turn_stop"


@pytest.fixture(autouse=True)
def runtime() -> Iterator[RunAdmission]:
    with instruction_runtime(USER) as admission:
        yield admission


def _request(**overrides: Any) -> StreamRequest:
    base: dict[str, Any] = {
        "user_id": USER,
        "prompt": "Quelle météo demain ?",
        "session_id": "external_1",
        "language": "fr",
        "timezone": "Europe/Paris",
        "display_name": "Alice",
        "display_mode": "markdown",
        "timeout_seconds": 30,
        "max_attempts": 1,
        "retry_delay_seconds": 0,
    }
    base.update(overrides)
    return StreamRequest(**base)


class _Service:
    """An agent service whose turn answers at once, or runs until something stops it."""

    def __init__(self, *, slow: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self.authority: RunAuthority | None = None
        self.started = asyncio.Event()
        self.slow = slow

    def stream_chat_response(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)

        async def generator() -> Any:
            self.authority = current_run_authority()
            self.started.set()
            if self.slow:
                await asyncio.sleep(30)
            yield SimpleNamespace(type="token", content="Beau.", metadata=None)

        return generator()


@pytest.fixture
def stop_signal(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """The chat's Stop, as the watch reads it; the cleanups recorded."""
    monkeypatch.setattr(settings, "background_runs_cancel_poll_seconds", 0.01)
    signal = MagicMock(requested=False)

    async def requested(_: object, stream_id: str) -> bool:
        signal.stream_id = stream_id
        return bool(signal.requested)

    monkeypatch.setattr(f"{_STOP}.is_cancel_requested", requested)
    monkeypatch.setattr(f"{_STOP}.forget_question_of_run", AsyncMock())
    monkeypatch.setattr(f"{_STOP}.clear_cancel", AsyncMock())
    monkeypatch.setattr(
        "src.infrastructure.cache.redis.get_redis_cache", AsyncMock(return_value=object())
    )
    return signal


async def test_the_shared_position_reaches_the_turn() -> None:
    service = _Service()
    position = BrowserContext(geolocation=BrowserGeolocation(lat=45.76, lon=4.84, accuracy=20))

    with patch("src.domains.agents.api.service.AgentService", return_value=service):
        result = await stream_instruction(_request(browser_context=position))

    assert result.outcome is RunOutcome.SUCCESS
    assert service.calls[0]["browser_context"] is position


async def test_a_routine_carries_no_position() -> None:
    service = _Service()

    with patch("src.domains.agents.api.service.AgentService", return_value=service):
        await stream_instruction(_request())

    assert service.calls[0]["browser_context"] is None


async def test_a_stoppable_run_is_reserved_stoppable(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[bool] = []
    real = out_of_turn_run.internal_turn

    def recording(*args: Any, **kwargs: Any) -> Any:
        seen.append(bool(kwargs.get("cancellable")))
        return real(*args, **kwargs)

    monkeypatch.setattr(out_of_turn_run, "internal_turn", recording)
    with patch("src.domains.agents.api.service.AgentService", return_value=_Service()):
        await stream_instruction(_request(cancellable=True))
        await stream_instruction(_request())

    assert seen == [True, False]


async def test_the_chat_stop_ends_a_device_turn_as_interrupted(stop_signal: MagicMock) -> None:
    service = _Service(slow=True)

    with patch("src.domains.agents.api.service.AgentService", return_value=service):
        run = asyncio.create_task(stream_instruction(_request(cancellable=True)))
        await asyncio.wait_for(service.started.wait(), timeout=5)
        stop_signal.requested = True
        result = await asyncio.wait_for(run, timeout=5)

    assert result.outcome is RunOutcome.FAILED
    assert result.error_code == RUN_STOPPED_ERROR_CODE
    assert service.authority is not None and service.authority.end is RunEnd.INTERRUPTED
    assert stop_signal.stream_id == result.admission.stream_id  # type: ignore[union-attr]


async def test_a_cancellation_that_is_not_a_stop_still_propagates(
    stop_signal: MagicMock,
) -> None:
    service = _Service(slow=True)

    with patch("src.domains.agents.api.service.AgentService", return_value=service):
        run = asyncio.create_task(stream_instruction(_request(cancellable=True)))
        await asyncio.wait_for(service.started.wait(), timeout=5)
        run.cancel()
        with pytest.raises(asyncio.CancelledError):
            await run


async def test_an_unstoppable_run_watches_nothing(
    stop_signal: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    watch = MagicMock(side_effect=AssertionError("a routine arms no watch"))
    monkeypatch.setattr(out_of_turn_run, "StopWatch", watch)
    stop_signal.requested = True

    with patch("src.domains.agents.api.service.AgentService", return_value=_Service()):
        result = await stream_instruction(_request())

    assert result.outcome is RunOutcome.SUCCESS
    watch.assert_not_called()
