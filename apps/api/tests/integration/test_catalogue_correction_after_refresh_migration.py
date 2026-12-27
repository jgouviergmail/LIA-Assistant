"""The catalogue correction after a snapshot refresh, executed on a real PostgreSQL.

The upgrade is one function taking a connection, so this test runs the SAME statements, against
registry entries read as they were measured: what the correction writes, what it leaves to a
human, which retired model it stops offering, everything on an instance that keeps one
offered, and that a second run writes nothing.

It runs the NEWEST correction on disk: the one the next refresh calls for is a copy of it
(``task llm:catalogue:correct``), proven here the day it is written.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Iterator
from datetime import date
from types import ModuleType
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from scripts.llm_catalogue.write_correction import VERSIONS, last_correction
from src.core.config import settings
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.llm.models import LLMCapabilityProvenanceEnum, LLMModel, LLMProviderEnum
from src.domains.llm_config.models import LLMConfigOverride
from src.domains.users.models import User
from tests.helpers.catalogue_snapshot import reading_measured_snapshot
from tests.helpers.llm_helpers import ensure_llm_model_async

pytestmark = pytest.mark.integration


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "catalogue_correction_after_refresh", last_correction(VERSIONS)
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load()

#: The day the examples were measured (``tests/unit/.../test_correction_plan.py``).
TODAY = date(2026, 8, 24)
#: A model both registries knew, whose row still carries the column defaults.
UNCURATED = "gpt-5.2"
#: A model whose vendor announced a retirement date that was still ahead.
ANNOUNCED = ("claude-opus-4-6", LLMProviderEnum.anthropic, date(2027, 2, 5))
#: A model whose vendor's date had passed, uncontradicted.
RETIRED = ("gemini-2.0-flash", LLMProviderEnum.gemini)


@pytest.fixture(autouse=True)
def measured_snapshot() -> Iterator[None]:
    """Read the registries as they were when the examples were measured."""
    with reading_measured_snapshot():
        yield


@pytest.fixture(autouse=True)
def an_instance_that_names_nothing_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    """No failover chain of its own: each test sets what its instance names."""
    monkeypatch.setattr(settings, "fallback_models", "")


async def _row(
    session: AsyncSession,
    name: str,
    provider: LLMProviderEnum = LLMProviderEnum.openai,
    *,
    provenance: LLMCapabilityProvenanceEnum = LLMCapabilityProvenanceEnum.declared,
    is_active: bool = True,
) -> None:
    model = await ensure_llm_model_async(session, name, provider)
    model.capability_provenance = provenance
    model.is_active = is_active
    await session.commit()


async def _upgrade(session: AsyncSession) -> object:
    """The upgrade's own function, on the synchronous connection a migration works with."""

    def run(sync_session: Session) -> object:
        return MIGRATION.correct(sync_session.connection(), today=TODAY)

    outcome = await session.run_sync(run)
    await session.commit()
    session.expire_all()
    return outcome


async def _read(session: AsyncSession, name: str) -> LLMModel:
    model = await session.scalar(select(LLMModel).where(LLMModel.model_name == name))
    assert model is not None
    return model


def _nothing_written(outcome: object) -> bool:
    return outcome == MIGRATION.Outcome(
        rows=getattr(outcome, "rows", -1),
        corrected=0,
        promoted=0,
        stamped=0,
        deactivated=(),
        kept_because_referenced=(),
    )


@pytest.mark.asyncio
async def test_an_uncurated_row_takes_the_registries_figures_and_says_so(
    async_session: AsyncSession,
) -> None:
    await _row(async_session, UNCURATED)

    outcome = await _upgrade(async_session)

    row = await _read(async_session, UNCURATED)
    assert (row.max_input_tokens, row.supports_vision) == (272_000, True)
    assert row.capability_provenance is LLMCapabilityProvenanceEnum.imported
    assert outcome == MIGRATION.Outcome(
        rows=1, corrected=1, promoted=0, stamped=0, deactivated=(), kept_because_referenced=()
    )


@pytest.mark.asyncio
async def test_a_row_a_human_curated_keeps_its_figures_and_takes_the_announced_date(
    async_session: AsyncSession,
) -> None:
    name, provider, announced = ANNOUNCED
    await _row(async_session, name, provider, provenance=LLMCapabilityProvenanceEnum.verified)
    before = await _read(async_session, name)
    figures = (before.max_input_tokens, before.max_output_tokens, before.supports_vision)

    outcome = await _upgrade(async_session)

    row = await _read(async_session, name)
    assert (row.max_input_tokens, row.max_output_tokens, row.supports_vision) == figures
    assert row.capability_provenance is LLMCapabilityProvenanceEnum.verified
    assert row.deprecation_date == announced
    assert outcome == MIGRATION.Outcome(
        rows=1, corrected=0, promoted=0, stamped=1, deactivated=(), kept_because_referenced=()
    )


