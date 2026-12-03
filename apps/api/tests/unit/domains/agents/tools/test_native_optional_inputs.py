"""Optional native inputs match the public callable and preserve account ownership."""

from collections.abc import Iterator
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from langchain_core.tools import StructuredTool
from langgraph.store.memory import InMemoryStore
from pydantic import ValidationError

from src.domains.agents.telephony.catalogue_manifests import call_me_catalogue_manifest
from src.domains.agents.tools import application_weather_alert_tools as alerts
from src.domains.agents.tools import telephony_self_tools as calls
from src.domains.agents.tools import telephony_tools as third_party
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.telephony.identity import PhoneIdentity
from src.domains.telephony.service import InitiateCallResult
from src.domains.weather_alerts.schemas import WeatherAlertsOverviewResponse
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


def _native(value: object) -> StructuredTool:
    """Read the real decorated tool despite the decorator's legacy callable hint."""
    assert isinstance(value, StructuredTool)
    return value


@pytest.fixture
def dial() -> Iterator[AsyncMock]:
    transport = AsyncMock(return_value=InitiateCallResult(status="placed", call_id=uuid4()))
    identity = PhoneIdentity(
        phone_number="+33612345678",
        verified=True,
        verified_at=None,
        rich_context_enabled=False,
        disabled_domains=(),
        call_mode="direct",
        live_available=False,
        live_unavailable_reason="callback_not_public",
    )
    with (
        patch.object(calls, "_telephony_connector_active", AsyncMock(return_value=True)),
        patch.object(calls, "_owner_identity", AsyncMock(return_value=identity)),
        patch.object(calls, "_initiate_owner_call", transport),
        patch(
            "src.domains.agents.tools.runtime_helpers.get_user_preferences",
            AsyncMock(return_value=("Asia/Tokyo", "en", "en-US")),
        ),
    ):
        yield transport


@pytest.mark.parametrize(
    "arguments,purpose",
    [
        ({}, ""),
        ({"objective": ""}, ""),
        ({"objective": "   "}, ""),
        ({"objective": "  review the week  "}, "review the week"),
    ],
)
async def test_owner_call_omission_and_empty_purpose_reach_the_verified_owner(
    dial: AsyncMock, arguments: dict[str, object], purpose: str
) -> None:
    user = uuid4()
    invocation: dict[str, object] = {
        "runtime": make_tool_runtime(user_id=user, store=InMemoryStore(), state={}),
        **arguments,
    }
    result = await _native(calls.call_me_tool).ainvoke(invocation)
    assert isinstance(result, UnifiedToolOutput) and result.success
    dial.assert_awaited_once()
    assert dial.call_args.kwargs["objective"] == purpose
    assert dial.call_args.kwargs["user_id"] == user
    assert dial.call_args.kwargs["callee_phone"] == "+33612345678"
    assert dial.call_args.kwargs["timezone"] == "Asia/Tokyo"


def _objective_limit() -> int:
    parameter = next(p for p in call_me_catalogue_manifest.parameters if p.name == "objective")
    value = next(c.value for c in parameter.constraints if c.kind == "max_length")
    assert isinstance(value, int)
    return value


@pytest.mark.parametrize("wrong", [123, None, []])
async def test_owner_call_rejects_wrong_purpose_types_before_dial(
    dial: AsyncMock, wrong: object
) -> None:
    with pytest.raises(ValidationError):
        await _native(calls.call_me_tool).ainvoke(
            {"runtime": make_tool_runtime(store=InMemoryStore(), state={}), "objective": wrong}
        )
    dial.assert_not_awaited()


async def test_owner_call_enforces_the_length_it_publishes(dial: AsyncMock) -> None:
    with pytest.raises(ValidationError):
        await _native(calls.call_me_tool).ainvoke(
            {
                "runtime": make_tool_runtime(store=InMemoryStore(), state={}),
                "objective": "x" * (_objective_limit() + 1),
            }
        )
    dial.assert_not_awaited()


@pytest.mark.parametrize("purpose", ["", "x" * (_objective_limit() + 1)])
async def test_third_party_call_enforces_its_required_bounded_purpose(purpose: str) -> None:
    prepared = AsyncMock(
        return_value=UnifiedToolOutput.data_success(message="draft", structured_data={})
    )
    with (
        patch.object(third_party, "_build_place_phone_call_output", prepared),
        patch(
            "src.domains.agents.tools.runtime_helpers.get_user_preferences",
            AsyncMock(return_value=("UTC", "en", "en-US")),
        ),
    ):
        with pytest.raises(ValidationError):
            await _native(third_party.place_phone_call_tool).ainvoke(
                {
                    "runtime": make_tool_runtime(store=InMemoryStore(), state={}),
                    "contact": "+33612345678",
                    "objective": purpose,
                }
            )
    prepared.assert_not_awaited()


