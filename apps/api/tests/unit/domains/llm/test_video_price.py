"""A live model's image rate through the schemas and the service (ADR-299 amendment 2026-12-04).

A camera's frames are counted in tokens and billed at a rate of their own. The rate
is persisted with the tariff, inherited by a later version unless the update carries
or clears it, and never stands beside a unit that counts no token — judged on the
payload by the schema and on the MERGED state by the service, the audio pair's own
doctrine.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.llm.schemas import ModelPriceCreate, ModelPriceUpdate
from src.domains.llm.service import LLMModelService, VideoRateMergeError

pytestmark = pytest.mark.unit

_CREATE_FIELDS: dict[str, Any] = {
    "provider": "gemini",
    "kind": "realtime",
    "max_input_tokens": 8192,
    "max_output_tokens": 4096,
    "supports_tools": True,
    "supports_structured_output": False,
    "supports_strict_mode": False,
    "supports_streaming": True,
    "supports_vision": False,
    "supports_temperature": False,
    "supports_top_p": False,
    "supports_frequency_penalty": False,
    "supports_presence_penalty": False,
    "is_reasoning_model": False,
    "input_unit_price": Decimal("0.75"),
    "cached_input_unit_price": None,
    "output_unit_price": Decimal("4.5"),
}


def _create(model_name: str, **overrides: Any) -> ModelPriceCreate:
    return ModelPriceCreate(model_name=model_name, **{**_CREATE_FIELDS, **overrides})


async def _seeing(service: LLMModelService, name: str) -> LLMModelService:
    await service.create(_create(name, video_input_unit_price=Decimal("1")))
    return service


class TestThePayload:
    def test_a_rate_beside_a_unit_that_counts_no_token_is_refused_at_creation(self) -> None:
        with pytest.raises(ValidationError, match="video_input_unit_price"):
            _create(
                "minute-billed",
                pricing_unit="per_audio_minute",
                video_input_unit_price=Decimal("1"),
            )

    def test_an_update_cannot_both_clear_and_set_the_rate(self) -> None:
        with pytest.raises(ValidationError, match="mutually exclusive"):
            ModelPriceUpdate(video_input_unit_price=Decimal("1"), clear_video_price=True)

    def test_an_update_carrying_a_minute_unit_and_a_rate_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="video_input_unit_price"):
            ModelPriceUpdate(pricing_unit="per_audio_minute", video_input_unit_price=Decimal("1"))


async def test_create_persists_the_rate(async_session: AsyncSession) -> None:
    _, pricing = await LLMModelService(async_session).create(
        _create("live-sees", video_input_unit_price=Decimal("1"))
    )
    assert pricing.video_input_unit_price == Decimal("1")


async def test_a_text_price_bump_inherits_the_rate(async_session: AsyncSession) -> None:
    service = await _seeing(LLMModelService(async_session), "live-inherit-video")
    _, updated = await service.update(
        "live-inherit-video", ModelPriceUpdate(input_unit_price=Decimal("1"))
    )
    assert updated is not None
    assert updated.video_input_unit_price == Decimal("1")


async def test_clearing_is_a_new_version_without_the_rate(async_session: AsyncSession) -> None:
    service = await _seeing(LLMModelService(async_session), "live-clear-video")
    _, updated = await service.update("live-clear-video", ModelPriceUpdate(clear_video_price=True))
    # The intent carries no value: it still writes a version, which holds no rate.
    assert updated is not None
    assert updated.video_input_unit_price is None


async def test_a_unit_switched_under_an_inherited_rate_is_refused_merged(
    async_session: AsyncSession,
) -> None:
    service = await _seeing(LLMModelService(async_session), "live-switch-video")
    with pytest.raises(VideoRateMergeError, match="clear_video_price"):
        await service.update("live-switch-video", ModelPriceUpdate(pricing_unit="per_audio_minute"))
    # Cleared in the same update, the switch is accepted.
    _, updated = await service.update(
        "live-switch-video",
        ModelPriceUpdate(pricing_unit="per_audio_minute", clear_video_price=True),
    )
    assert updated is not None
    assert (updated.pricing_unit.value, updated.video_input_unit_price) == (
        "per_audio_minute",
        None,
    )
