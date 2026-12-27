"""The Claude 5.6 migration, executed on a real PostgreSQL.

The statements are module constants, so this test runs the SAME SQL the upgrade runs: on
an instance that has never heard of the two models, on one where an administrator already
entered and priced one of them, twice in a row, and through a downgrade/upgrade cycle.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.llm.models import LLMModel, LLMModelPricing, LLMProviderEnum
from tests.helpers.alembic_migrations import load_migration
from tests.helpers.llm_helpers import create_llm_pricing_async

pytestmark = pytest.mark.integration

MIGRATION = load_migration("2026_12_21_2340-35eb3a80c073_seed_claude_opus_5_6_and_sonnet_5_6.py")

OPUS = "claude-opus-5-6"
SONNET = "claude-sonnet-5-6"
LIST_PRICES = {
    OPUS: (Decimal("4"), Decimal("0.2"), Decimal("20")),
    SONNET: (Decimal("2"), Decimal("0.1"), Decimal("10")),
}


async def _upgrade(session: AsyncSession) -> tuple[int, int]:
    """The upgrade's two steps, on the session's connection."""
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


async def _model(session: AsyncSession, name: str) -> LLMModel:
    model = await session.scalar(select(LLMModel).where(LLMModel.model_name == name))
    assert model is not None
    return model


async def _active(session: AsyncSession, name: str) -> tuple[Decimal, Decimal | None, Decimal]:
    row = (
        await session.execute(
            select(
                LLMModelPricing.input_unit_price,
                LLMModelPricing.cached_input_unit_price,
                LLMModelPricing.output_unit_price,
            )
            .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
            .where(LLMModel.model_name == name, LLMModelPricing.is_active)
        )
    ).one()
    return row[0], row[1], row[2]


async def _tariff_rows(session: AsyncSession, name: str, *, active_only: bool = False) -> int:
    statement = (
        select(func.count())
        .select_from(LLMModelPricing)
        .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
        .where(LLMModel.model_name == name)
    )
    if active_only:
        statement = statement.where(LLMModelPricing.is_active)
    return int(await session.scalar(statement) or 0)


@pytest.mark.asyncio
async def test_an_upgraded_instance_gets_both_models_and_their_list_prices(
    async_session: AsyncSession,
) -> None:
    assert await _upgrade(async_session) == (2, 2)

    for name, prices in LIST_PRICES.items():
        model = await _model(async_session, name)
        assert model.provider == LLMProviderEnum.anthropic
        assert model.capability_provenance.value == "verified"
        assert (model.max_input_tokens, model.max_output_tokens) == (1_000_000, 128_000)
        # No ``none``: thinking cannot be switched off, on the Sonnet either.
        assert model.reasoning_enum_values == ["low", "medium", "high", "xhigh", "max"]
        assert model.is_reasoning_model is True and model.supports_vision is True
        assert model.supports_temperature is False and model.supports_top_p is False
        assert (model.supports_deferred_tools, model.max_tools) == (True, None)
        assert model.is_active is True
        assert await _active(async_session, name) == prices
        dated = await async_session.scalar(
            select(LLMModelPricing.effective_from).where(LLMModelPricing.model_id == model.id)
        )
        assert dated == MIGRATION.EFFECTIVE_FROM_AT


@pytest.mark.asyncio
async def test_a_row_and_a_price_an_administrator_entered_stand(
    async_session: AsyncSession,
) -> None:
    await create_llm_pricing_async(
        async_session,
        model_name=OPUS,
        input_price=Decimal("9"),
        output_price=Decimal("45"),
        cached_input_price=Decimal("0.9"),
        provider=LLMProviderEnum.anthropic,
        is_active=True,
    )
    await async_session.commit()
    before = await _model(async_session, OPUS)
    entered = (
        before.max_input_tokens,
        before.capability_provenance.value,
        before.supports_deferred_tools,
    )

    # Only the model nobody entered joins.
    assert await _upgrade(async_session) == (1, 1)

    await async_session.refresh(before)
    assert (
        before.max_input_tokens,
        before.capability_provenance.value,
        before.supports_deferred_tools,
    ) == entered
    assert await _active(async_session, OPUS) == (Decimal("9"), Decimal("0.9"), Decimal("45"))
    assert await _tariff_rows(async_session, OPUS) == 1
    assert await _active(async_session, SONNET) == LIST_PRICES[SONNET]


@pytest.mark.asyncio
async def test_a_second_run_changes_nothing_and_a_downgrade_retires_only_the_tariffs(
    async_session: AsyncSession,
) -> None:
    await _upgrade(async_session)

    assert await _upgrade(async_session) == (0, 0)

    await _downgrade(async_session)
    for name in LIST_PRICES:
        assert await _tariff_rows(async_session, name, active_only=True) == 0
        # The catalogue row stays: an administrator may have set a slot on it.
        assert (await _model(async_session, name)).is_active is True

    # Up again: the rows the downgrade retired come back, none is duplicated.
    assert await _upgrade(async_session) == (0, 2)
    for name, prices in LIST_PRICES.items():
        assert await _active(async_session, name) == prices
        assert await _tariff_rows(async_session, name) == 1
