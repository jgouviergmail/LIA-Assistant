"""The « a live model sees by its catalogue row » migration, executed on a real PostgreSQL.

The statements are module constants, so this test runs the SAME SQL the upgrade runs: on
rows that say « no », one an administrator saved as ``verified``, and a live model the
revision does not name, twice in a row, and through a downgrade.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from sqlalchemy import TextClause, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.llm.models import LLMCapabilityProvenanceEnum, LLMModel, LLMProviderEnum
from tests.helpers.llm_helpers import ensure_llm_model_async

pytestmark = pytest.mark.integration

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic"
    / "versions"
    / "2026_12_19_0010-d8f3d6a7cb97_a_live_model_sees_by_its_catalogue_row.py"
)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "a_live_model_sees_by_its_catalogue_row", _MIGRATION
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


async def _run(session: AsyncSession, statement: TextClause) -> int:
    """Run one of the revision's statements over its six rows; the rows it wrote."""
    written = 0
    for name in MIGRATION.SEEING_MODELS:
        result = await session.execute(statement, MIGRATION.model_params(name))
        assert isinstance(result, CursorResult)
        written += result.rowcount
    await session.commit()
    return written


async def _sees(session: AsyncSession, name: str) -> bool | None:
    return await session.scalar(select(LLMModel.supports_vision).where(LLMModel.model_name == name))


@pytest.mark.asyncio
async def test_the_six_rows_say_they_see_once_whatever_their_provenance(
    async_session: AsyncSession,
) -> None:
    for name, provider in MIGRATION.SEEING_MODELS.items():
        await ensure_llm_model_async(async_session, name, LLMProviderEnum(provider))
    # An administrator saved one row as the form showed it, while the column decided nothing.
    await async_session.execute(
        update(LLMModel)
        .where(LLMModel.model_name == "gemini-3.8-live")
        .values(capability_provenance=LLMCapabilityProvenanceEnum.verified)
    )
    # A live model the revision names nowhere keeps its « no ».
    await ensure_llm_model_async(async_session, "gpt-live-1", LLMProviderEnum.openai)
    await async_session.commit()

    assert await _run(async_session, MIGRATION.SET_SEES) == len(MIGRATION.SEEING_MODELS)
    for name in MIGRATION.SEEING_MODELS:
        assert await _sees(async_session, name) is True, name
    assert await _sees(async_session, "gpt-live-1") is False

    # A second run changes nothing.
    assert await _run(async_session, MIGRATION.SET_SEES) == 0

    # The downgrade gives the six rows back their « no », and nothing else moves.
    assert await _run(async_session, MIGRATION.SET_BLIND) == len(MIGRATION.SEEING_MODELS)
    for name in MIGRATION.SEEING_MODELS:
        assert await _sees(async_session, name) is False, name
    assert await _sees(async_session, "gpt-live-1") is False
