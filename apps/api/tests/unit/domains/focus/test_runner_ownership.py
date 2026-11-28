"""Cancellation never abandons the work which still owns paid capacity."""

import asyncio
from uuid import uuid4

import pytest
from starlette.requests import Request
from starlette.types import Message

from src.core.llm_agent_config import LLMAgentConfig
from src.domains.focus import runner
from src.domains.focus.attempts import AttemptReservation
from src.domains.focus.coach_config import coach_config
from src.domains.focus.runner import _join_finalizer

pytestmark = pytest.mark.unit


async def test_repeated_cancellation_keeps_finalizer_owned_until_it_has_joined() -> None:
    entered, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def finalize() -> None:
        entered.set()
        await release.wait()
        finished.set()

    finalizer = asyncio.create_task(finalize())
    owner = asyncio.create_task(_join_finalizer(finalizer))
    try:
        await entered.wait()
        for _ in range(3):
            owner.cancel()
            await asyncio.sleep(0)
            assert not owner.done() and not finalizer.done()
        release.set()
        # The cancellation is the owner's own: delivered once the finalizer has joined.
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(owner, timeout=1)
        assert finished.is_set() and finalizer.done()
    finally:
        release.set()
        await asyncio.gather(owner, finalizer, return_exceptions=True)


async def test_failed_finalizer_is_not_reported_as_joined_success() -> None:
    async def fail() -> None:
        raise RuntimeError("inert closure failure")

    with pytest.raises(RuntimeError, match="closure failure"):
        await _join_finalizer(asyncio.create_task(fail()))


@pytest.mark.parametrize("boundary", ["disconnect", "cancel"])
async def test_request_owns_provider_join_even_after_repeated_transport_cancellation(
    monkeypatch: pytest.MonkeyPatch, boundary: str
) -> None:
    started, cancelled, release, joined = (asyncio.Event() for _ in range(4))
    messages: asyncio.Queue[Message] = asyncio.Queue()

    async def producer(
        reservation: AttemptReservation, language: str, snapshot: LLMAgentConfig
    ) -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
            await release.wait()
            joined.set()

    monkeypatch.setattr(runner, "_run", producer)
    request = Request({"type": "http", "method": "POST", "path": "/focus"}, messages.get)
    reservation = AttemptReservation(uuid4(), uuid4(), uuid4(), "focus_inert")
    owner = asyncio.create_task(runner.serve_coach(reservation, "en", coach_config(), request))
    try:
        await started.wait()
        if boundary == "disconnect":
            await messages.put({"type": "http.disconnect"})
        else:
            owner.cancel()
        await cancelled.wait()
        owner.cancel()
        await asyncio.sleep(0)
        assert not owner.done() and not joined.is_set()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await owner
        assert joined.is_set() and not runner._producers
    finally:
        release.set()
        owner.cancel()
        await asyncio.gather(owner, return_exceptions=True)


async def test_a_cancellation_during_the_join_is_delivered_once_the_finalizer_is_done() -> None:
    """The finalizer is never abandoned, and the cancelled task does not carry on after it."""
    release = asyncio.Event()
    finished: list[bool] = []

    async def finalizer() -> None:
        await release.wait()
        finished.append(True)

    owned = asyncio.create_task(finalizer())
    joining = asyncio.create_task(_join_finalizer(owned))
    await asyncio.sleep(0)
    joining.cancel()
    await asyncio.sleep(0)
    assert not joining.done(), "the join must keep owning the finalizer"
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await joining
    assert finished == [True]
