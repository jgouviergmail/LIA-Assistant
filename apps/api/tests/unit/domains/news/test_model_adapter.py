"""The real native structured door and SDK use one wire request and preserve paid refusals."""

import asyncio
import json
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from langchain_openai import ChatOpenAI
from openai import AsyncOpenAI
from pydantic import SecretStr

from src.core.config import settings
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.news.ai.planning import plan_assist
from src.domains.news.job_state import NewsCallPermit
from src.domains.news.retries import (
    NewsCallCancelledBeforeStart,
    NewsCallNotSent,
    NewsProviderBackpressure,
)
from src.domains.news.translation.planning import plan_translation
from src.infrastructure.scheduler import news_model
from src.infrastructure.web_content.html import NewsBlock
from tests.unit.domains.news.test_ai_planning import snapshot

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("assistance", [False, True])
@pytest.mark.parametrize(
    "mode",
    [
        "valid",
        "missing",
        "truncated",
        "refused",
        "timeout",
        "rate_limit",
        "server_refusal",
        "usage_missing",
    ],
)
async def test_real_native_door_never_resends_and_does_not_drop_known_usage(
    mode: str,
    assistance: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slot = "news_article" if assistance else "news_translation"
    config = get_llm_config_for_agent(settings, slot)
    unit = plan_translation(
        (NewsBlock("x", "paragraph", "The budget is 125 euros in 2026."),),
        language="fr",
        config=config,
        context_tokens=config.max_tokens + 16_000,
    ).units[0]
    assert unit.translation is not None
    output = {
        "language": "fr",
        "blocks": [
            {"id": unit.translation.spans[0].id, "text": "Le budget est de 125 euros en 2026."}
        ],
    }
    if mode == "missing":
        output["blocks"] = []
    if assistance:
        unit = plan_assist(snapshot(), config=config, context_tokens=100_000).units[0]
        output = {
            "language": "fr",
            "absent": False,
            "groups": [],
            "matches": [],
            "points": [
                {
                    "kind": "reported",
                    "text": "Le texte décrit une observation locale.",
                    "quotes": [
                        {
                            "article": 1,
                            "block": "body",
                            "quote": (
                                "citation inventée"
                                if mode == "missing"
                                else "Le littoral est observé depuis douze ans."
                            ),
                        }
                    ],
                }
            ],
        }
    wire: list[httpx.Request] = []

    async def transport(request: httpx.Request) -> httpx.Response:
        wire.append(request)
        if mode == "timeout":
            raise httpx.ReadTimeout("synthetic lost answer", request=request)
        if mode == "refused":
            return httpx.Response(
                400, json={"error": {"message": "fixture", "type": "invalid_request_error"}}
            )
        if mode in {"rate_limit", "server_refusal"}:
            return httpx.Response(
                429 if mode == "rate_limit" else 503,
                headers={"Retry-After": "120", "x-should-retry": "false"},
                json={"error": {"message": "fixture", "type": "rate_limit_error"}},
            )
        return httpx.Response(
            200,
            json={
                "id": "fixture",
                "object": "chat.completion",
                "created": 1,
                "model": config.model,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "length" if mode == "truncated" else "stop",
                        "message": {
                            "role": "assistant",
                            "content": "{" if mode == "truncated" else json.dumps(output),
                        },
                    }
                ],
                "usage": (
                    None
                    if mode == "usage_missing"
                    else {"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140}
                ),
            },
        )

    guard = AsyncMock()
    monkeypatch.setattr("src.domains.shared.consultation_sink._collector_factory", None)
    monkeypatch.setattr("src.infrastructure.llm.structured_output.enforce_usage_limit", guard)
    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        sdk = AsyncOpenAI(api_key="fixture", http_client=http, max_retries=4)
        llm = ChatOpenAI(
            model=config.model,
            api_key=SecretStr("fixture"),
            root_async_client=sdk,
            async_client=sdk.chat.completions,
            max_retries=4,
        )
        monkeypatch.setattr(news_model, "get_llm", lambda *args, **kwargs: llm)
        permit = NewsCallPermit(uuid4(), uuid4(), uuid4(), 0, Decimal("1"))
        if mode == "rate_limit":
            with pytest.raises(NewsProviderBackpressure) as caught:
                await news_model.invoke_news_model(permit, unit, config)
            assert caught.value.retry_after == "120"
        elif mode in {"server_refusal", "usage_missing"}:
            with pytest.raises(Exception) as caught_unknown:
                await news_model.invoke_news_model(permit, unit, config)
            assert not isinstance(caught_unknown.value, NewsCallNotSent)
        elif mode == "refused":
            with pytest.raises(NewsCallNotSent):
                await news_model.invoke_news_model(permit, unit, config)
        elif mode == "timeout":
            with pytest.raises(Exception):
                await news_model.invoke_news_model(permit, unit, config)
        else:
            result = await news_model.invoke_news_model(permit, unit, config)
            assert (result.result is not None) == (mode == "valid")
            assert len(result.usage.nodes) == 1
            assert result.usage.nodes[0].prompt_tokens == 100
            assert result.usage.nodes[0].completion_tokens == 40
            assert result.usage.user_id == permit.user_id
            assert result.usage.run_id == f"news:{permit.job_id}"
        assert len(wire) == 1
        assert guard.call_args.args[0] == permit.user_id


async def test_a_run_stopped_before_its_call_started_is_not_a_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancellation that lands in the preflight is proof that nothing left, never a verdict.

    Filed as a local refusal it failed the job for good and the run went on as if nobody had
    stopped it: the adapter names it, so the runner can queue the work again and stay cancelled.
    """
    config = get_llm_config_for_agent(settings, "news_translation")
    unit = plan_translation(
        (NewsBlock("x", "paragraph", "The budget is 125 euros in 2026."),),
        language="fr",
        config=config,
        context_tokens=config.max_tokens + 16_000,
    ).units[0]
    wire: list[httpx.Request] = []
    in_preflight = asyncio.Event()

    async def transport(request: httpx.Request) -> httpx.Response:
        wire.append(request)
        return httpx.Response(500)

    async def preflight(*_args: object, **_kwargs: object) -> None:
        in_preflight.set()
        await asyncio.Event().wait()  # the account's allowance is being read when the stop lands

    monkeypatch.setattr("src.domains.shared.consultation_sink._collector_factory", None)
    monkeypatch.setattr("src.infrastructure.llm.structured_output.enforce_usage_limit", preflight)
    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        sdk = AsyncOpenAI(api_key="fixture", http_client=http, max_retries=4)
        llm = ChatOpenAI(
            model=config.model,
            api_key=SecretStr("fixture"),
            root_async_client=sdk,
            async_client=sdk.chat.completions,
            max_retries=4,
        )
        monkeypatch.setattr(news_model, "get_llm", lambda *args, **kwargs: llm)
        permit = NewsCallPermit(uuid4(), uuid4(), uuid4(), 0, Decimal("1"))
        call = asyncio.create_task(news_model.invoke_news_model(permit, unit, config))
        await asyncio.wait_for(in_preflight.wait(), timeout=10)
        call.cancel()
        (outcome,) = await asyncio.gather(call, return_exceptions=True)

    assert wire == []
    assert isinstance(outcome, NewsCallNotSent)  # nothing left: the reservation may be released
    assert str(outcome) != "news_local_preflight_refused"  # nothing refused it either
    assert isinstance(outcome, NewsCallCancelledBeforeStart)
    assert isinstance(outcome.__cause__, asyncio.CancelledError)
