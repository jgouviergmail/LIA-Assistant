"""Situated references require a current reading even without a name collision."""

import asyncio
import json
from collections.abc import AsyncIterator, Iterable, Iterator
from contextlib import asynccontextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Self
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from langchain_core.runnables import RunnableConfig
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.context import request_tool_manifests_ctx
from src.domains.agents.effects.invocation import invoke_authorized
from src.domains.agents.places.catalogue_manifests import get_current_location_catalogue_manifest
from src.domains.agents.registry import agent_registry, get_global_registry
from src.domains.agents.semantic import observation_clock, source_freshness
from src.domains.agents.semantic.argument_guard import guard_tool_arguments
from src.domains.agents.semantic.observation_clock import observation_bounds
from src.domains.agents.semantic.param_guard import config_with_binding_evidence
from src.domains.agents.semantic.plan_proof_scope import (
    plan_proof_config,
    plan_proof_scope,
    record_registry_proofs,
)
from src.domains.agents.semantic.registry_value_bindings import config_with_registry_bindings
from src.domains.agents.semantic.value_bindings import binding_scope_from_config
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest
from src.domains.feature_switches import admission
from src.domains.feature_switches.registry import CAPABILITY_SPECS, PlatformCapability
from src.domains.system_settings.models import SystemSetting

pytestmark = pytest.mark.unit
ACCOUNT = "situated-account"
ITEM = "location_situated"
REF = f"$registry.{ITEM}.locality"


