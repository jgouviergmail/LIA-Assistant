"""Exercise the real native provider wire with inert HTTP responses, never a model mock."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from langchain_openai import ChatOpenAI
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI
from pydantic import SecretStr, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.chat.service import TrackingContext
from src.domains.focus import coach
from src.domains.focus.attempts import AttemptReservation, CoachDispatch, FocusAttempts
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from tests.helpers.focus_wire import lost_answer_wire

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("disconnect", [True, False])
async def test_actual_socket_loss_or_timeout_never_resends_an_unknown_generation(
    authority: AttemptReservation, monkeypatch: pytest.MonkeyPatch, disconnect: bool
) -> None:
    """The actual SDK and TCP transport must send one request despite configured retries."""
    async with lost_answer_wire(disconnect=disconnect) as wire:
        async with httpx.AsyncClient(trust_env=False) as client:
            model = ChatOpenAI(
                model="gpt-4.1-mini",
                api_key="inert",
                base_url=wire.url,
                http_async_client=client,
                timeout=0.2,
                max_retries=4,
            )
            monkeypatch.setattr(coach, "get_llm", lambda *args, **kwargs: model)
            tracker = TrackingContext(
                authority.run_id, authority.owner, authority.run_id, None, auto_commit=False
            )
            facts = coach.InvocationFacts()
            try:
                with pytest.raises(APIConnectionError if disconnect else APITimeoutError):
                    await coach.invoke_coach(
                        authority, tracker, facts, "en", user_id=authority.owner
                    )
                assert wire.entered.is_set() and len(wire.requests) == 1
                assert facts.dispatched and not facts.usage_known
                assert len(tracker._node_records) == 1
                failure = tracker._node_records[0]
                assert failure.status == "error"
                assert failure.failure_kind == ("api_error" if disconnect else "timeout")
                assert failure.prompt_tokens == failure.completion_tokens == 0
                assert model.max_retries == 4
            finally:
                TrackingContext.cleanup_run_records(authority.run_id)


@pytest.fixture
def authority(monkeypatch: pytest.MonkeyPatch) -> AttemptReservation:
    """SQL authority has its own real-database tests; this fixture owns no connection."""
    owner = uuid4()
    reservation = AttemptReservation(uuid4(), owner, uuid4(), str(uuid4()))
    dispatch = CoachDispatch(
        reservation, "prepare", "Fictional private words", None, datetime.now(UTC)
    )

    @asynccontextmanager
    async def detached_db() -> AsyncIterator[AsyncSession]:
        async with AsyncSession() as db:
            yield db

    monkeypatch.setattr(coach, "get_db_context", detached_db)
    monkeypatch.setattr(FocusAttempts, "claim_dispatch", AsyncMock(return_value=dispatch))
    monkeypatch.setattr(coach, "enforce_usage_limit", AsyncMock())
    config = get_llm_config_for_agent(settings, "focus_coach").model_copy(
        update={"model": "gpt-4.1-mini", "context_window": 128000}
    )
    monkeypatch.setattr(coach, "get_llm_config_for_agent", lambda *args: config)
    monkeypatch.setattr(
        coach,
        "capture_pricing_snapshot",
        lambda: PricingCacheData({"gpt-4.1-mini": CachedModelPrice(0, 0, 0)}, 1, 1),
    )
    return reservation


@pytest.mark.parametrize(
    "result", ["success", "malformed", "truncated", "declined", "tool", "refused"]
)
async def test_native_wire_is_sent_once_and_received_usage_survives_invalid_answer(
    authority: AttemptReservation, monkeypatch: pytest.MonkeyPatch, result: str
) -> None:
    requests: list[httpx.Request] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if result == "refused":
            return httpx.Response(503, json={"error": {"message": "inert", "type": "server_error"}})
        message: dict[str, object] = {
            "role": "assistant",
            "content": json.dumps(
                {"suggestion": "Choose one small step", "next_step": "Read the fictional note"}
            ),
        }
        if result == "malformed":
            message["content"] = "not JSON"
        if result == "tool":
            message["tool_calls"] = [
                {
                    "id": "call_inert",
                    "type": "function",
                    "function": {"name": "invented_tool", "arguments": "{}"},
                }
            ]
        return httpx.Response(
            200,
            json={
                "id": "inert",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-4.1-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": message,
                        "finish_reason": {
                            "truncated": "length",
                            "declined": "content_filter",
                        }.get(result, "stop"),
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 7, "total_tokens": 17},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        transport = AsyncOpenAI(api_key="inert", http_client=http, max_retries=4)
        model = ChatOpenAI(
            model="gpt-4.1-mini",
            api_key=SecretStr("inert"),
            root_async_client=transport,
            async_client=transport.chat.completions,
            max_retries=4,
        )
        monkeypatch.setattr(coach, "get_llm", lambda *args, **kwargs: model)
        tracker = TrackingContext(
            authority.run_id, authority.owner, authority.run_id, None, auto_commit=False
        )
        facts = coach.InvocationFacts()
        try:
            if result == "success":
                answer = await coach.invoke_coach(
                    authority, tracker, facts, "en", user_id=authority.owner
                )
                assert answer.next_step == "Read the fictional note"
            else:
                with pytest.raises((APIStatusError, ValueError, ValidationError)):
                    await coach.invoke_coach(
                        authority, tracker, facts, "en", user_id=authority.owner
                    )
            assert len(requests) == 1
            payload = json.loads(requests[0].content)
            assert "tools" not in payload and "response_format" not in payload
            assert facts.dispatched
            assert facts.usage_known is (result != "refused")
            if facts.usage_known:
                assert tracker.pending_families()["llm"] == 1
                assert tracker.get_summary()["cost_eur"] == 0  # Declared zero is known.
            assert model.max_retries == 4
        finally:
            TrackingContext.cleanup_run_records(authority.run_id)


async def test_missing_price_refuses_before_dispatch(
    authority: AttemptReservation, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(coach, "capture_pricing_snapshot", lambda: PricingCacheData({}, 1, 1))
    tracker = TrackingContext(
        authority.run_id, authority.owner, authority.run_id, None, auto_commit=False
    )
    facts = coach.InvocationFacts()
    try:
        with pytest.raises(ValueError, match="pricing_unavailable"):
            await coach.invoke_coach(authority, tracker, facts, "en", user_id=authority.owner)
        assert not facts.dispatched and not tracker._node_records
    finally:
        TrackingContext.cleanup_run_records(authority.run_id)
