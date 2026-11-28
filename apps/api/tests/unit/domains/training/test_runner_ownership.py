"""HTTP disconnect and repeated cancellation cannot abandon a provider's finalizer."""

import asyncio
from uuid import uuid4

import pytest
from starlette.requests import Request
from starlette.types import Message

from src.core.config import settings
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.training import runner
from src.domains.training.executions import Producer
from src.domains.training.types import TrainingFeature

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("boundary", ["disconnect", "cancel"])
async def test_http_owner_waits_for_the_same_producer_under_repeated_cancellation(
    monkeypatch: pytest.MonkeyPatch, boundary: str
) -> None:
    started, cancelled, release, joined = (asyncio.Event() for _ in range(4))
    messages: asyncio.Queue[Message] = asyncio.Queue()

    async def producer(
        reservation: Producer,
        purpose: str,
        language: str,
        snapshot: LLMAgentConfig,
        entered: asyncio.Event,
    ) -> None:
        entered.set()
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
            await release.wait()
            joined.set()

    monkeypatch.setattr(runner, "_run", producer)
    request = Request({"type": "http", "method": "POST", "path": "/training"}, messages.get)
    reservation = Producer(
        uuid4(), uuid4(), uuid4(), uuid4(), "training_inert", TrainingFeature.THEATRE
    )
    owner = asyncio.create_task(
        runner.serve(
            reservation, "actor", "en", get_llm_config_for_agent(settings, "theatre_actor"), request
        )
    )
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
