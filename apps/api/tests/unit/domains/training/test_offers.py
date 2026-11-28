"""A written offer inspects native configuration but never sends a paid request."""

from unittest.mock import Mock

import httpx
import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_openai import ChatOpenAI
from openai import AsyncOpenAI
from pydantic import SecretStr

from src.core.config import settings
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.training import invoke
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData

pytestmark = pytest.mark.unit


async def test_credentials_and_pricing_refuse_before_provider_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Neither a missing key nor an absent tariff is an available/free offering."""
    config = get_llm_config_for_agent(settings, "theatre_actor")
    factory = Mock(side_effect=AssertionError("No provider construction"))
    monkeypatch.setattr(invoke, "get_llm", factory)
    monkeypatch.setattr(invoke, "configured_api_key", lambda provider: None)
    assert (
        await invoke.configuration_refusal("theatre_actor", config)
        == "training_configuration_unavailable"
    )
    monkeypatch.setattr(invoke, "configured_api_key", lambda provider: "inert")
    monkeypatch.setattr(invoke, "capture_pricing_snapshot", lambda: PricingCacheData({}, 1, 1))
    assert (
        await invoke.configuration_refusal("theatre_actor", config)
        == "training_pricing_unavailable"
    )
    factory.assert_not_called()


async def test_native_adapter_is_borrowed_without_sending_and_an_unbounded_adapter_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The exact execution adapter is inspected; availability cannot mutate its retry policy."""
    config = get_llm_config_for_agent(settings, "theatre_actor")
    monkeypatch.setattr(invoke, "configured_api_key", lambda provider: "inert")
    monkeypatch.setattr(
        invoke,
        "capture_pricing_snapshot",
        lambda: PricingCacheData({config.model: CachedModelPrice(0, 0, 0)}, 1, 1),
    )
    requests: list[httpx.Request] = []

    async def receive(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        raise AssertionError("Configuration reads never send a request")

    async with httpx.AsyncClient(transport=httpx.MockTransport(receive)) as http:
        transport = AsyncOpenAI(api_key="inert", http_client=http, max_retries=4)
        model = ChatOpenAI(
            model=config.model,
            api_key=SecretStr("inert"),
            root_async_client=transport,
            async_client=transport.chat.completions,
            max_retries=4,
        )
        monkeypatch.setattr(invoke, "get_llm", lambda *args, **kwargs: model)
        assert await invoke.configuration_refusal("theatre_actor", config) is None
        assert transport.max_retries == model.max_retries == 4
        assert not http.is_closed and requests == []
    monkeypatch.setattr(
        invoke, "get_llm", lambda *args, **kwargs: FakeListChatModel(responses=["Never called"])
    )
    assert (
        await invoke.configuration_refusal("theatre_actor", config)
        == "training_configuration_unavailable"
    )
