"""Saving a live connector's settings holds no lock while the provider judges them (ADR-304).

The save used to lock the account and the connector, then read the API key and probe the
provider before it wrote. Reading the key stamps « last used » on that same connector row
from a session of its own (``connectors/api_key_use.py``): the save waited on itself until
the stamp's bound, on EVERY save, and each one counted a ``lock_timeout`` (production,
2026-12-26). And whoever wrote the account or the connector meanwhile waited as long as
the vendor took to answer.

Every row here is really committed: a lock only exists between two connections.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from src.core.security import encrypt_data
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.live.connector_service import LiveConnectorService
from src.domains.live.model_settings import LiveModelSettings, write_models
from src.domains.live.preferences import LivePreferences
from src.domains.live.schemas import LiveConnectorSettings
from src.domains.users.models import User
from src.infrastructure.observability.metrics_database import db_bound_reached_total

pytestmark = pytest.mark.integration

Maker = async_sessionmaker[AsyncSession]


def _lock_timeouts() -> float:
    return float(db_bound_reached_total.labels(bound="lock_timeout")._value.get())


@pytest_asyncio.fixture
async def saved(async_engine: AsyncEngine) -> AsyncIterator[tuple[Maker, UUID, UUID]]:
    """A committed account with an active Fish Audio connector, removed at the end."""
    maker = async_sessionmaker(async_engine, expire_on_commit=False)
    actor = User(
        id=uuid4(),
        email=f"live-lock-{uuid4().hex}@example.test",
        is_active=True,
        is_verified=True,
        live_preferences=LivePreferences(provider="fishaudio").model_dump(),
    )
    connector = Connector(
        id=uuid4(),
        user_id=actor.id,
        connector_type=ConnectorType.FISHAUDIO_LIVE,
        status=ConnectorStatus.ACTIVE,
        scopes=[],
        credentials_encrypted=encrypt_data(json.dumps({"api_key": "k" * 32})),
        connector_metadata=write_models(
            None,
            "agent",
            LiveModelSettings(voice="first", idle_timeout_seconds=60, session_max_minutes=10),
        ),
    )
    actor_id, connector_id = UUID(str(actor.id)), UUID(str(connector.id))
    async with maker() as setup:
        setup.add(actor)
        await setup.flush()
        setup.add(connector)
        await setup.commit()
    yield maker, actor_id, connector_id
    async with maker() as cleanup:
        await cleanup.execute(delete(User).where(User.id == actor_id))
        await cleanup.commit()


async def test_a_save_never_waits_on_itself_and_locks_nothing_during_the_probe(
    saved: tuple[Maker, UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    maker, actor_id, connector_id = saved
    free: list[str] = []

    async def probe(*_args: Any, **_kwargs: Any) -> None:
        # What any other request meets while the vendor answers.
        async with maker() as other:
            for name, statement in (
                ("account", select(User.id).where(User.id == actor_id)),
                ("connector", select(Connector.id).where(Connector.id == connector_id)),
            ):
                await other.execute(statement.with_for_update(nowait=True))
                free.append(name)
            await other.rollback()

    monkeypatch.setattr(LiveConnectorService, "_check_choice", probe)
    before = _lock_timeouts()
    async with maker() as db:
        user = await db.get(User, actor_id)
        assert user is not None
        await LiveConnectorService(db).update_connector_settings(
            user,
            "fishaudio",
            LiveConnectorSettings(
                model="agent", voice="second", idle_timeout_seconds=60, session_max_minutes=10
            ),
            language="fr",
        )

    assert _lock_timeouts() == before
    assert free == ["account", "connector"]
    async with maker() as verify:
        row = await verify.get(Connector, connector_id)
        assert row is not None and row.connector_metadata is not None
        assert row.connector_metadata["models"]["agent"]["voice"] == "second"
        # The stamp taken while the vendor was asked survives the save.
        assert "last_used_at" in row.connector_metadata
