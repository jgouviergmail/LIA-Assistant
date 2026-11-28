"""The GPT-6.2 / Gemini 4 migration, executed on a real PostgreSQL.

The statements are module constants, so this test runs the SAME SQL the upgrade
runs: on an instance that has never heard of the models, on one where an
administrator already entered and priced one, twice in a row, and through a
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
    / "2026_11_18_0200-c4e19a7b2d60_seed_gpt_6_2_and_gemini_4.py"
)

#: (provider, input, cache read, output): what an upgraded instance must hold.
EXPECTED: dict[str, tuple[LLMProviderEnum, Decimal, Decimal, Decimal]] = {
    "gpt-6.2-astra": (LLMProviderEnum.openai, Decimal("8"), Decimal("0.4"), Decimal("40")),
    "gpt-6.2-sol": (LLMProviderEnum.openai, Decimal("2"), Decimal("0.1"), Decimal("10")),
    "gemini-4-carbon": (LLMProviderEnum.gemini, Decimal("4"), Decimal("0.2"), Decimal("20")),
    "gemini-4-hydrogen": (
        LLMProviderEnum.gemini,
        Decimal("1.5"),
        Decimal("0.075"),
        Decimal("7.5"),
    ),
}


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_gpt_6_2_and_gemini_4", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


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
async def test_an_upgraded_instance_gets_the_four_models_and_their_list_prices(
    async_session: AsyncSession,
) -> None:
    assert await _upgrade(async_session) == (4, 4)

    for name, (provider, input_price, cached, output) in EXPECTED.items():
        model = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == name))
        assert model is not None, name
        assert model.provider == provider, name
        assert model.capability_provenance.value == "verified", name
        assert model.is_reasoning_model is True and model.supports_vision is True, name
        assert model.supports_temperature is False and model.supports_top_p is False, name
        assert model.is_active is True, name
        assert await _active(async_session, name) == (input_price, cached, output), name
        dated = await async_session.scalar(
            select(LLMModelPricing.effective_from)
            .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
            .where(LLMModel.model_name == name, LLMModelPricing.is_active)
        )
        assert dated == MIGRATION.EFFECTIVE_FROM_AT, name

    sol = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == "gpt-6.2-sol"))
    assert sol is not None
    assert (sol.max_input_tokens, sol.max_output_tokens) == (922_000, 128_000)
    # No ``none``: OpenAI refuses it on both GPT-6.2 models.
    assert sol.reasoning_enum_values == ["low", "medium", "high", "xhigh", "max"]
    hydrogen = await async_session.scalar(
        select(LLMModel).where(LLMModel.model_name == "gemini-4-hydrogen")
    )
    assert hydrogen is not None
    assert (hydrogen.max_input_tokens, hydrogen.max_output_tokens) == (1_048_576, 65_536)
    assert hydrogen.reasoning_enum_values == ["low", "medium", "high"]


@pytest.mark.asyncio
async def test_a_row_and_a_price_an_administrator_entered_stand(
    async_session: AsyncSession,
) -> None:
    await create_llm_pricing_async(
        async_session,
        model_name="gemini-4-carbon",
        input_price=Decimal("2"),
        output_price=Decimal("10"),
        cached_input_price=Decimal("0.1"),
        provider=LLMProviderEnum.gemini,
        is_active=True,
    )
    await async_session.commit()
    before = await async_session.scalar(
        select(LLMModel).where(LLMModel.model_name == "gemini-4-carbon")
    )
    assert before is not None
    entered = (before.max_input_tokens, before.capability_provenance.value)

    # The three others are new; Carbon keeps the administrator's row and price.
    assert await _upgrade(async_session) == (3, 3)

    await async_session.refresh(before)
    assert (before.max_input_tokens, before.capability_provenance.value) == entered
    assert await _active(async_session, "gemini-4-carbon") == (
        Decimal("2"),
        Decimal("0.1"),
        Decimal("10"),
    )
    assert await _tariff_rows(async_session, "gemini-4-carbon") == 1


@pytest.mark.asyncio
async def test_a_second_run_changes_nothing_and_a_downgrade_retires_only_the_tariffs(
    async_session: AsyncSession,
) -> None:
    await _upgrade(async_session)

    assert await _upgrade(async_session) == (0, 0)

    await _downgrade(async_session)
    for name in EXPECTED:
        assert await _tariff_rows(async_session, name, active_only=True) == 0, name
        # The catalogue row stays: an administrator may have set a slot on it.
        assert await async_session.scalar(select(LLMModel.id).where(LLMModel.model_name == name))

    # Up again: each row the downgrade retired comes back, none is duplicated.
    assert await _upgrade(async_session) == (0, 4)
    for name, (_provider, input_price, cached, output) in EXPECTED.items():
        assert await _active(async_session, name) == (input_price, cached, output), name
        assert await _tariff_rows(async_session, name) == 1, name
