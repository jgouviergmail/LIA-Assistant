"""PostgreSQL admission orders live switches and releases locks before tool work."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from langchain_core.tools import StructuredTool
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.requests import Request

from src.core.config import settings
from src.core.context import request_tool_manifests_ctx
from src.core.tool_outcome import explicit_success
from src.domains.agents.effects import runtime
from src.domains.agents.effects.invocation import invoke_authorized
from src.domains.agents.places.catalogue_manifests import get_current_location_catalogue_manifest
from src.domains.agents.registry import AgentRegistry, agent_registry
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.semantic.plan_proof_scope import (
    effective_registry_proofs,
    plan_proof_config,
    plan_proof_scope,
    record_registry_proofs,
)
from src.domains.agents.semantic.registry_value_bindings import config_with_registry_bindings
from src.domains.agents.tools import tool_registry
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest
from src.domains.feature_switches import admission
from src.domains.skills import catalogue_manifests
from src.domains.system_settings.fence import lock_setting
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.system_settings.service import write_setting
from src.domains.users.models import AdminAuditLog
from src.infrastructure.database.session import get_db_context
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration
_KEY = SystemSettingKey.CAPABILITY_SKILLS_ENABLED


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[UUID]:
    """Own a disposable global switch; keep ordinary cache deliberately stale-positive."""
    identity = await commit_owner(async_engine, committed_user_ids)
    monkeypatch.setattr(settings, "skills_enabled", True)
    monkeypatch.setattr("src.domains.system_settings.service.invalidate_setting_cache", AsyncMock())
    monkeypatch.setattr(
        "src.domains.feature_switches.registry.read_setting", AsyncMock(return_value=True)
    )
    async with AsyncSession(async_engine) as db:
        assert await db.scalar(select(SystemSetting.id).where(SystemSetting.key == _KEY)) is None
    try:
        yield identity
    finally:
        async with AsyncSession(async_engine) as db:
            await db.execute(delete(SystemSetting).where(SystemSetting.key == _KEY))
            await db.execute(delete(AdminAuditLog).where(AdminAuditLog.admin_user_id == identity))
            await db.commit()


async def _write(db: AsyncSession, owner: UUID, enabled: bool) -> None:
    """The actual committing administrative transition, including its absent-row fence."""
    await write_setting(
        db,
        _KEY,
        enabled,
        action="test_capability_changed",
        admin_user_id=owner,
        request=Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)}),
        change_reason=None,
    )


@pytest.fixture
def bound_reader(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[StructuredTool, list[str]]]:
    """Real native manifest, registered gate and harmless body, retained across calls."""
    manifest = next(
        item
        for item in vars(catalogue_manifests).values()
        if isinstance(item, ToolManifest) and item.name == "read_skill_resource"
    )
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    runtime.reset_policy_cache()
    calls: list[str] = []

    async def body() -> dict[str, object]:
        calls.append("body")
        return {"success": True}

    bound = StructuredTool.from_function(
        coroutine=body, name=manifest.name, description="Safe read"
    )
    tool_registry.register_external_tool(bound)
    try:
        yield bound, calls
    finally:
        runtime.reset_policy_cache()


async def test_same_registered_instance_tracks_committed_off_on(
    async_engine: AsyncEngine, owner: UUID, bound_reader: tuple[StructuredTool, list[str]]
) -> None:
    """Stale positive cache and old binding do not outlive SQL withdrawal."""
    bound, calls = bound_reader
    assert explicit_success(await bound.ainvoke({}))
    async with AsyncSession(async_engine) as db:
        await _write(db, owner, False)
    refused = await bound.ainvoke({})
    assert not explicit_success(refused)
    assert refused["metadata"]["context"]["reason"] == "CAPABILITY_DISABLED"
    assert calls == ["body"]
    async with AsyncSession(async_engine) as db:
        await _write(db, owner, True)
    assert explicit_success(await bound.ainvoke({}))
    assert calls == ["body", "body"]


@pytest.mark.parametrize("cache_clock", ["valid", "expired", "malformed"])
async def test_off_on_requires_new_admission_but_permits_a_still_valid_cached_read(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch, cache_clock: str
) -> None:
    """Real store revisions fence a read, an administrative transition and its consumer."""
    source = replace(get_current_location_catalogue_manifest, binding_unit="skills")
    registry = AgentRegistry()
    registry.register_tool_manifest(source)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)
    token = request_tool_manifests_ctx.set([source, get_current_weather_catalogue_manifest])
    config = plan_proof_config({"metadata": {"user_id": str(owner)}})
    cards: dict[str, object] = {
        "location_generation": {
            "id": "location_generation",
            "type": "LOCATION",
            "payload": {"locality": "Bordeaux"},
            "meta": {
                "tool_name": source.name,
                "timestamp": datetime.now(UTC).isoformat(),
                "ttl_seconds": 600,
            },
        }
    }
    calls: list[str] = []

    cached = False

    async def read() -> dict[str, bool]:
        return {"success": True, "from_cache": cached}

    async def consume() -> None:
        calls.append("body")

    try:
        with plan_proof_scope(config) as window:
            result = await invoke_authorized(source.name, "read", read)
        record_registry_proofs(window, cards, result=result)
        before = effective_registry_proofs(config)
        assert before["location_generation"]["capability_revisions"] == {"skills": 0}
        bound = config_with_registry_bindings(
            config,
            cards,
            "get_current_weather_tool",
            {"location": "Bordeaux"},
            selected_sources={"location": "$registry.location_generation.locality"},
        )
        async with AsyncSession(async_engine) as db:
            await _write(db, owner, False)
            await _write(db, owner, True)
        with plan_proof_scope(bound), pytest.raises(ValueError, match="source"):
            await invoke_authorized("get_current_weather_tool", "read", consume)
        assert calls == []
        assert cards["location_generation"], "The historical card remains available"
        cached = True
        item = cards["location_generation"]
        assert isinstance(item, dict)
        meta = item["meta"]
        assert isinstance(meta, dict)
        if cache_clock == "expired":
            meta["timestamp"] = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
        elif cache_clock == "malformed":
            meta["timestamp"] = "unreadable"
        with plan_proof_scope(config) as refreshed:
            result = await invoke_authorized(source.name, "read", read)
        record_registry_proofs(refreshed, cards, result=result)
        assert effective_registry_proofs(config)["location_generation"]["capability_revisions"] == {
            "skills": 2
        }
        bound = config_with_registry_bindings(
            config,
            cards,
            "get_current_weather_tool",
            {"location": "Bordeaux"},
            selected_sources={"location": "$registry.location_generation.locality"},
        )
        with plan_proof_scope(bound):
            if cache_clock == "valid":
                await invoke_authorized("get_current_weather_tool", "read", consume)
            else:
                with pytest.raises(ValueError, match="source"):
                    await invoke_authorized("get_current_weather_tool", "read", consume)
        assert calls == (["body"] if cache_clock == "valid" else [])
    finally:
        request_tool_manifests_ctx.reset(token)


async def test_admission_waits_for_committed_withdrawal(
    async_engine: AsyncEngine,
    owner: UUID,
    bound_reader: tuple[StructuredTool, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An operator holding the exclusive fence wins before a new invocation is admitted."""
    bound, calls = bound_reader
    reading = asyncio.Event()

    async def observe_fence(
        db: AsyncSession, key: SystemSettingKey, *, shared: bool = False
    ) -> None:
        reading.set()
        await lock_setting(db, key, shared=shared)

    monkeypatch.setattr(admission, "lock_setting", observe_fence)
    async with AsyncSession(async_engine) as writer:
        await lock_setting(writer, _KEY)
        pending = asyncio.create_task(bound.ainvoke({}))
        try:
            await asyncio.wait_for(reading.wait(), timeout=5)
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(pending), timeout=0.1)
            assert calls == []
            await _write(writer, owner, False)
            assert not explicit_success(await asyncio.wait_for(pending, timeout=5))
            assert calls == []
        finally:
            if not pending.done():
                pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)


async def test_admission_releases_transaction_and_setting_fence_before_body(
    async_engine: AsyncEngine,
    owner: UUID,
    bound_reader: tuple[StructuredTool, list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An external body can wait while another session immediately changes its switch."""
    bound, _ = bound_reader
    owned_sessions: list[AsyncSession] = []

    @asynccontextmanager
    async def observed_context() -> AsyncIterator[AsyncSession]:
        async with get_db_context() as db:
            owned_sessions.append(db)
            yield db

    monkeypatch.setattr(admission, "get_db_context", observed_context)

    async def body() -> dict[str, object]:
        assert owned_sessions and not any(db.in_transaction() for db in owned_sessions)
        async with AsyncSession(async_engine) as writer:
            await writer.execute(text("SET LOCAL lock_timeout = '100ms'"))
            await _write(writer, owner, False)
        return {"success": True}

    # Rebuild only the controlled body, retaining actual registration and gate.
    checked = StructuredTool.from_function(coroutine=body, name=bound.name, description="Safe wait")
    tool_registry._install_effect_gate(checked)
    assert explicit_success(await checked.ainvoke({}))
    assert not explicit_success(await checked.ainvoke({}))
