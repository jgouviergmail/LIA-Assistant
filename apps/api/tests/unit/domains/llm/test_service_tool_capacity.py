"""How many tools a model takes is written where LIA can use it, and cleared on intent (ADR-404).

Deferred tool loading means something only for a tool-calling model of a provider LIA
has a mechanism for: anywhere else the column would be inert, a capability the screen
shows and nothing reads. The rule is judged on the MERGED row, as the audio pair is.
The eager ceiling travels like every nullable capability: a null cannot cross the
change-set (``exclude_none``), so clearing it is an intent of its own.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.llm.schemas import ModelPriceCreate, ModelPriceUpdate
from src.domains.llm.service import DeferredToolsUnsupportedError, LLMModelService

pytestmark = pytest.mark.unit

_BASE: dict[str, Any] = {
    "kind": "chat",
    "max_input_tokens": 1000,
    "max_output_tokens": 200,
    "supports_tools": True,
    "supports_structured_output": True,
    "supports_strict_mode": False,
    "supports_streaming": True,
    "supports_vision": False,
    "supports_temperature": True,
    "supports_top_p": True,
    "supports_frequency_penalty": True,
    "supports_presence_penalty": True,
    "is_reasoning_model": False,
    "input_unit_price": Decimal("1.0"),
    "cached_input_unit_price": None,
    "output_unit_price": Decimal("3.0"),
}


def _create(model_name: str, provider: str, **overrides: Any) -> ModelPriceCreate:
    return ModelPriceCreate(provider=provider, model_name=model_name, **{**_BASE, **overrides})


async def test_a_model_of_a_provider_with_a_mechanism_declares_deferred_loading(
    async_session: AsyncSession,
) -> None:
    model, _ = await LLMModelService(async_session).create(
        _create("cap-openai", "openai", supports_deferred_tools=True, max_tools=128)
    )

    assert (model.supports_deferred_tools, model.max_tools) == (True, 128)


async def test_a_new_model_takes_no_deferral_and_no_ceiling_unless_told(
    async_session: AsyncSession,
) -> None:
    model, _ = await LLMModelService(async_session).create(_create("cap-plain", "deepseek"))

    assert (model.supports_deferred_tools, model.max_tools) == (False, None)


@pytest.mark.parametrize("provider", ["gemini", "deepseek", "qwen", "ollama"])
async def test_deferred_loading_is_refused_for_a_provider_without_a_mechanism(
    async_session: AsyncSession, provider: str
) -> None:
    with pytest.raises(DeferredToolsUnsupportedError, match="no deferred tool loading"):
        await LLMModelService(async_session).create(
            _create(f"cap-{provider}", provider, supports_deferred_tools=True)
        )


async def test_deferred_loading_is_refused_on_a_model_that_calls_no_tool(
    async_session: AsyncSession,
) -> None:
    with pytest.raises(DeferredToolsUnsupportedError, match="tool-calling"):
        await LLMModelService(async_session).create(
            _create("cap-no-tools", "anthropic", supports_tools=False, supports_deferred_tools=True)
        )


async def test_the_rule_reads_the_merged_row_on_update(async_session: AsyncSession) -> None:
    service = LLMModelService(async_session)
    await service.create(_create("cap-merge", "anthropic", supports_deferred_tools=True))
    await async_session.commit()

    # Turning tool calling off under a deferral the row already declares.
    with pytest.raises(DeferredToolsUnsupportedError, match="tool-calling"):
        await service.update("cap-merge", ModelPriceUpdate(supports_tools=False))


async def test_a_deferral_declared_on_update_for_a_provider_without_one_is_refused(
    async_session: AsyncSession,
) -> None:
    service = LLMModelService(async_session)
    await service.create(_create("cap-gemini", "gemini"))
    await async_session.commit()

    with pytest.raises(DeferredToolsUnsupportedError):
        await service.update("cap-gemini", ModelPriceUpdate(supports_deferred_tools=True))


async def test_the_ceiling_is_set_then_cleared_on_intent(async_session: AsyncSession) -> None:
    service = LLMModelService(async_session)
    await service.create(_create("cap-ceiling", "openai"))
    await async_session.commit()

    model, _ = await service.update("cap-ceiling", ModelPriceUpdate(max_tools=128))
    assert model.max_tools == 128
    # A plain null cannot reach the row: the change-set drops it.
    model, _ = await service.update("cap-ceiling", ModelPriceUpdate(max_tools=None))
    assert model.max_tools == 128
    model, _ = await service.update("cap-ceiling", ModelPriceUpdate(clear_max_tools=True))
    assert model.max_tools is None


def test_clearing_and_setting_the_ceiling_at_once_is_refused() -> None:
    with pytest.raises(ValidationError, match="clear_max_tools"):
        ModelPriceUpdate(clear_max_tools=True, max_tools=64)


@pytest.mark.parametrize("ceiling", [0, -1])
def test_a_ceiling_is_a_positive_count(ceiling: int) -> None:
    with pytest.raises(ValidationError):
        ModelPriceUpdate(max_tools=ceiling)
