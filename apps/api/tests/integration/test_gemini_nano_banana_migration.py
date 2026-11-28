"""The Nano Banana 2.1 migration, executed on a real PostgreSQL.

The statements are module constants, so this test runs the SAME SQL the upgrade
runs: on an instance that has never heard of the model, on one where an
administrator already priced it, twice in a row, and through a downgrade/upgrade
cycle — the image prices bind each parameter once, as asyncpg requires.
"""

from __future__ import annotations

import importlib.util
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.image_generation.models import ImageGenerationPricing
from src.domains.llm.models import LLMModel, LLMModelPricing, LLMProviderEnum
from tests.helpers.llm_helpers import create_llm_pricing_async

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "2026_11_18_0300-f2b8d4e6a1c9_seed_gemini_nano_banana.py"
)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_gemini_nano_banana", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()
MODEL = MIGRATION.MODEL


def _rowcount(result: object) -> int:
    assert isinstance(result, CursorResult)
    return int(result.rowcount)


async def _upgrade(session: AsyncSession) -> tuple[int, int, int]:
    """The upgrade's three steps, on the session's connection."""
    added = _rowcount(await session.execute(MIGRATION.INSERT_MODEL, MIGRATION.model_params()))
    priced = _rowcount(await session.execute(MIGRATION.INSERT_TARIFF, MIGRATION.tariff_params()))
    images = 0
    for size, price in MIGRATION.IMAGE_PRICES.items():
        images += _rowcount(
            await session.execute(
                MIGRATION.INSERT_IMAGE_PRICE, MIGRATION.image_price_params(size, price)
            )
        )
    await session.commit()
    return added, priced, images


async def _downgrade(session: AsyncSession) -> None:
    params = {"effective_from": MIGRATION.EFFECTIVE_FROM_AT}
    await session.execute(MIGRATION.RETIRE_TARIFF, {"model_name": MODEL, **params})
    await session.execute(MIGRATION.RETIRE_IMAGE_PRICES, {"model": MODEL, **params})
    await session.commit()


async def _active_tariff(session: AsyncSession) -> tuple[Decimal, Decimal | None, Decimal]:
    row = (
        await session.execute(
            select(
                LLMModelPricing.input_unit_price,
                LLMModelPricing.cached_input_unit_price,
                LLMModelPricing.output_unit_price,
            )
            .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
            .where(LLMModel.model_name == MODEL, LLMModelPricing.is_active)
        )
    ).one()
    return row[0], row[1], row[2]


async def _active_images(session: AsyncSession) -> dict[str, Decimal]:
    rows = await session.scalars(
        select(ImageGenerationPricing).where(
            ImageGenerationPricing.model == MODEL, ImageGenerationPricing.is_active
        )
    )
    return {row.size: row.cost_per_image_usd for row in rows}


async def _image_rows(session: AsyncSession) -> int:
    statement = (
        select(func.count())
        .select_from(ImageGenerationPricing)
        .where(ImageGenerationPricing.model == MODEL)
    )
    return int(await session.scalar(statement) or 0)


@pytest.mark.asyncio
async def test_an_upgraded_instance_gets_the_model_its_token_tariff_and_its_prices(
    async_session: AsyncSession,
) -> None:
    assert await _upgrade(async_session) == (1, 1, 9)

    model = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == MODEL))
    assert model is not None
    assert model.provider == LLMProviderEnum.gemini
    assert model.kind.value == "image" and model.is_active is True
    assert model.capability_provenance.value == "declared"
    assert await _active_tariff(async_session) == (Decimal("1.5"), None, Decimal("7.5"))
    images = await _active_images(async_session)
    assert images == {size: Decimal(price) for size, price in MIGRATION.IMAGE_PRICES.items()}
    one = await async_session.scalar(
        select(ImageGenerationPricing).where(ImageGenerationPricing.size == "4096x4096")
    )
    assert one is not None
    assert one.provider == LLMProviderEnum.gemini and one.quality == "standard"
    assert one.cost_per_input_image_usd is None


@pytest.mark.asyncio
async def test_what_an_administrator_priced_stands(async_session: AsyncSession) -> None:
    await create_llm_pricing_async(
        async_session,
        model_name=MODEL,
        input_price=Decimal("2"),
        output_price=Decimal("9"),
        provider=LLMProviderEnum.gemini,
        is_active=True,
    )
    async_session.add(
        ImageGenerationPricing(
            provider=LLMProviderEnum.gemini,
            model=MODEL,
            quality="standard",
            size="1024x1024",
            cost_per_image_usd=Decimal("0.040000"),
            cost_per_input_image_usd=None,
            is_active=True,
        )
    )
    await async_session.commit()

    # The administrator's row, tariff and 1K square price stand; the eight others land.
    assert await _upgrade(async_session) == (0, 0, 8)

    assert await _active_tariff(async_session) == (Decimal("2"), None, Decimal("9"))
    images = await _active_images(async_session)
    assert images["1024x1024"] == Decimal("0.040000")
    assert len(images) == 9


@pytest.mark.asyncio
async def test_a_second_run_changes_nothing_and_a_downgrade_retires_only_the_prices(
    async_session: AsyncSession,
) -> None:
    await _upgrade(async_session)

    assert await _upgrade(async_session) == (0, 0, 0)

    await _downgrade(async_session)
    assert await _active_images(async_session) == {}
    # The catalogue row stays: a slot may name it.
    assert await async_session.scalar(select(LLMModel.id).where(LLMModel.model_name == MODEL))

    # Up again: every row the downgrade retired comes back, none is duplicated.
    assert await _upgrade(async_session) == (0, 1, 9)
    assert await _active_tariff(async_session) == (Decimal("1.5"), None, Decimal("7.5"))
    assert await _image_rows(async_session) == 9
