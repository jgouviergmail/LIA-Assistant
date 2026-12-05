"""The Gemini 4 Live / Qwen4 migration, executed on a real PostgreSQL.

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
    / "2026_12_04_2100-d4f7a2c9e1b3_seed_gemini_4_live_and_qwen4.py"
)

LIVE = "gemini-4-live"
QWEN4_MAX = "qwen4-max"
QWEN4_35B = "qwen4-35b-a3b"

#: (provider, input, cache read, output): what an upgraded instance must hold.
EXPECTED: dict[str, tuple[LLMProviderEnum, Decimal, Decimal | None, Decimal]] = {
    LIVE: (LLMProviderEnum.gemini, Decimal("0.75"), None, Decimal("4.5")),
    QWEN4_MAX: (LLMProviderEnum.qwen, Decimal("1.413"), Decimal("0.071"), Decimal("4.24")),
    QWEN4_35B: (LLMProviderEnum.qwen, Decimal("0.057"), Decimal("0.003"), Decimal("0.339")),
}
#: Gemini 4 Live's audio pair and image rate; the Qwen rows declare neither.
LIVE_MEDIA = (Decimal("3"), Decimal("12"), Decimal("1"))


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_gemini_4_live_and_qwen4", _MIGRATION)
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


async def _media(
    session: AsyncSession, name: str
) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    row = (
        await session.execute(
            select(
                LLMModelPricing.audio_input_unit_price,
                LLMModelPricing.audio_output_unit_price,
                LLMModelPricing.video_input_unit_price,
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
async def test_an_upgraded_instance_gets_the_three_models_and_their_list_prices(
    async_session: AsyncSession,
) -> None:
    assert await _upgrade(async_session) == (3, 3)

    for name, (provider, input_price, cached, output) in EXPECTED.items():
        model = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == name))
        assert model is not None, name
        assert model.provider == provider, name
        assert model.capability_provenance.value == "verified", name
        assert model.is_active is True, name
        assert await _active(async_session, name) == (input_price, cached, output), name
        dated = await async_session.scalar(
            select(LLMModelPricing.effective_from)
            .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
            .where(LLMModel.model_name == name, LLMModelPricing.is_active)
        )
        assert dated == MIGRATION.EFFECTIVE_FROM_AT, name

    assert await _media(async_session, LIVE) == LIVE_MEDIA
    for name in (QWEN4_MAX, QWEN4_35B):
        assert await _media(async_session, name) == (None, None, None), name

    live = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == LIVE))
    assert live is not None
    assert live.kind.value == "realtime"
    assert (live.max_input_tokens, live.max_output_tokens) == (131_072, 65_536)
    assert live.reasoning_enum_values is None
    assert live.supports_vision is True and live.supports_structured_output is False
    qwen = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == QWEN4_35B))
    assert qwen is not None
    assert (qwen.max_input_tokens, qwen.max_output_tokens) == (991_000, 128_000)
    assert qwen.kind.value == "chat" and qwen.supports_presence_penalty is True


@pytest.mark.asyncio
async def test_a_row_and_a_price_an_administrator_entered_stand(
    async_session: AsyncSession,
) -> None:
    await create_llm_pricing_async(
        async_session,
        model_name=LIVE,
        input_price=Decimal("0.5"),
        output_price=Decimal("2"),
        cached_input_price=None,
        provider=LLMProviderEnum.gemini,
        is_active=True,
    )
    await async_session.commit()
    before = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == LIVE))
    assert before is not None
    entered = (before.max_input_tokens, before.capability_provenance.value)

    # The two Qwen4 rows are new; Gemini 4 Live keeps the administrator's row and
    # price -- the audio pair and the image rate are never written over it.
    assert await _upgrade(async_session) == (2, 2)

    await async_session.refresh(before)
    assert (before.max_input_tokens, before.capability_provenance.value) == entered
    assert await _active(async_session, LIVE) == (Decimal("0.5"), None, Decimal("2"))
    assert await _media(async_session, LIVE) == (None, None, None)
    assert await _tariff_rows(async_session, LIVE) == 1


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
    assert await _upgrade(async_session) == (0, 3)
    for name, (_provider, input_price, cached, output) in EXPECTED.items():
        assert await _active(async_session, name) == (input_price, cached, output), name
        assert await _tariff_rows(async_session, name) == 1, name
    assert await _media(async_session, LIVE) == LIVE_MEDIA
