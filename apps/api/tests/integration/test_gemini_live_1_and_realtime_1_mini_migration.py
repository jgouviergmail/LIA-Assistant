"""The Gemini Live 1 / Live Duplex 1 / Realtime1-Mini migration, executed on a real PostgreSQL.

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
    / "2026_12_17_0300-7f3e2b9c5d14_seed_gemini_live_1_duplex_and_realtime_1_mini.py"
)

LIVE_1 = "gemini-live-1"
DUPLEX = "gemini-live-duplex-1"
REALTIME = "realtime-1-mini"

#: (provider, input, cache read, output, unit, provenance): what an upgraded instance holds.
EXPECTED: dict[str, tuple[LLMProviderEnum, Decimal, Decimal | None, Decimal, str, str]] = {
    LIVE_1: (
        LLMProviderEnum.gemini,
        Decimal("0.75"),
        Decimal("0.0375"),
        Decimal("4.5"),
        "per_1m_tokens",
        "verified",
    ),
    DUPLEX: (
        LLMProviderEnum.gemini,
        Decimal("0.09"),
        None,
        Decimal("0"),
        "per_audio_minute",
        "verified",
    ),
    REALTIME: (
        LLMProviderEnum.fishaudio,
        Decimal("1.2"),
        None,
        Decimal("0"),
        "per_audio_hour",
        "declared",
    ),
}
#: Gemini Live 1's audio pair and image rate; the time-billed rows declare neither.
LIVE_1_MEDIA = (Decimal("3"), Decimal("12"), Decimal("1"))


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "seed_gemini_live_1_duplex_and_realtime_1_mini", _MIGRATION
    )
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


async def _active(session: AsyncSession, name: str) -> tuple[Decimal, Decimal | None, Decimal, str]:
    row = (
        await session.execute(
            select(
                LLMModelPricing.input_unit_price,
                LLMModelPricing.cached_input_unit_price,
                LLMModelPricing.output_unit_price,
                LLMModelPricing.pricing_unit,
            )
            .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
            .where(LLMModel.model_name == name, LLMModelPricing.is_active)
        )
    ).one()
    return row[0], row[1], row[2], row[3].value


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

    for name, (provider, input_price, cached, output, unit, provenance) in EXPECTED.items():
        model = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == name))
        assert model is not None, name
        assert model.provider == provider, name
        assert model.kind.value == "realtime", name
        assert model.capability_provenance.value == provenance, name
        assert model.is_active is True, name
        assert await _active(async_session, name) == (input_price, cached, output, unit), name
        dated = await async_session.scalar(
            select(LLMModelPricing.effective_from)
            .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
            .where(LLMModel.model_name == name, LLMModelPricing.is_active)
        )
        assert dated == MIGRATION.EFFECTIVE_FROM_AT, name

    assert await _media(async_session, LIVE_1) == LIVE_1_MEDIA
    for name in (DUPLEX, REALTIME):
        assert await _media(async_session, name) == (None, None, None), name

    live = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == LIVE_1))
    assert live is not None
    assert (live.max_input_tokens, live.max_output_tokens) == (131_072, 65_536)
    assert live.reasoning_enum_values is None
    assert live.supports_vision is True and live.supports_structured_output is False
    duplex = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == DUPLEX))
    assert duplex is not None
    assert (duplex.max_input_tokens, duplex.max_output_tokens) == (64_000, 64_000)
    fish = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == REALTIME))
    assert fish is not None
    assert fish.supports_vision is False and fish.supports_tools is True


@pytest.mark.asyncio
async def test_a_row_and_a_price_an_administrator_entered_stand(
    async_session: AsyncSession,
) -> None:
    await create_llm_pricing_async(
        async_session,
        model_name=LIVE_1,
        input_price=Decimal("0.5"),
        output_price=Decimal("2"),
        cached_input_price=None,
        provider=LLMProviderEnum.gemini,
        is_active=True,
    )
    await async_session.commit()
    before = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == LIVE_1))
    assert before is not None
    entered = (before.max_input_tokens, before.capability_provenance.value)

    # The two other rows are new; Gemini Live 1 keeps the administrator's row and
    # price -- the audio pair and the image rate are never written over it.
    assert await _upgrade(async_session) == (2, 2)

    await async_session.refresh(before)
    assert (before.max_input_tokens, before.capability_provenance.value) == entered
    assert await _active(async_session, LIVE_1) == (
        Decimal("0.5"),
        None,
        Decimal("2"),
        "per_1m_tokens",
    )
    assert await _media(async_session, LIVE_1) == (None, None, None)
    assert await _tariff_rows(async_session, LIVE_1) == 1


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
    for name, (_provider, input_price, cached, output, unit, _provenance) in EXPECTED.items():
        assert await _active(async_session, name) == (input_price, cached, output, unit), name
        assert await _tariff_rows(async_session, name) == 1, name
    assert await _media(async_session, LIVE_1) == LIVE_1_MEDIA
