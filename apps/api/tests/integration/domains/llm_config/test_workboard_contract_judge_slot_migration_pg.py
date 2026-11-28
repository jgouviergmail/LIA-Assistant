"""The contract check's slot starts on a row the instance pays for, on a real PostgreSQL (lot 29b).

The revision's own ``upgrade`` and ``downgrade`` run through an Alembic ``Operations``
context bound to the test's connection, inside its rolled-back transaction.

What must hold: every tuning column of the semantic validator's row reaches the new
row — the check judges what a run produced against what was asked, as that slot
judges a plan — the output cap never falls under the check's floor, an
administrator's row is kept, an instance with no validator row starts on the
response's, and the downgrade removes this row alone.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.integration

_VERSIONS = Path(__file__).resolve().parents[4] / "alembic" / "versions"
_SLOT = "workboard_contract_judge"
#: The floor as the revision shipped it: a migration keeps its own value.
_FLOOR = 1500
#: What identifies a row or dates it, and so is not a setting to carry over.
_NOT_TUNING = frozenset({"id", "llm_type", "created_at", "updated_at", "updated_by"})


def _load() -> ModuleType:
    (path,) = _VERSIONS.glob("*_workboard_contract_judge_slot.py")
    spec = importlib.util.spec_from_file_location("workboard_contract_judge_slot", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()


async def _migrate(session: AsyncSession, step: Callable[[], None]) -> None:
    """Run one direction of the revision on the test's own connection."""

    def _run(sync_session: Any) -> None:
        context = MigrationContext.configure(sync_session.connection())
        with Operations.context(context):
            step()

    await session.run_sync(_run)


async def _clean(session: AsyncSession) -> None:
    await session.execute(
        text(
            "DELETE FROM llm_config_overrides WHERE llm_type IN "
            "('semantic_validator', 'response', 'workboard_contract_judge')"
        )
    )


async def _tuned_row(session: AsyncSession, slot: str, max_tokens: int | None) -> None:
    """A row with every setting filled, as production's could be."""
    await session.execute(
        text(
            "INSERT INTO llm_config_overrides "
            "(id, llm_type, provider, model, temperature, top_p, frequency_penalty, "
            "presence_penalty, max_tokens, timeout_seconds, context_window, reasoning_effort, "
            "provider_config, created_at, updated_at) "
            "VALUES (:id, :slot, 'anthropic', 'some-model', 0.3, 0.9, 0.1, 0.2, "
            ":max_tokens, 300, 200000, CAST(:reasoning AS jsonb), :config, now(), now())"
        ),
        {
            "id": uuid4(),
            "slot": slot,
            "max_tokens": max_tokens,
            "reasoning": '{"level": "low", "budget_tokens": null, "exclude_from_output": false}',
            "config": '{"a": 1}',
        },
    )


async def _row(session: AsyncSession, slot: str) -> dict[str, Any] | None:
    result = await session.execute(
        text("SELECT * FROM llm_config_overrides WHERE llm_type = :slot"), {"slot": slot}
    )
    row = result.mappings().one_or_none()
    return dict(row) if row is not None else None


@pytest.mark.asyncio
async def test_every_tuning_column_of_the_validator_reaches_the_slot(
    async_session: AsyncSession,
) -> None:
    await _clean(async_session)
    await _tuned_row(async_session, "semantic_validator", 9000)

    await _migrate(async_session, MIGRATION.upgrade)

    validator = await _row(async_session, "semantic_validator")
    created = await _row(async_session, _SLOT)
    assert validator is not None and created is not None
    tuning = set(validator) - _NOT_TUNING
    assert tuning, "the table holds no setting: the comparison proves nothing"
    assert {column: created[column] for column in tuning} == {
        column: validator[column] for column in tuning
    }
    assert created["id"] != validator["id"]
    assert created["updated_by"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("validator_cap", [None, 400])
async def test_the_output_cap_holds_a_report(
    async_session: AsyncSession, validator_cap: int | None
) -> None:
    await _clean(async_session)
    await _tuned_row(async_session, "semantic_validator", validator_cap)

    await _migrate(async_session, MIGRATION.upgrade)

    created = await _row(async_session, _SLOT)
    assert created is not None
    assert created["max_tokens"] == _FLOOR


@pytest.mark.asyncio
async def test_a_row_an_administrator_saved_is_kept(async_session: AsyncSession) -> None:
    await _clean(async_session)
    await _tuned_row(async_session, "semantic_validator", 9000)
    await async_session.execute(
        text(
            "INSERT INTO llm_config_overrides (id, llm_type, max_tokens, created_at, updated_at) "
            "VALUES (:id, 'workboard_contract_judge', 7, now(), now())"
        ),
        {"id": uuid4()},
    )

    await _migrate(async_session, MIGRATION.upgrade)

    kept = await _row(async_session, _SLOT)
    assert kept is not None
    assert (kept["max_tokens"], kept["model"]) == (7, None)


@pytest.mark.asyncio
async def test_with_no_validator_row_it_starts_on_the_response_s(
    async_session: AsyncSession,
) -> None:
    await _clean(async_session)
    await _tuned_row(async_session, "response", 8000)

    await _migrate(async_session, MIGRATION.upgrade)

    created = await _row(async_session, _SLOT)
    assert created is not None
    assert (created["provider"], created["model"]) == ("anthropic", "some-model")


@pytest.mark.asyncio
async def test_with_neither_row_the_slot_stays_on_its_default(async_session: AsyncSession) -> None:
    await _clean(async_session)

    await _migrate(async_session, MIGRATION.upgrade)

    assert await _row(async_session, _SLOT) is None


@pytest.mark.asyncio
async def test_the_downgrade_removes_the_slots_row_alone(async_session: AsyncSession) -> None:
    await _clean(async_session)
    await _tuned_row(async_session, "semantic_validator", 9000)
    await _migrate(async_session, MIGRATION.upgrade)

    await _migrate(async_session, MIGRATION.downgrade)

    assert await _row(async_session, _SLOT) is None
    assert await _row(async_session, "semantic_validator") is not None
