"""The Jev 1.16 migration, executed on a real PostgreSQL.

The statements are module constants, so this test runs the SAME SQL the upgrade runs:
on an instance that has never heard of the model, on one where an administrator already
entered and priced it, twice in a row, and through a downgrade/upgrade cycle. A last
case reads a decision slot asked for this version: without the row and its active tariff
the slot is not ready, and every native decision hands back.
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

from src.core.security.utils import encrypt_data
from src.domains.llm.models import LLMModel, LLMModelPricing, LLMProviderEnum
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import read_configuration
from src.domains.llm_config.models import ProviderApiKey
from tests.helpers.llm_helpers import create_llm_pricing_async

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "2026_12_18_1320-511082d5b06a_seed_jev_1_16.py"
)

JEV_1_16 = "jev-1.16.0"
#: The vendor's standard rate (input, cache read, output, unit): never its launch rate.
STANDARD = (Decimal("0.042"), None, Decimal("0"), "per_1m_tokens")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_jev_1_16", _MIGRATION)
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


async def _active(session: AsyncSession) -> tuple[Decimal, Decimal | None, Decimal, str]:
    row = (
        await session.execute(
            select(
                LLMModelPricing.input_unit_price,
                LLMModelPricing.cached_input_unit_price,
                LLMModelPricing.output_unit_price,
                LLMModelPricing.pricing_unit,
            )
            .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
            .where(LLMModel.model_name == JEV_1_16, LLMModelPricing.is_active)
        )
    ).one()
    return row[0], row[1], row[2], row[3].value


async def _tariff_rows(session: AsyncSession, *, active_only: bool = False) -> int:
    statement = (
        select(func.count())
        .select_from(LLMModelPricing)
        .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
        .where(LLMModel.model_name == JEV_1_16)
    )
    if active_only:
        statement = statement.where(LLMModelPricing.is_active)
    return int(await session.scalar(statement) or 0)


@pytest.mark.asyncio
async def test_an_upgraded_instance_gets_the_model_at_its_standard_rate(
    async_session: AsyncSession,
) -> None:
    assert await _upgrade(async_session) == (1, 1)

    model = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == JEV_1_16))
    assert model is not None
    assert model.provider == LLMProviderEnum.typesafe
    assert model.kind.value == "decision"
    assert model.capability_provenance.value == "verified"
    assert model.is_active is True
    assert (model.max_input_tokens, model.max_output_tokens) == (32_000, 1)
    assert model.reasoning_enum_values is None and model.is_reasoning_model is False
    for capability in (
        model.supports_tools,
        model.supports_structured_output,
        model.supports_strict_mode,
        model.supports_streaming,
        model.supports_vision,
        model.supports_temperature,
    ):
        assert capability is False

    assert await _active(async_session) == STANDARD
    dated = await async_session.scalar(
        select(LLMModelPricing.effective_from)
        .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
        .where(LLMModel.model_name == JEV_1_16, LLMModelPricing.is_active)
    )
    assert dated == MIGRATION.EFFECTIVE_FROM_AT


@pytest.mark.asyncio
async def test_a_row_and_a_price_an_administrator_entered_stand(
    async_session: AsyncSession,
) -> None:
    await create_llm_pricing_async(
        async_session,
        model_name=JEV_1_16,
        input_price=Decimal("0.021"),
        output_price=Decimal("0"),
        cached_input_price=None,
        provider=LLMProviderEnum.typesafe,
        is_active=True,
    )
    await async_session.commit()
    before = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == JEV_1_16))
    assert before is not None
    entered = (before.max_input_tokens, before.kind.value, before.capability_provenance.value)

    assert await _upgrade(async_session) == (0, 0)

    await async_session.refresh(before)
    assert (
        before.max_input_tokens,
        before.kind.value,
        before.capability_provenance.value,
    ) == entered
    assert await _active(async_session) == (Decimal("0.021"), None, Decimal("0"), "per_1m_tokens")
    assert await _tariff_rows(async_session) == 1


@pytest.mark.asyncio
async def test_a_second_run_changes_nothing_and_a_downgrade_retires_only_the_tariff(
    async_session: AsyncSession,
) -> None:
    await _upgrade(async_session)

    assert await _upgrade(async_session) == (0, 0)

    await _downgrade(async_session)
    assert await _tariff_rows(async_session, active_only=True) == 0
    # The catalogue row stays: an administrator may have set a slot on it.
    assert await async_session.scalar(select(LLMModel.id).where(LLMModel.model_name == JEV_1_16))

    # Up again: the row the downgrade retired comes back, none is duplicated.
    assert await _upgrade(async_session) == (0, 1)
    assert await _active(async_session) == STANDARD
    assert await _tariff_rows(async_session) == 1


@pytest.mark.asyncio
async def test_a_decision_slot_asked_for_this_version_is_ready_only_once_it_ran(
    async_session: AsyncSession,
) -> None:
    """What the migration is for: the catalogue row and its active tariff are the two
    things a decision slot checks before any paid call."""
    async_session.add(
        ProviderApiKey(provider="typesafe", encrypted_key=encrypt_data("test-secret"))
    )
    await async_session.commit()
    usage = JevUsage.MEETING_TEMPLATE

    status, config = await read_configuration(async_session, usage, model=JEV_1_16)
    assert status == "unavailable_model" and config is None

    await _upgrade(async_session)
    status, config = await read_configuration(async_session, usage, model=JEV_1_16)
    assert status == "ready" and config is not None
    assert (config.model, config.price.input_price) == (JEV_1_16, STANDARD[0])

    # A downgrade leaves the row and retires its tariff: the slot hands back.
    await _downgrade(async_session)
    status, config = await read_configuration(async_session, usage, model=JEV_1_16)
    assert status == "missing_price" and config is None
