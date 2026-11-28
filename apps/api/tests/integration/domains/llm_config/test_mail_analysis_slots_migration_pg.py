"""The inbox analysis' two slots start on a row the instance pays for, on a real PostgreSQL.

The revision's own ``upgrade`` and ``downgrade`` run through an Alembic ``Operations`` context bound
to the test's connection, inside its rolled-back transaction.

What must hold, for the sort's slot and the brief's: every tuning column of the e-mail digest's row
reaches the new row (the model an instance already runs for short mail work, the one the bench
measured), the output cap never falls under the slot's floor, an administrator's row is kept, an
instance with no digest row starts on the response's, and the downgrade removes these rows alone.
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
#: What identifies a row or dates it, and so is not a setting to carry over.
_NOT_TUNING = frozenset({"id", "llm_type", "created_at", "updated_at", "updated_by"})
#: The floors as the revision shipped them: a migration keeps its own values.
_FLOORS = {"mail_analysis_sort": 1000, "mail_analysis_brief": 1000}


def _load() -> ModuleType:
    (path,) = _VERSIONS.glob("*_mail_analysis_slots.py")
    spec = importlib.util.spec_from_file_location("mail_analysis_slots", path)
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


async def _no_slots(session: AsyncSession) -> None:
    await session.execute(
        text(
            "DELETE FROM llm_config_overrides WHERE llm_type IN "
            "('email_digest', 'response', 'mail_analysis_sort', 'mail_analysis_brief')"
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
@pytest.mark.parametrize("slot", sorted(_FLOORS))
async def test_every_tuning_column_reaches_the_slot_s_row(
    async_session: AsyncSession, slot: str
) -> None:
    session = async_session
    await _no_slots(session)
    await _tuned_row(session, "email_digest", 9000)

    await _migrate(session, MIGRATION.upgrade)

    digest = await _row(session, "email_digest")
    created = await _row(session, slot)
    assert digest is not None and created is not None
    tuning = set(digest) - _NOT_TUNING
    assert tuning, "the table holds no setting: the comparison proves nothing"
    assert {column: created[column] for column in tuning} == {
        column: digest[column] for column in tuning
    }
    assert created["id"] != digest["id"]
    assert created["updated_by"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("digest_cap", [None, 500])
async def test_the_output_cap_holds_an_answer(
    async_session: AsyncSession, digest_cap: int | None
) -> None:
    session = async_session
    await _no_slots(session)
    await _tuned_row(session, "email_digest", digest_cap)

    await _migrate(session, MIGRATION.upgrade)

    for slot, floor in _FLOORS.items():
        created = await _row(session, slot)
        assert created is not None
        assert created["max_tokens"] == floor


@pytest.mark.asyncio
async def test_a_row_an_administrator_saved_is_kept(async_session: AsyncSession) -> None:
    session = async_session
    await _no_slots(session)
    await _tuned_row(session, "email_digest", 9000)
    await session.execute(
        text(
            "INSERT INTO llm_config_overrides (id, llm_type, max_tokens, created_at, updated_at) "
            "VALUES (:id, 'mail_analysis_sort', 7, now(), now())"
        ),
        {"id": uuid4()},
    )

    await _migrate(session, MIGRATION.upgrade)

    kept = await _row(session, "mail_analysis_sort")
    created = await _row(session, "mail_analysis_brief")
    assert kept is not None and created is not None
    assert (kept["max_tokens"], kept["model"]) == (7, None)
    assert created["model"] == "some-model"


@pytest.mark.asyncio
async def test_with_no_digest_row_they_start_on_the_response_s(
    async_session: AsyncSession,
) -> None:
    session = async_session
    await _no_slots(session)
    await _tuned_row(session, "response", 8000)

    await _migrate(session, MIGRATION.upgrade)

    for slot in _FLOORS:
        created = await _row(session, slot)
        assert created is not None
        assert (created["provider"], created["model"]) == ("anthropic", "some-model")


@pytest.mark.asyncio
async def test_with_neither_row_the_slots_stay_on_their_defaults(
    async_session: AsyncSession,
) -> None:
    session = async_session
    await _no_slots(session)

    await _migrate(session, MIGRATION.upgrade)

    for slot in _FLOORS:
        assert await _row(session, slot) is None


@pytest.mark.asyncio
async def test_the_downgrade_removes_the_slots_rows_alone(async_session: AsyncSession) -> None:
    session = async_session
    await _no_slots(session)
    await _tuned_row(session, "email_digest", 9000)
    await _migrate(session, MIGRATION.upgrade)

    await _migrate(session, MIGRATION.downgrade)

    for slot in _FLOORS:
        assert await _row(session, slot) is None
    assert await _row(session, "email_digest") is not None
