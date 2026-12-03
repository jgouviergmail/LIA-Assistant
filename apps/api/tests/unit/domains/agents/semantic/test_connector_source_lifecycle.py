"""The actual connector read keeps its account through situated consumption."""

import json
from collections.abc import Iterator
from typing import Literal
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from langchain_core.runnables import RunnableConfig

from src.core.content_source import content_source_binding
from src.core.context import request_tool_manifests_ctx
from src.domains.agents.calendar.catalogue_manifests import get_events_catalogue_manifest
from src.domains.agents.effects.invocation import invoke_authorized
from src.domains.agents.registry import agent_registry
from src.domains.agents.semantic.argument_guard import guard_tool_arguments
from src.domains.agents.semantic.plan_proof_scope import (
    effective_registry_proofs,
    plan_proof_config,
    plan_proof_scope,
    record_registry_proofs,
)
from src.domains.agents.semantic.registry_value_bindings import config_with_registry_bindings
from src.domains.agents.tools.calendar_tools import SearchEventsTool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.weather.catalogue_manifests import get_current_weather_catalogue_manifest
from src.domains.connectors.clients.google_calendar_client import GoogleCalendarClient
from src.domains.connectors.clients.microsoft_calendar_client import MicrosoftCalendarClient
from src.domains.connectors.models import Connector, ConnectorStatus
from src.domains.connectors.oauth_bulk import scopes_for_connector
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService
from tests.helpers.connector_source_authority import install_connector_authority
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def catalogue(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    registry = agent_registry.AgentRegistry()
    manifests = [get_events_catalogue_manifest, get_current_weather_catalogue_manifest]
    for manifest in manifests:
        registry.register_tool_manifest(manifest)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)
    token = request_tool_manifests_ctx.set(manifests)
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


@pytest.mark.parametrize("mode", ["pipeline", "react"])
@pytest.mark.parametrize(
    "scenario,after_guard",
    [
        ("stable", False),
        ("token", False),
        ("swapped", False),
        ("swapped", True),
        ("unbound", False),
        ("provider", False),
        ("provider", True),
        ("permissions", False),
        ("preferences", False),
        ("wrong_owner", False),
    ],
)
async def test_actual_connector_read_account_survives_until_consumer(
    monkeypatch: pytest.MonkeyPatch,
    mode: Literal["pipeline", "react"],
    scenario: str,
    after_guard: bool,
) -> None:
    owner, account_a, account_b = uuid4(), uuid4(), uuid4()
    original_binding = None if scenario == "unbound" else str(account_a)
    first = MicrosoftCalendarClient(
        uuid4() if scenario == "wrong_owner" else owner,
        ConnectorCredentials(access_token="token-a", account_binding=original_binding),
        DetachedConnectorService(),
    )
    replacement_class = GoogleCalendarClient if scenario == "provider" else MicrosoftCalendarClient
    replacement = replacement_class(
        owner,
        ConnectorCredentials(
            access_token="token-b",
            account_binding=str(account_b if scenario == "swapped" else account_a),
        ),
        DetachedConnectorService(),
    )
    current: MicrosoftCalendarClient | GoogleCalendarClient = first

    def current_row() -> Connector:
        return Connector(
            user_id=owner,
            connector_type=current.connector_type,
            status=ConnectorStatus.ACTIVE,
            scopes=(
                []
                if scenario == "permissions" and current is replacement
                else list(scopes_for_connector(current.connector_type))
            ),
            oauth_grant_id=UUID(current.credentials.account_binding or str(account_a)),
            credentials_encrypted="not-read-for-a-grant",
            preferences_encrypted=(
                "changed" if scenario == "preferences" and current is replacement else None
            ),
        )

    sessions = install_connector_authority(monkeypatch, current_row)
    transport = AsyncMock(
        return_value={
            "value": [
                {
                    "id": "same-event-id",
                    "subject": "Meeting",
                    "location": {
                        "displayName": "Room",
                        "address": {
                            "street": "12 rue du Test",
                            "city": "Nancy",
                        },
                    },
                }
            ]
        }
    )
    monkeypatch.setattr(first, "_make_request", transport)
    deps = MagicMock()
    service = MagicMock()
    service.get_connector_credentials = AsyncMock(return_value=first.credentials)
    deps.get_connector_service = AsyncMock(return_value=service)
    deps.get_or_create_client = AsyncMock(return_value=first)
    tool = SearchEventsTool()
    monkeypatch.setattr(tool, "_get_deps_or_fallback", lambda runtime: (True, deps))
    monkeypatch.setattr(
        tool, "_resolve_category_provider", AsyncMock(return_value=(first.connector_type, None))
    )
    monkeypatch.setattr(tool, "get_user_preferences_safe", AsyncMock(return_value=("UTC", "en")))
    monkeypatch.setattr(
        "src.domains.agents.tools.calendar_tools.get_user_preferences",
        AsyncMock(return_value=("UTC", "en", None)),
    )
    monkeypatch.setattr(
        "src.domains.agents.tools.calendar_tools.resolve_calendar_name",
        AsyncMock(return_value="calendar-a"),
    )

    async def no_labels(output: UnifiedToolOutput, **kwargs: object) -> UnifiedToolOutput:
        return output

    monkeypatch.setattr(
        "src.domains.agents.services.qualification.publication.qualify_tool_output", no_labels
    )
    config: RunnableConfig = plan_proof_config({"metadata": {"user_id": str(owner)}})

    async def read() -> UnifiedToolOutput:
        output = await tool.execute(
            make_tool_runtime(user_id=owner, store=MagicMock()), calendar_id="calendar-a"
        )
        assert isinstance(output, UnifiedToolOutput) and output.success
        return output

    try:
        with plan_proof_scope(config) as window:
            output = await invoke_authorized("get_events_tool", "read", read)
        record_registry_proofs(window, output.registry_updates, result=output)
        transport.assert_awaited_once()
        item_id, item = next(iter(output.registry_updates.items()))
        assert item.payload["calendar_id"] == "calendar-a"
        args = {"location": item.payload["location_address"]}
        bound = config_with_registry_bindings(
            config,
            output.registry_updates,
            "get_current_weather_tool",
            args,
            selected_sources={"location": f"$registry.{item_id}.location_address"},
        )
        serialized = json.dumps(bound)
        assert "token-a" not in serialized and "token-b" not in serialized
        bound = json.loads(serialized)
        if not after_guard and scenario != "stable":
            current = replacement
        violation = await guard_tool_arguments(
            "get_current_weather_tool",
            args,
            bound,
            person_names=(),
            request=None,
            execution_mode=mode,
        )
        if after_guard:
            assert violation is None
            current = replacement
        calls: list[str] = []

        async def weather() -> None:
            for db in sessions:
                db.close.assert_awaited_once()
            calls.append("admitted")

        refused_at_final = False
        if violation is None:
            try:
                with plan_proof_scope(bound):
                    await invoke_authorized("get_current_weather_tool", "read", weather)
            except ValueError:
                refused_at_final = True
        expected_refusal = scenario in {
            "swapped",
            "unbound",
            "provider",
            "permissions",
            "wrong_owner",
        }
        assert (violation is not None or refused_at_final) is expected_refusal
        assert bool(calls) is (not expected_refusal)
        # The account hash belongs to checkpoint authority, never the model payload.
        binding = content_source_binding(first)
        if binding:
            assert binding not in json.dumps(output.structured_data)
            assert binding not in output.to_llm_message()
        assert effective_registry_proofs(config)
    finally:
        await first.close()
        await replacement.close()
