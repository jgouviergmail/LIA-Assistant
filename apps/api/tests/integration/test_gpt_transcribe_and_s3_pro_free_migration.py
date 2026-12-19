"""The gpt-transcribe / s3-pro-free migration, executed on a real PostgreSQL.

The statements are module constants, so this test runs the SAME SQL the upgrade
runs: on an instance that still holds ``s2.1-pro-free`` (its row, its tariff and a
slot on it), on one renamed by hand like production, on one holding both names,
twice in a row, and through a downgrade.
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
from src.domains.llm_config.models import LLMConfigOverride
from tests.helpers.llm_helpers import create_llm_pricing_async

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "2026_12_17_0500-5c1d8e3a7b29_gpt_transcribe_and_s3_pro_free.py"
)

OLD, NEW = "s2.1-pro-free", "s3-pro-free"
GPT_TRANSCRIBE = "gpt-transcribe"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gpt_transcribe_and_s3_pro_free", _MIGRATION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


async def _upgrade(session: AsyncSession) -> tuple[int, int, int, int]:
    """The upgrade's four statements, on the session's connection."""
    counts: list[int] = []
    for statement, params in (
        (MIGRATION.INSERT_MODEL, MIGRATION.model_params()),
        (MIGRATION.INSERT_TARIFF, MIGRATION.tariff_params()),
        (MIGRATION.RENAME_MODEL, {"old_name": OLD, "new_name": NEW}),
        (MIGRATION.RENAME_SLOTS, {"old_name": OLD, "new_name": NEW}),
    ):
        result = await session.execute(statement, params)
        assert isinstance(result, CursorResult)
        counts.append(result.rowcount)
    await session.commit()
    added, priced, renamed, slots = counts
    return added, priced, renamed, slots


async def _free_model(session: AsyncSession, name: str) -> LLMModel:
    """A free Fish row priced at 0, the way the earlier migration left it."""
    await create_llm_pricing_async(
        session,
        model_name=name,
        input_price=Decimal("0"),
        output_price=Decimal("0"),
        provider=LLMProviderEnum.fishaudio,
    )
    await session.commit()
    model = await session.scalar(select(LLMModel).where(LLMModel.model_name == name))
    assert model is not None
    return model


async def _slot(session: AsyncSession, llm_type: str, model: str) -> None:
    session.add(LLMConfigOverride(llm_type=llm_type, model=model))
    await session.commit()


async def _slot_model(session: AsyncSession, llm_type: str) -> str | None:
    return await session.scalar(
        select(LLMConfigOverride.model).where(LLMConfigOverride.llm_type == llm_type)
    )


async def _names(session: AsyncSession) -> set[str]:
    return set((await session.scalars(select(LLMModel.model_name))).all())


@pytest.mark.asyncio
async def test_an_instance_still_on_the_old_name_is_renamed_with_its_tariff_and_its_slot(
    async_session: AsyncSession,
) -> None:
    old = await _free_model(async_session, OLD)
    await _slot(async_session, "voice_tts", OLD)

    assert await _upgrade(async_session) == (1, 1, 1, 1)

    names = await _names(async_session)
    assert NEW in names and OLD not in names
    renamed = await async_session.scalar(select(LLMModel).where(LLMModel.model_name == NEW))
    assert renamed is not None and renamed.id == old.id  # the same row, its tariffs with it
    tariffs = await async_session.scalar(
        select(func.count())
        .select_from(LLMModelPricing)
        .where(LLMModelPricing.model_id == old.id, LLMModelPricing.is_active)
    )
    assert tariffs == 1
    assert await _slot_model(async_session, "voice_tts") == NEW

    transcribe = await async_session.scalar(
        select(LLMModel).where(LLMModel.model_name == GPT_TRANSCRIBE)
    )
    assert transcribe is not None and transcribe.kind.value == "audio"
    price = (
        await async_session.execute(
            select(LLMModelPricing.input_unit_price, LLMModelPricing.pricing_unit).where(
                LLMModelPricing.model_id == transcribe.id, LLMModelPricing.is_active
            )
        )
    ).one()
    assert (price[0], price[1].value) == (Decimal("0.0045"), "per_audio_minute")


@pytest.mark.asyncio
async def test_an_instance_renamed_by_hand_like_production_is_left_as_it_is(
    async_session: AsyncSession,
) -> None:
    await _free_model(async_session, NEW)
    await _slot(async_session, "radio_voice", NEW)

    _added, _priced, renamed, slots = await _upgrade(async_session)

    assert (renamed, slots) == (0, 0)
    assert await _slot_model(async_session, "radio_voice") == NEW


@pytest.mark.asyncio
async def test_two_rows_under_both_names_are_never_merged_and_a_slot_keeps_its_row(
    async_session: AsyncSession,
) -> None:
    await _free_model(async_session, OLD)
    await _free_model(async_session, NEW)
    await _slot(async_session, "voice_tts", OLD)

    _added, _priced, renamed, slots = await _upgrade(async_session)

    # The new name is a row of its own: nothing is renamed over it, and the slot
    # stays on the old row, which still exists.
    assert (renamed, slots) == (0, 0)
    assert {OLD, NEW} <= await _names(async_session)
    assert await _slot_model(async_session, "voice_tts") == OLD


@pytest.mark.asyncio
async def test_a_price_an_administrator_entered_stands_and_a_second_run_changes_nothing(
    async_session: AsyncSession,
) -> None:
    await create_llm_pricing_async(
        async_session,
        model_name=GPT_TRANSCRIBE,
        input_price=Decimal("0.004"),
        output_price=Decimal("0"),
        provider=LLMProviderEnum.openai,
    )
    await async_session.commit()

    assert await _upgrade(async_session) == (0, 0, 0, 0)
    assert await _upgrade(async_session) == (0, 0, 0, 0)

    active = await async_session.scalar(
        select(LLMModelPricing.input_unit_price)
        .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
        .where(LLMModel.model_name == GPT_TRANSCRIBE, LLMModelPricing.is_active)
    )
    assert active == Decimal("0.004")


@pytest.mark.asyncio
async def test_a_downgrade_retires_only_the_tariff_it_dated(
    async_session: AsyncSession,
) -> None:
    await _free_model(async_session, OLD)
    await _upgrade(async_session)

    await async_session.execute(
        MIGRATION.RETIRE_TARIFF,
        {"model_name": GPT_TRANSCRIBE, "effective_from": MIGRATION.EFFECTIVE_FROM_AT},
    )
    await async_session.commit()

    active = await async_session.scalar(
        select(func.count())
        .select_from(LLMModelPricing)
        .join(LLMModel, LLMModel.id == LLMModelPricing.model_id)
        .where(LLMModel.model_name == GPT_TRANSCRIBE, LLMModelPricing.is_active)
    )
    assert active == 0
    # The rename stays: a slot may have been set on the new name since.
    assert NEW in await _names(async_session)
    # Up again: the retired row comes back, none is duplicated.
    assert (await _upgrade(async_session))[1] == 1
