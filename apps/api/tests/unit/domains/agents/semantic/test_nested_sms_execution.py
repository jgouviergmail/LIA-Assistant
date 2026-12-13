"""A chosen second SMS travels through the real Pipeline and registered wrapper."""

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from langgraph.store.memory import InMemoryStore
from sqlalchemy import Select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.context import request_tool_manifests_ctx
from src.core.field_names import FIELD_CORRELATION_PARENT_ID
from src.domains.agents.effects import runtime as effects_runtime
from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.orchestration.condition_evaluator import ReferenceResolver
from src.domains.agents.orchestration.plan_schemas import ExecutionStep, StepType
from src.domains.agents.registry import AgentRegistry, agent_registry
from src.domains.agents.semantic.reference_bindings import preserve_reference_values
from src.domains.agents.semantic.reference_sites import selected_reference_sources
from src.domains.agents.sms.catalogue_manifests import SMS_TOOL_MANIFESTS
from src.domains.agents.sms.projection import project_page
from src.domains.agents.tools import sms_tools, tool_registry
from src.domains.feature_switches import admission
from src.domains.sms.facade import SmsFacade
from src.domains.sms.read_schemas import SmsPage, SmsView
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.users.models import User
from tests.helpers.runtime_context import installed_runtime_context

pytestmark = pytest.mark.unit


@pytest.fixture
def native_sms(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    registry = AgentRegistry()
    for manifest in SMS_TOOL_MANIFESTS:
        registry.register_tool_manifest(manifest)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    monkeypatch.setattr(tool_registry, "_INITIALIZED", True)
    monkeypatch.setattr(pe.ToolRegistry, "_instance", None)
    monkeypatch.setattr(settings, "sms_enabled", True)
    monkeypatch.setattr(sms_tools, "slot_tool_result_budget", lambda _: 4000)
    assert isinstance(sms_tools.get_sms_tool, StructuredTool)
    tool_registry.register_external_tool(sms_tools.get_sms_tool.model_copy())
    effects_runtime.reset_policy_cache()
    token = request_tool_manifests_ctx.set(list(SMS_TOOL_MANIFESTS))
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)
        effects_runtime.reset_policy_cache()


def _messages() -> list[SmsView]:
    return [
        SmsView(
            id=uuid4(),
            sender=sender,
            display_name=sender,
            body=body,
            received_at=datetime.now(UTC),
            date_kind="received",
            origin="iphone",
        )
        for sender, body in [("First", "first body"), ("Second", "second body continued")]
    ]


@pytest.mark.usefixtures("native_sms")
@pytest.mark.parametrize("source", ["steps", "context"])
@pytest.mark.parametrize("syntax", ["reference", "jinja"])
async def test_second_selected_sms_and_offset_reach_the_real_native_wrapper(
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    syntax: str,
) -> None:
    owner = uuid4()
    messages = _messages()
    page = project_page(
        SmsPage(items=messages, total=2, as_of=datetime.now(UTC), revision=0),
        owner=owner,
    )
    shown = sms_tools.sms_output(page, "list_sms_tool")
    rows = [{**item.payload, "_registry_id": item.id} for item in shown.registry_updates.values()]
    lookup: dict[str, object] = {"sms_messages": rows}
    steps: dict[str, dict[str, object]] = {"shown": lookup} if source == "steps" else {}
    context: dict[str, object] = {"shown": lookup} if source == "context" else {}
    reference = (
        f"${source}.shown.sms_messages[1].id"
        if syntax == "reference"
        else "{{ " + source + ".shown.sms_messages[1].id }}"
    )
    authored: dict[str, object] = {
        "request": {"message_id": reference, "body_offset": 7},
        FIELD_CORRELATION_PARENT_ID: "sms-selected-parent",
    }
    original = deepcopy(authored)
    selected = selected_reference_sources(authored, steps, context)
    assert selected == {"request.message_id": f"$registry.sms_{messages[1].id.hex}.id"}
    preserved = preserve_reference_values(authored)
    assert isinstance(preserved, dict)
    resolved = ReferenceResolver().resolve_args(preserved, steps, context)
    assert resolved == {
        "request": {"message_id": str(messages[1].id), "body_offset": 7},
        FIELD_CORRELATION_PARENT_ID: "sms-selected-parent",
    }

    actor = User(id=owner, sms_preferences={"assistant_enabled": True}, extraction_revision=0)
    db = AsyncMock(spec=AsyncSession)
    switch = SystemSetting(key=SystemSettingKey.CAPABILITY_SMS_ENABLED, value="true", revision=1)

    def selected_row(statement: Select[tuple[object, ...]]) -> User | SystemSetting | str:
        if statement.column_descriptions[0]["entity"] is User:
            return actor
        return switch.value if tuple(statement.selected_columns.keys()) == ("value",) else switch

    db.scalar.side_effect = selected_row

    @asynccontextmanager
    async def database() -> AsyncIterator[AsyncSession]:
        yield db

    reads: list[UUID] = []

    async def get_owned(
        self: SmsFacade,
        actual_owner: UUID,
        message_id: UUID,
        *,
        assistant: bool,
        direction: str,
    ) -> SmsView:
        assert actual_owner == owner and assistant and direction == "conversation"
        reads.append(message_id)
        return next(message for message in messages if message.id == message_id)

    monkeypatch.setattr(sms_tools, "get_db_context", database)
    monkeypatch.setattr(admission, "get_db_context", database)
    monkeypatch.setattr(SmsFacade, "get", get_owned)
    step = ExecutionStep(
        step_id="detail",
        step_type=StepType.TOOL,
        tool_name="get_sms_tool",
        agent_name="sms_agent",
        parameters=authored,
    )
    config: RunnableConfig = {
        "metadata": {"user_id": str(owner)},
        "configurable": {"thread_id": "sms-nested"},
    }
    store = InMemoryStore()
    with installed_runtime_context(user_id=owner, thread_id="sms-nested", store=store):
        result = await pe._execute_tool_step(
            step,
            steps,
            config,
            0,
            store,
            accumulated_registry=shown.registry_updates,
            context=context,
            turn_id=1,
        )
    assert result.success, result.error
    assert reads == [messages[1].id]
    assert result.registry_updates is not None
    item = next(iter(result.registry_updates.values()))
    assert item["payload"]["id"] == str(messages[1].id)
    assert item["payload"]["body_offset"] == 7
    assert item["payload"]["body"] == messages[1].body[7:]
    assert item["meta"]["correlated_to"] == "sms-selected-parent"
    assert authored == original


@pytest.mark.parametrize("value", [True, {"id": "not a string"}, 3.7])
def test_resolution_preserves_invalid_source_shape_for_native_validation(value: object) -> None:
    resolved = ReferenceResolver().resolve_args(
        {"request": {"message_id": "$steps.shown.sms_messages[1].id", "body_offset": 7}},
        {"shown": {"sms_messages": [{"id": "first"}, {"id": value}]}},
    )
    assert resolved == {"request": {"message_id": value, "body_offset": 7}}
    assert type(resolved["request"]["message_id"]) is type(value)