class _AnHourLater(datetime):
    """The proofs' clock after a wait no TTL of these tests outlasts: no real sleep."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        return super().now(tz) + timedelta(hours=1)


@pytest.fixture(autouse=True)
def contracts(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(agent_registry, "_global_registry", agent_registry.AgentRegistry())
    token = request_tool_manifests_ctx.set(
        [get_current_location_catalogue_manifest, get_current_weather_catalogue_manifest]
    )
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _registry() -> dict[str, object]:
    return {
        ITEM: {
            "id": ITEM,
            "type": "LOCATION",
            "payload": {"locality": "Bordeaux"},
            "meta": {
                "tool_name": "get_current_location_tool",
                "timestamp": datetime.now(UTC).isoformat(),
                "ttl_seconds": 60,
            },
        }
    }


def _config() -> RunnableConfig:
    return plan_proof_config({"metadata": {"user_id": ACCOUNT}})


def _bound(config: RunnableConfig, registry: dict[str, object]) -> RunnableConfig:
    return config_with_registry_bindings(
        config,
        registry,
        "get_current_weather_tool",
        {"location": "Bordeaux"},
        selected_sources={"location": REF},
    )


async def _observed(registry: dict[str, object]) -> RunnableConfig:
    config = _config()

    async def read() -> dict[str, object]:
        return {"success": True}

    with plan_proof_scope(config) as window:
        result = await invoke_authorized("get_current_location_tool", "read", read)
    record_registry_proofs(window, registry, result=result)
    return config


def test_historical_card_without_current_read_is_declared_before_any_effect() -> None:
    registry = _registry()
    before = deepcopy(registry)
    _, _, sources = binding_scope_from_config(_bound(_config(), registry))
    assert sources[REF].status == "declared"
    assert registry == before


@pytest.mark.parametrize("damage", ["bool", "text", "negative", "future", "malformed", "naive"])
async def test_invalid_clock_metadata_cannot_supply_presence(damage: str) -> None:
    registry = _registry()
    item = registry[ITEM]
    assert isinstance(item, dict)
    meta = item["meta"]
    assert isinstance(meta, dict)
    if damage == "bool":
        meta["ttl_seconds"] = True
    elif damage == "text":
        meta["ttl_seconds"] = "60"
    elif damage == "negative":
        meta["ttl_seconds"] = -1
    elif damage == "future":
        meta["timestamp"] = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    elif damage == "malformed":
        meta["timestamp"] = "yesterday"
    else:
        meta["timestamp"] = "2026-11-30T12:00:00"
    config = await _observed(registry)
    assert binding_scope_from_config(_bound(config, registry))[2][REF].status == "declared"


@pytest.mark.parametrize("fresh", [False, True])
async def test_selected_reference_needs_proof_without_any_person_name(fresh: bool) -> None:
    registry = _registry()
    config = await _observed(registry) if fresh else _config()
    violation = await guard_tool_arguments(
        "get_current_weather_tool",
        {"location": "Bordeaux"},
        _bound(config, registry),
        person_names=(),
        request=None,
        execution_mode="pipeline",
    )
    assert (violation is None) is fresh


@pytest.mark.parametrize("field", ["account_id", "tool_name"])
async def test_a_proof_cannot_accredit_another_account_or_producer(field: str) -> None:
    registry = _registry()
    config = await _observed(registry)
    if field == "account_id":
        config["metadata"] = {"user_id": "other-account"}
    else:
        item = registry[ITEM]
        assert isinstance(item, dict)
        meta = item["meta"]
        assert isinstance(meta, dict)
        meta["tool_name"] = "get_location_copy_tool"
        # Keep a plausible output declaration, while changing only the producer identity.
        changed = replace(get_current_location_catalogue_manifest, name="get_location_copy_tool")
        request_tool_manifests_ctx.set(
            [
                get_current_location_catalogue_manifest,
                changed,
                get_current_weather_catalogue_manifest,
            ]
        )
    assert binding_scope_from_config(_bound(config, registry))[2][REF].status == "declared"


@pytest.mark.parametrize("off_on", [False, True])
async def test_source_generation_is_captured_before_read_and_reread_before_consumer(
    monkeypatch: pytest.MonkeyPatch, off_on: bool
) -> None:
    capability = PlatformCapability.BROWSER
    spec = CAPABILITY_SPECS[capability]
    monkeypatch.setattr(settings, spec.env_flag, True)
    source = replace(get_current_location_catalogue_manifest, agent=next(iter(spec.agents)))
    get_global_registry().register_tool_manifest(source, override=True)
    request_tool_manifests_ctx.set([source, get_current_weather_catalogue_manifest])
    setting = SystemSetting(key=spec.setting_key, value="true", revision=3)
    db = AsyncSession()
    scalar = AsyncMock(return_value=setting)
    monkeypatch.setattr(db, "scalar", scalar)
    monkeypatch.setattr(admission, "lock_setting", AsyncMock())
    open_sessions: list[bool] = []

    @asynccontextmanager
    async def owned() -> AsyncIterator[AsyncSession]:
        open_sessions.append(True)
        try:
            yield db
        finally:
            open_sessions.pop()
            await db.close()

    monkeypatch.setattr(admission, "get_db_context", owned)
    registry = _registry()
    config = _config()

    async def read() -> dict[str, bool]:
        assert not open_sessions, "Admission must release its transaction before provider work"
        return {"success": True}

    with plan_proof_scope(config) as window:
        result = await invoke_authorized(source.name, "read", read)
    record_registry_proofs(window, registry, result=result)
    if off_on:
        setting.revision += 2
    violation = await guard_tool_arguments(
        "get_current_weather_tool",
        {"location": "Bordeaux"},
        _bound(config, registry),
        person_names=(),
        request=None,
        execution_mode="pipeline",
    )
    assert (violation is not None) is off_on
    assert not open_sessions

    if not off_on:
        # The operator changes the source after the semantic guard, before the real act.
        bound = _bound(config, registry)
        setting.revision += 2
        calls: list[str] = []

        async def consumer() -> None:
            calls.append("body")

        with plan_proof_scope(bound), pytest.raises(ValueError, match="source"):
            await invoke_authorized("get_current_weather_tool", "read", consumer)
        assert not calls


async def test_expiry_during_hitl_wait_is_checked_again_at_the_consumer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = _registry()
    item = registry[ITEM]
    assert isinstance(item, dict)
    meta = item["meta"]
    assert isinstance(meta, dict)
    meta["ttl_seconds"] = 60
    config = _bound(await _observed(registry), registry)
    # The same proof survives a JSON checkpoint, but elapsed TTL does not stop at HITL.
    resumed: RunnableConfig = json.loads(json.dumps(config))
    assert binding_scope_from_config(resumed)[2][REF].status == "present"

    async def consumed() -> object:
        return await guard_tool_arguments(
            "get_current_weather_tool",
            {"location": "Bordeaux"},
            resumed,
            person_names=(),
            request=None,
            execution_mode="react",
        )

    assert await consumed() is None, "the proof is current before the wait"
    monkeypatch.setattr(observation_clock, "datetime", _AnHourLater)
    assert await consumed() is not None


def test_ttl_is_elapsed_time_even_when_source_timezone_changes_its_clock() -> None:
    observed = datetime(2026, 10, 25, 1, 30, tzinfo=ZoneInfo("Europe/Paris"))
    bounds = observation_bounds({"timestamp": observed, "ttl_seconds": 7200})
    assert bounds is not None and bounds[1] is not None
    duration = datetime.fromisoformat(bounds[1]) - observed.astimezone(UTC)
    assert duration.total_seconds() == 7200


async def test_a_later_read_of_the_same_item_cannot_reaccredit_the_previous_value() -> None:
    registry = _registry()
    config = await _observed(registry)
    bound = _bound(config, registry)
    item = registry[ITEM]
    assert isinstance(item, dict)
    item["payload"] = {"locality": "Lyon"}

    async def read() -> dict[str, bool]:
        return {"success": True}

    with plan_proof_scope(config) as window:
        result = await invoke_authorized("get_current_location_tool", "read", read)
    record_registry_proofs(window, registry, result=result)
    violation = await guard_tool_arguments(
        "get_current_weather_tool",
        {"location": "Bordeaux"},
        bound,
        person_names=(),
        request=None,
        execution_mode="pipeline",
    )
    assert violation is not None
    # The latest value and its own observation are still usable.
    latest = config_with_registry_bindings(
        config,
        registry,
        "get_current_weather_tool",
        {"location": "Lyon"},
        selected_sources={"location": REF},
    )
    assert (
        await guard_tool_arguments(
            "get_current_weather_tool",
            {"location": "Lyon"},
            latest,
            person_names=(),
            request=None,
            execution_mode="pipeline",
        )
        is None
    )


async def test_effect_during_source_revalidation_withdraws_waiting_arguments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = _registry()
    config = await _observed(registry)
    bound = _bound(config, registry)
    entered, release = asyncio.Event(), asyncio.Event()
    calls = 0

    async def delayed_authority(capabilities: Iterable[PlatformCapability]) -> dict[str, int]:
        nonlocal calls
        calls += 1
        if calls == 1:
            entered.set()
            await release.wait()
        return {}

    async def effect() -> dict[str, bool]:
        return {"success": True}

    monkeypatch.setattr(source_freshness, "require_capabilities_fresh_owned", delayed_authority)
    pending = asyncio.create_task(
        guard_tool_arguments(
            "get_current_weather_tool",
            {"location": "Bordeaux"},
            bound,
            person_names=(),
            request=None,
            execution_mode="pipeline",
        )
    )
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        with plan_proof_scope(config):
            await invoke_authorized("draft:task", "confirm", effect)
        release.set()
        assert await asyncio.wait_for(pending, timeout=2) is not None
    finally:
        release.set()
        if not pending.done():
            pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)


async def test_new_turn_cannot_restore_an_inherited_private_clock_from_config() -> None:
    registry = _registry()
    previous = _bound(await _observed(registry), registry)
    restarted = config_with_binding_evidence(previous, {})
    rebound = _bound(restarted, registry)
    assert binding_scope_from_config(rebound)[2][REF].status == "declared"


async def test_actual_invocation_refuses_a_selected_source_without_positive_binding() -> None:
    bound = _bound(_config(), _registry())
    calls: list[str] = []

    async def body() -> None:
        calls.append("body")

    with plan_proof_scope(bound), pytest.raises(ValueError, match="source"):
        await invoke_authorized("get_current_weather_tool", "read", body)
    assert not calls