@pytest.mark.parametrize("owner", [False, True])
async def test_direct_native_phone_call_checks_the_public_bound_before_service(owner: bool) -> None:
    module = calls if owner else third_party
    tool = calls.call_me_tool if owner else third_party.place_phone_call_tool
    assert isinstance(tool, StructuredTool) and tool.coroutine is not None
    prepared = AsyncMock(
        return_value=UnifiedToolOutput.data_success(message="unreached", structured_data={})
    )
    arguments: dict[str, object] = {
        "runtime": make_tool_runtime(store=InMemoryStore(), state={}),
        "objective": "x" * (_objective_limit() + 1),
    }
    if not owner:
        arguments["contact"] = "+33612345678"
    with (
        patch.object(
            module, "_build_call_me_output" if owner else "_build_place_phone_call_output", prepared
        ),
        patch(
            "src.domains.agents.tools.runtime_helpers.get_user_preferences",
            AsyncMock(return_value=("UTC", "en", "en-US")),
        ),
    ):
        result = await tool.coroutine(**arguments)
    assert isinstance(result, UnifiedToolOutput) and not result.success
    assert result.error_code == "INVALID_INPUT"
    prepared.assert_not_awaited()


@pytest.fixture
def overview() -> Iterator[tuple[AsyncMock, object]]:
    response = WeatherAlertsOverviewResponse.model_validate(
        {
            "preferences": {
                "enabled": False,
                "official_level": "severe",
                "notify_start_hour": 8,
                "notify_end_hour": 21,
            },
            "rules": [],
            "max_rules": 1,
            "name_max_length": 1,
            "metrics": [],
            "presets": [],
            "position": "unknown",
            "home": "unknown",
        }
    )
    reader = AsyncMock(return_value=response)
    session = object()
    context = MagicMock()
    context.return_value.__aenter__ = AsyncMock(return_value=session)
    context.return_value.__aexit__ = AsyncMock(return_value=False)
    with (
        patch.object(alerts, "get_db_context", context),
        patch.object(alerts, "read_weather_alerts", reader),
    ):
        yield reader, session


@pytest.mark.parametrize("arguments", [{}, {"query": {}}, {"query": None}])
async def test_weather_alert_empty_query_keeps_the_authenticated_owner(
    overview: tuple[AsyncMock, object], arguments: dict[str, object]
) -> None:
    user = UUID(int=77)
    invocation: dict[str, object] = {
        "runtime": make_tool_runtime(user_id=user, store=InMemoryStore(), state={}),
        **arguments,
    }
    result = await _native(alerts.get_lia_weather_alerts_tool).ainvoke(invocation)
    assert isinstance(result, UnifiedToolOutput) and result.success
    overview[0].assert_awaited_once_with(overview[1], user)


@pytest.mark.parametrize(
    "query", [{"user_id": str(UUID(int=99))}, {"rule_id": "one"}, {"unexpected": True}]
)
async def test_weather_alert_query_cannot_smuggle_a_selector(
    overview: tuple[AsyncMock, object], query: dict[str, object]
) -> None:
    with pytest.raises(ValidationError):
        await _native(alerts.get_lia_weather_alerts_tool).ainvoke(
            {"runtime": make_tool_runtime(store=InMemoryStore(), state={}), "query": query}
        )
    overview[0].assert_not_awaited()


@pytest.mark.parametrize("query", [{"user_id": str(UUID(int=99))}, [], "", False, 0])
async def test_direct_native_weather_query_is_validated_before_read(
    overview: tuple[AsyncMock, object], query: object
) -> None:
    tool = alerts.get_lia_weather_alerts_tool
    assert isinstance(tool, StructuredTool) and tool.coroutine is not None
    result = await tool.coroutine(
        runtime=make_tool_runtime(store=InMemoryStore(), state={}), query=query
    )
    assert isinstance(result, UnifiedToolOutput) and not result.success
    assert result.error_code == "INVALID_INPUT"
    overview[0].assert_not_awaited()
