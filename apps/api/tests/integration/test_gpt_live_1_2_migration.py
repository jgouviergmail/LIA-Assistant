"""The GPT-Live-1.2 migration, executed on a real PostgreSQL.

The statements are module constants, so this test runs the SAME SQL the upgrade
runs: on an instance that has never heard of the model, on one where an
administrator already entered and priced it, twice in a row, and through a
downgrade/upgrade cycle.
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

from src.domains.llm.models import LLMModel, LLMModelPricing, LLMProviderEnum
from tests.helpers.llm_helpers import create_llm_pricing_async

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "2026_12_18_2210-def90e92e5b5_seed_gpt_live_1_2.py"
)

LIVE_1_2 = "gpt-live-1.2"
#: (input, cache read, output, camera's minute, unit): what an upgraded instance holds.
EXPECTED = (Decimal("0.05"), None, Decimal("0"), Decimal("0.02"), "per_audio_minute")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_gpt_live_1_2", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


async def _upgrade(session: AsyncSession) -> tuple[int, int]:
    """The upgrade's two data steps, on the session's connection."""
    added = priced = 0
    for row in MIGRATION.CATALOGUE_ROWS:
        result = await session.execute(MIGRATION.INSERT_MODEL, MIGRATION.model_params(row))
        assert isinstance(result, CursorResult)
        added += result.rowcount
    for name, tariff in MIGRATION.TARIFFS.items():
        result = await session.execute(
            MIGRATION.INSERT_TARIFF, MIGRATION.tariff_params(name, tariff)
        )
        assert isinstance(result, CursorResult)
        priced += result.rowcount
    await session.commit()
    return added, priced


async def _downgrade(session: AsyncSession) -> None:
    for name in MIGRATION.TARIFFS:
        await session.execute(
            MIGRATION.RETIRE_TARIFF,
            {"model_name": name, "effective_from": MIGRATION.EFFECTIVE_FROM_AT},
        )
    await session.commit()


async def _active(
    session: AsyncSession,
) -> tuple[Decimal, Decimal | None, Decimal, Decimal | None, str]:
    row = (
        await session.execute(
            select(
                LLMModelPricing.input_unit_price,
                LLMModelPricing.cached_input_unit_price,
                LLMModelPricing.output_unit_price,
                LLMModelPricing.video_input_unit_price,
                LLMModelPricing.pricing_unit,
            )
            .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
            .where(LLMModel.model_name == LIVE_1_2, LLMModelPricing.is_active)
        )
    ).one()
    return row[0], row[1], row[2], row[3], row[4].value


async def _tariff_rows(session: AsyncSession, *, active_only: bool = False) -> int:
    statement = (
        select(func.count())
        .select_from(LLMModelPricing)
        .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
        .where(LLMModel.model_name == LIVE_1_2)
    )
    if active_only:
        statement = statement.where(LLMModelPricing.is_active)
    return int(await session.scalar(statement) or 0)


@pytest.mark.asyncio
async def test_an_upgraded_instance_gets_the_model_and_its_list_prices(
    async_session: AsyncSession,
) -> None:
    assert await _upgrade(async_session) == (1, 1)

    model = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == LIVE_1_2))
    assert model is not None
    assert model.provider == LLMProviderEnum.openai
    assert model.kind.value == "realtime"
    assert model.capability_provenance.value == "declared"
    assert model.is_active is True
    assert (model.max_input_tokens, model.max_output_tokens) == (8_192, 4_096)
    assert model.supports_vision is True and model.supports_structured_output is False
    assert await _active(async_session) == EXPECTED
    dated = await async_session.scalar(
        select(LLMModelPricing.effective_from)
        .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
        .where(LLMModel.model_name == LIVE_1_2, LLMModelPricing.is_active)
    )
    assert dated == MIGRATION.EFFECTIVE_FROM_AT


@pytest.mark.asyncio
async def test_a_row_and_a_price_an_administrator_entered_stand(
    async_session: AsyncSession,
) -> None:
    await create_llm_pricing_async(
        async_session,
        model_name=LIVE_1_2,
        input_price=Decimal("0.06"),
        output_price=Decimal("0"),
        cached_input_price=None,
        provider=LLMProviderEnum.openai,
        is_active=True,
    )
    await async_session.commit()
    before = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == LIVE_1_2))
    assert before is not None
    entered = (before.max_input_tokens, before.capability_provenance.value)

    # The administrator's row and price stand: the camera's rate is never written over it.
    assert await _upgrade(async_session) == (0, 0)

    await async_session.refresh(before)
    assert (before.max_input_tokens, before.capability_provenance.value) == entered
    input_price, _cached, _output, video, _unit = await _active(async_session)
    assert (input_price, video) == (Decimal("0.06"), None)
    assert await _tariff_rows(async_session) == 1


@pytest.mark.asyncio
async def test_a_second_run_changes_nothing_and_a_downgrade_retires_only_the_tariff(
    async_session: AsyncSession,
) -> None:
    await _upgrade(async_session)

    assert await _upgrade(async_session) == (0, 0)

    await _downgrade(async_session)
    assert await _tariff_rows(async_session, active_only=True) == 0
    # The catalogue row stays: an administrator may have chosen it on a connector.
    assert await async_session.scalar(select(LLMModel.id).where(LLMModel.model_name == LIVE_1_2))

    # Up again: the row the downgrade retired comes back, none is duplicated.
    assert await _upgrade(async_session) == (0, 1)
    assert await _active(async_session) == EXPECTED
    assert await _tariff_rows(async_session) == 1