@pytest.mark.asyncio
async def test_a_retired_model_nothing_names_stops_being_offered(
    async_session: AsyncSession,
) -> None:
    name, provider = RETIRED
    await _row(async_session, name, provider)

    outcome = await _upgrade(async_session)

    assert (await _read(async_session, name)).is_active is False
    assert getattr(outcome, "deactivated", None) == (name,)
    assert getattr(outcome, "kept_because_referenced", None) == ()


@pytest.mark.asyncio
async def test_a_retired_model_a_slot_is_configured_on_stays_offered(
    async_session: AsyncSession,
) -> None:
    name, provider = RETIRED
    await _row(async_session, name, provider)
    async_session.add(LLMConfigOverride(llm_type="response", provider="gemini", model=name))
    await async_session.commit()

    outcome = await _upgrade(async_session)

    assert (await _read(async_session, name)).is_active is True
    assert getattr(outcome, "deactivated", None) == ()
    assert getattr(outcome, "kept_because_referenced", None) == (name,)


async def _connector(session: AsyncSession, metadata: dict[str, object] | None) -> None:
    """A person's own live connector, carrying whatever its settings hold."""
    user = User(
        email=f"catalogue-{uuid4().hex}@example.com",
        hashed_password="x",
        is_active=True,
        is_verified=True,
    )
    session.add(user)
    await session.flush()
    session.add(
        Connector(
            user_id=user.id,
            connector_type=ConnectorType.GEMINI_LIVE,
            status=ConnectorStatus.ACTIVE,
            scopes=[],
            credentials_encrypted="not-read-here",
            connector_metadata=metadata,
        )
    )
    await session.commit()


@pytest.mark.asyncio
async def test_a_retired_model_a_person_chose_on_their_connector_stays_offered(
    async_session: AsyncSession,
) -> None:
    """Its row says whether their live conversation offers the camera: gone, it goes silently."""
    name, provider = RETIRED
    await _row(async_session, name, provider)
    await _connector(async_session, {"model": name, "models": {name: {"voice": "a-voice"}}})

    outcome = await _upgrade(async_session)

    assert (await _read(async_session, name)).is_active is True
    assert getattr(outcome, "deactivated", None) == ()
    assert getattr(outcome, "kept_because_referenced", None) == (name,)


@pytest.mark.asyncio
async def test_a_connector_that_names_no_model_keeps_nothing_offered(
    async_session: AsyncSession,
) -> None:
    """Most connectors carry no model, and some no settings at all."""
    name, provider = RETIRED
    await _row(async_session, name, provider)
    for metadata in ({"agent_config_hash": "of-another-kind"}, {}, None):
        await _connector(async_session, metadata)

    outcome = await _upgrade(async_session)

    assert (await _read(async_session, name)).is_active is False
    assert getattr(outcome, "deactivated", None) == (name,)


@pytest.mark.asyncio
async def test_a_retired_model_the_instance_s_failover_chain_names_stays_offered(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The chain the instance's environment sets, whatever the code defaults to."""
    name, provider = RETIRED
    await _row(async_session, name, provider)
    monkeypatch.setattr(settings, "fallback_models", f"some-other-model, {name}")

    outcome = await _upgrade(async_session)

    assert (await _read(async_session, name)).is_active is True
    assert getattr(outcome, "kept_because_referenced", None) == (name,)


@pytest.mark.asyncio
async def test_a_retired_model_an_environment_variable_pins_stays_offered(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, provider = RETIRED
    await _row(async_session, name, provider)
    monkeypatch.setenv("SOME_DOMAIN_AGENT_MODEL", name)

    outcome = await _upgrade(async_session)

    assert (await _read(async_session, name)).is_active is True
    assert getattr(outcome, "kept_because_referenced", None) == (name,)


@pytest.mark.asyncio
async def test_a_row_an_operator_switched_off_is_neither_corrected_nor_offered_again(
    async_session: AsyncSession,
) -> None:
    await _row(async_session, UNCURATED, is_active=False)

    assert _nothing_written(await _upgrade(async_session))

    row = await _read(async_session, UNCURATED)
    assert row.is_active is False
    assert row.capability_provenance is LLMCapabilityProvenanceEnum.declared


@pytest.mark.asyncio
async def test_a_second_run_writes_nothing(async_session: AsyncSession) -> None:
    await _row(async_session, UNCURATED)
    await _row(async_session, *RETIRED)
    first = await _upgrade(async_session)
    # The retired row is uncurated too: it takes its figures and its date, then leaves.
    assert first == MIGRATION.Outcome(
        rows=2,
        corrected=2,
        promoted=0,
        stamped=1,
        deactivated=(RETIRED[0],),
        kept_because_referenced=(),
    )

    second = await _upgrade(async_session)

    assert _nothing_written(second)
    assert getattr(second, "rows", None) == 1


@pytest.mark.asyncio
async def test_an_instance_with_no_catalogue_is_left_alone(async_session: AsyncSession) -> None:
    assert _nothing_written(await _upgrade(async_session))

    assert await async_session.scalar(text("SELECT count(*) FROM llm_models")) == 0
