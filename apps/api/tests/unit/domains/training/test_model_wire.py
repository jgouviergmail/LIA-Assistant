"""Exercise the actual native SDK with inert HTTP; no tools, retry or fiction leakage."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
import structlog
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import UsageLimitExceededError
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.prompt_layout import split_at_marker
from src.core.token_budget import count_external_tokens
from src.domains.chat.service import TrackingContext
from src.domains.training import invoke as model_door
from src.domains.training.errors import InvocationRefused
from src.domains.training.evidence import ActorReply
from src.domains.training.executions import Dispatch, Producer, TrainingExecutions
from src.domains.training.history_window import prompt_tokens
from src.domains.training.schemas import AttemptContent, Preparation
from src.domains.training.types import TrainingFeature
from src.domains.usage_limits.schemas import UsageLimitStatus
from src.domains.usage_limits.service import UsageLimitCheckResult, UsageLimitService
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from src.infrastructure.llm.usage_guard import enforce_usage_limit
from tests.helpers.focus_wire import lost_answer_wire
from tests.helpers.training_calls import WRAPPER, read_by

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("instance", [False, True])
async def test_native_account_and_instance_ceilings_refuse_before_dispatch(
    authority: tuple[Producer, LLMAgentConfig], monkeypatch: pytest.MonkeyPatch, instance: bool
) -> None:
    producer, config = authority
    verdict = UsageLimitCheckResult(
        allowed=False,
        status=(
            UsageLimitStatus.BLOCKED_INSTANCE_BUDGET if instance else UsageLimitStatus.BLOCKED_LIMIT
        ),
        blocked_reason="inert exhausted limit",
        exceeded_limit="instance_daily_budget" if instance else "cycle_cost",
    )
    monkeypatch.setattr(model_door, "enforce_usage_limit", enforce_usage_limit)
    monkeypatch.setattr(UsageLimitService, "check_user_allowed", AsyncMock(return_value=verdict))
    factory = Mock(side_effect=AssertionError("No provider may be constructed"))
    monkeypatch.setattr(model_door, "get_llm", factory)
    tracker = TrackingContext(
        producer.run_id, producer.owner, producer.run_id, None, auto_commit=False
    )
    try:
        with pytest.raises(UsageLimitExceededError):
            await model_door.invoke(
                producer,
                tracker,
                model_door.InvocationFacts(),
                "en",
                "actor",
                config,
                user_id=producer.owner,
            )
        factory.assert_not_called()
        assert not tracker._node_records
    finally:
        TrackingContext.cleanup_run_records(producer.run_id)


@pytest.fixture
def authority(monkeypatch: pytest.MonkeyPatch) -> tuple[Producer, LLMAgentConfig]:
    """SQL fences are proven separately on PostgreSQL; this suite exercises provider transport."""
    monkeypatch.setenv("OPENAI_API_KEY", "inert-theatre-wire-key")
    producer = Producer(
        uuid4(), uuid4(), uuid4(), uuid4(), "training_inert_" + uuid4().hex, TrainingFeature.THEATRE
    )
    dispatch = Dispatch(
        producer,
        "actor",
        AttemptContent(
            preparation=Preparation(
                title="Practice", goal="Decline extra work", context="Explicit fictional context"
            )
        ),
    )

    @asynccontextmanager
    async def detached_db() -> AsyncIterator[AsyncSession]:
        async with AsyncSession() as db:
            yield db

    monkeypatch.setattr(model_door, "get_db_context", detached_db)
    monkeypatch.setattr(TrainingExecutions, "dispatch", AsyncMock(return_value=dispatch))
    monkeypatch.setattr(model_door, "enforce_usage_limit", AsyncMock())
    monkeypatch.setattr(
        model_door,
        "capture_pricing_snapshot",
        lambda: PricingCacheData({"gpt-4.1-mini": CachedModelPrice(0, 0, 0)}, 1, 1),
    )
    snapshot = get_llm_config_for_agent(settings, "theatre_actor").model_copy(deep=True)
    # The wire below is OpenAI's: the snapshot names that provider and its model whole,
    # whatever the slot's default runs (production's configuration since 2026-12-05).
    snapshot.provider, snapshot.model = "openai", "gpt-4.1-mini"
    snapshot.context_window, snapshot.reasoning_effort = 128000, None
    return producer, snapshot


async def test_a_scene_the_window_cannot_hold_with_its_last_exchange_is_refused_unsent(
    authority: tuple[Producer, LLMAgentConfig], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Leaving turns out cannot shrink the scene: when it outgrows the window alone, the call
    # is refused before anything is sent, and nothing is said to have been left out.
    producer, config = authority
    config.context_window = config.max_tokens + 100
    requests: list[httpx.Request] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        transport = AsyncOpenAI(api_key="inert", http_client=http, max_retries=0)
        model = ChatOpenAI(
            model="gpt-4.1-mini",
            api_key=SecretStr("inert"),
            root_async_client=transport,
            async_client=transport.chat.completions,
            max_retries=0,
        )
        monkeypatch.setattr(model_door, "get_llm", lambda *args, **kwargs: model)
        tracker = TrackingContext(
            producer.run_id, producer.owner, producer.run_id, None, auto_commit=False
        )
        facts = model_door.InvocationFacts()
        try:
            with pytest.raises(InvocationRefused, match="training_context_limit"):
                await model_door.invoke(
                    producer, tracker, facts, "en", "actor", config, user_id=producer.owner
                )
            assert requests == []
            assert facts.omitted_turns == 0 and not facts.usage_known
        finally:
            TrackingContext.cleanup_run_records(producer.run_id)


@pytest.mark.parametrize("reported", [True, False])
async def test_a_sent_call_says_how_the_window_estimate_compared_with_the_provider_count(
    authority: tuple[Producer, LLMAgentConfig], monkeypatch: pytest.MonkeyPatch, reported: bool
) -> None:
    # The estimate's margin rests on one measurement: each call's counts are what recalibrate
    # it, cache reads included, and a count the provider did not report is no ratio (A13).
    producer, config = authority
    requests: list[httpx.Request] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        body: dict[str, object] = {
            "id": "inert",
            "object": "chat.completion",
            "created": 1,
            "model": "gpt-4.1-mini",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": '{"text":"Fine."}'},
                    "finish_reason": "stop",
                }
            ],
        }
        if reported:
            body["usage"] = {
                "prompt_tokens": 900,
                "completion_tokens": 7,
                "total_tokens": 907,
                "prompt_tokens_details": {"cached_tokens": 600},
            }
        return httpx.Response(200, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        transport = AsyncOpenAI(api_key="inert", http_client=http, max_retries=0)
        model = ChatOpenAI(
            model="gpt-4.1-mini",
            api_key=SecretStr("inert"),
            root_async_client=transport,
            async_client=transport.chat.completions,
            max_retries=0,
        )
        monkeypatch.setattr(model_door, "get_llm", lambda *args, **kwargs: model)
        tracker = TrackingContext(
            producer.run_id, producer.owner, producer.run_id, None, auto_commit=False
        )
        try:
            with structlog.testing.capture_logs() as logs:
                await model_door.invoke(
                    producer,
                    tracker,
                    model_door.InvocationFacts(),
                    "en",
                    "actor",
                    config,
                    user_id=producer.owner,
                )
        finally:
            TrackingContext.cleanup_run_records(producer.run_id)
    lines = [log for log in logs if log["event"] == "training_prompt_estimate"]
    if not reported:
        assert lines == []
        return
    system, human = (message["content"] for message in json.loads(requests[0].content)["messages"])
    reference = count_external_tokens(system) + count_external_tokens(human)
    assert lines == [
        {
            "event": "training_prompt_estimate",
            "log_level": "info",
            "call_kind": "actor",
            "reference_tokens": reference,
            "reserved_tokens": prompt_tokens([SystemMessage(system), HumanMessage(human)]),
            "provider_prompt_tokens": 900,
            "provider_to_reference_ratio": round(900 / reference, 3),
        }
    ]


@pytest.mark.parametrize(
    "result", ["success", "malformed", "truncated", "declined", "tool", "refused"]
)
async def test_native_provider_is_sent_once_and_received_usage_survives_refusal(
    authority: tuple[Producer, LLMAgentConfig], monkeypatch: pytest.MonkeyPatch, result: str
) -> None:
    producer, config = authority
    requests: list[httpx.Request] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if result == "refused":
            return httpx.Response(503, json={"error": {"message": "inert", "type": "server_error"}})
        message: dict[str, object] = {
            "role": "assistant",
            "content": '{"text":"What could you offer instead?"}',
        }
        if result == "malformed":
            message["content"] = "not JSON"
        if result == "tool":
            message["tool_calls"] = [
                {
                    "id": "inert_tool",
                    "type": "function",
                    "function": {"name": "imaginary_action", "arguments": "{}"},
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
        monkeypatch.setattr(model_door, "get_llm", lambda *args, **kwargs: model)
        tracker = TrackingContext(
            producer.run_id, producer.owner, producer.run_id, None, auto_commit=False
        )
        facts = model_door.InvocationFacts()
        try:
            if result == "success":
                answer = await model_door.invoke(
                    producer, tracker, facts, "en", "actor", config, user_id=producer.owner
                )
                assert (
                    isinstance(answer, ActorReply)
                    and answer.text == "What could you offer instead?"
                )
            else:
                with pytest.raises((APIStatusError, ValueError)):
                    await model_door.invoke(
                        producer, tracker, facts, "en", "actor", config, user_id=producer.owner
                    )
            assert len(requests) == 1 and model.max_retries == 4
            payload = json.loads(requests[0].content)
            assert "tools" not in payload and "response_format" not in payload
            assert len(payload["messages"]) == 2
            system, envelope = (message["content"] for message in payload["messages"])
            assert envelope.startswith(WRAPPER)
            # The scene closes the instructions, above the marker; the conversation follows.
            split = split_at_marker(system)
            assert split is not None and split.dynamic == ""
            assert set(read_by([system])) == {"language", "preparation", "source"}
            assert set(read_by([envelope])) == {"evidence"}
            assert facts.usage_known is (result != "refused")
            if facts.usage_known:
                assert tracker.pending_families()["llm"] == 1
                assert tracker.get_summary()["cost_eur"] == 0
        finally:
            TrackingContext.cleanup_run_records(producer.run_id)


@pytest.mark.parametrize("disconnect", [True, False])
async def test_actual_socket_loss_and_timeout_never_resend_unknown_work(
    authority: tuple[Producer, LLMAgentConfig], monkeypatch: pytest.MonkeyPatch, disconnect: bool
) -> None:
    producer, config = authority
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
            monkeypatch.setattr(model_door, "get_llm", lambda *args, **kwargs: model)
            tracker = TrackingContext(
                producer.run_id, producer.owner, producer.run_id, None, auto_commit=False
            )
            facts = model_door.InvocationFacts()
            try:
                with pytest.raises(APIConnectionError if disconnect else APITimeoutError):
                    await model_door.invoke(
                        producer, tracker, facts, "en", "actor", config, user_id=producer.owner
                    )
                assert wire.entered.is_set() and len(wire.requests) == 1
                assert not facts.usage_known
            finally:
                TrackingContext.cleanup_run_records(producer.run_id)
