"""The « every live tariff states its camera rate » migration, executed on a real PostgreSQL.

The statements are module constants, so this test runs the SAME SQL the upgrade runs:
on tariffs that state no camera rate, on one an administrator already priced, on one
moved to another unit, twice in a row, and through a downgrade.
"""

from __future__ import annotations

import importlib.util
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest
from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.llm.models import LLMModel, LLMModelPricing, LLMProviderEnum, PricingUnitEnum
from tests.helpers.llm_helpers import create_llm_pricing_async

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "2026_12_18_2310-d2e10cbe3dd4_every_live_tariff_states_its_camera_rate.py"
)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "every_live_tariff_states_its_camera_rate", _MIGRATION
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


async def _price(session: AsyncSession, name: str, unit: str) -> None:
    """An active tariff with no camera rate, in ``unit``."""
    await create_llm_pricing_async(
        session,
        model_name=name,
        input_price=Decimal("0.05"),
        output_price=Decimal("0"),
        cached_input_price=None,
        provider=LLMProviderEnum.openai,
        is_active=True,
    )
    await session.execute(
        update(LLMModelPricing)
        .where(
            LLMModelPricing.model_id
            == select(LLMModel.id).where(LLMModel.model_name == name).scalar_subquery()
        )
        .values(pricing_unit=PricingUnitEnum(unit))
    )


async def _upgrade(session: AsyncSession) -> int:
    written = 0
    for name, camera in MIGRATION.CAMERA_RATES.items():
        result = await session.execute(
            MIGRATION.SET_CAMERA_RATE, MIGRATION.rate_params(name, camera)
        )
        assert isinstance(result, CursorResult)
        written += result.rowcount
    await session.commit()
    return written


async def _camera(session: AsyncSession, name: str) -> Decimal | None:
    return await session.scalar(
        select(LLMModelPricing.video_input_unit_price)
        .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
        .where(LLMModel.model_name == name, LLMModelPricing.is_active)
    )


@pytest.mark.asyncio
async def test_every_live_tariff_gets_its_camera_rate_once_and_nothing_typed_moves(
    async_session: AsyncSession,
) -> None:
    for name, camera in MIGRATION.CAMERA_RATES.items():
        await _price(async_session, name, camera.unit)
    # An administrator already priced one camera; another tariff moved to another unit.
    await async_session.execute(
        update(LLMModelPricing)
        .where(
            LLMModelPricing.model_id
            == select(LLMModel.id)
            .where(LLMModel.model_name == "gpt-realtime-1.5")
            .scalar_subquery()
        )
        .values(video_input_unit_price=Decimal("4"))
    )
    await async_session.execute(
        update(LLMModelPricing)
        .where(
            LLMModelPricing.model_id
            == select(LLMModel.id).where(LLMModel.model_name == "realtime-1-mini").scalar_subquery()
        )
        .values(pricing_unit=PricingUnitEnum.per_audio_minute)
    )
    await async_session.commit()

    assert await _upgrade(async_session) == 3
    assert await _camera(async_session, "gpt-live-1") == Decimal("0")
    assert await _camera(async_session, "gpt-live-1.1") == Decimal("0")
    assert await _camera(async_session, "gemini-live-duplex-1") == Decimal("0.015")
    # The administrator's price stands; a rate read per hour is never written per minute.
    assert await _camera(async_session, "gpt-realtime-1.5") == Decimal("4")
    assert await _camera(async_session, "realtime-1-mini") is None

    # A second run changes nothing.
    assert await _upgrade(async_session) == 0

    # The downgrade takes back exactly what was written, never a rate typed since.
    await async_session.execute(
        update(LLMModelPricing)
        .where(
            LLMModelPricing.model_id
            == select(LLMModel.id).where(LLMModel.model_name == "gpt-live-1.1").scalar_subquery()
        )
        .values(video_input_unit_price=Decimal("0.01"))
    )
    for name, camera in MIGRATION.CAMERA_RATES.items():
        await async_session.execute(
            MIGRATION.CLEAR_CAMERA_RATE, MIGRATION.rate_params(name, camera)
        )
    await async_session.commit()
    assert await _camera(async_session, "gpt-live-1") is None
    assert await _camera(async_session, "gemini-live-duplex-1") is None
    assert await _camera(async_session, "gpt-live-1.1") == Decimal("0.01")
    assert await _camera(async_session, "gpt-realtime-1.5") == Decimal("4")
