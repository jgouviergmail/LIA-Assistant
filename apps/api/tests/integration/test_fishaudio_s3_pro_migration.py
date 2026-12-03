"""The Fish Audio S3 Pro migration, executed on a real PostgreSQL.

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
    / "2026_12_02_1830-c7b3ae4fe3ed_seed_fishaudio_s3_pro.py"
)

S3_PRO = "s3-pro"

#: (unit, input, cache read, output): what an upgraded instance must hold.
EXPECTED_TARIFF: tuple[str, Decimal, Decimal | None, Decimal] = (
    "per_1m_tokens",
    Decimal("15"),
    None,
    Decimal("0"),
)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_fishaudio_s3_pro", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


async def _upgrade(session: AsyncSession) -> tuple[int, int]:
    """The upgrade's two steps, on the session's connection."""
    added = await session.execute(MIGRATION.INSERT_MODEL, MIGRATION.model_params())
    priced = await session.execute(MIGRATION.INSERT_TARIFF, MIGRATION.tariff_params())
    assert isinstance(added, CursorResult) and isinstance(priced, CursorResult)
    await session.commit()
    return added.rowcount, priced.rowcount


async def _downgrade(session: AsyncSession) -> None:
    await session.execute(
        MIGRATION.RETIRE_TARIFF,
        {"model_name": S3_PRO, "effective_from": MIGRATION.EFFECTIVE_FROM_AT},
    )
    await session.commit()


async def _active(session: AsyncSession) -> tuple[str, Decimal, Decimal | None, Decimal]:
    row = (
        await session.execute(
            select(
                LLMModelPricing.pricing_unit,
                LLMModelPricing.input_unit_price,
                LLMModelPricing.cached_input_unit_price,
                LLMModelPricing.output_unit_price,
            )
            .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
            .where(LLMModel.model_name == S3_PRO, LLMModelPricing.is_active)
        )
    ).one()
    return row[0].value, row[1], row[2], row[3]


async def _tariff_rows(session: AsyncSession, *, active_only: bool = False) -> int:
    statement = (
        select(func.count())
        .select_from(LLMModelPricing)
        .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
        .where(LLMModel.model_name == S3_PRO)
    )
    if active_only:
        statement = statement.where(LLMModelPricing.is_active)
    return int(await session.scalar(statement) or 0)


@pytest.mark.asyncio
async def test_an_upgraded_instance_gets_the_model_at_its_list_price(
    async_session: AsyncSession,
) -> None:
    assert await _upgrade(async_session) == (1, 1)

    model = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == S3_PRO))
    assert model is not None
    assert model.provider == LLMProviderEnum.fishaudio
    assert model.kind.value == "tts"
    assert model.capability_provenance.value == "declared"
    assert model.is_active is True
    assert await _active(async_session) == EXPECTED_TARIFF
    dated = await async_session.scalar(
        select(LLMModelPricing.effective_from)
        .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
        .where(LLMModel.model_name == S3_PRO, LLMModelPricing.is_active)
    )
    assert dated == MIGRATION.EFFECTIVE_FROM_AT


@pytest.mark.asyncio
async def test_a_row_and_a_price_an_administrator_entered_stand(
    async_session: AsyncSession,
) -> None:
    await create_llm_pricing_async(
        async_session,
        model_name=S3_PRO,
        input_price=Decimal("12"),
        output_price=Decimal("0"),
        provider=LLMProviderEnum.fishaudio,
        is_active=True,
    )
    await async_session.commit()
    before = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == S3_PRO))
    assert before is not None
    entered = (before.kind, before.max_input_tokens, before.capability_provenance.value)

    assert await _upgrade(async_session) == (0, 0)

    await async_session.refresh(before)
    assert (before.kind, before.max_input_tokens, before.capability_provenance.value) == entered
    assert await _active(async_session) == ("per_1m_tokens", Decimal("12"), None, Decimal("0"))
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
    assert await async_session.scalar(select(LLMModel.id).where(LLMModel.model_name == S3_PRO))

    # Up again: the row the downgrade retired comes back, none is duplicated.
    assert await _upgrade(async_session) == (0, 1)
    assert await _active(async_session) == EXPECTED_TARIFF
    assert await _tariff_rows(async_session) == 1
