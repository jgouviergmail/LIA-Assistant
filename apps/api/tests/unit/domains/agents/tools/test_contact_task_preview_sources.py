"""Real preview adapters retain a verifiable source through the HITL checkpoint."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.agents.draft_source import SourceDestination, SourceTarget
from src.domains.agents.drafts.models import Draft
from src.domains.agents.tools import google_contacts_tools, tasks_tools
from src.domains.agents.tools.exceptions import ToolValidationError
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.connectors.clients.google_people_client import GooglePeopleClient
from src.domains.connectors.clients.google_tasks_client import GoogleTasksClient
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService


def _resumed(output: UnifiedToolOutput) -> Draft:
    """Cross the real serialized draft boundary, then edit visible fields."""
    assert len(output.registry_updates) == 1
    item = next(iter(output.registry_updates.values()))
    draft = Draft.model_validate({**item.payload, "type": item.payload["draft_type"]})
    restored = Draft.model_validate_json(draft.model_dump_json())
    return restored.mark_modified({**restored.content, "title": "Edited", "name": "Edited"})


@pytest.mark.parametrize("operation", ["create", "update", "delete"])
async def test_contact_preview_checkpoint_keeps_the_actual_source(
    monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    owner = uuid4()
    client = GooglePeopleClient(
        owner,
        ConnectorCredentials(access_token="unit", account_binding="preview"),
        DetachedConnectorService(),
    )
    read = AsyncMock(
        return_value={"resourceName": "people/one", "names": [{"displayName": "Before"}]}
    )
    monkeypatch.setattr(client, "get_person", read)
    tools = {
        "create": google_contacts_tools.CreateContactDraftTool(),
        "update": google_contacts_tools.UpdateContactDraftTool(),
        "delete": google_contacts_tools.DeleteContactDraftTool(),
    }
    tool = tools[operation]
    result = await tool.execute_api_call(client, owner, name="After", resource_name="people/one")
    resumed = _resumed(tool.format_registry_response(result))
    proof_type = SourceDestination if operation == "create" else SourceTarget
    proof = proof_type.model_validate(resumed.content.get("source_target"))
    assert proof.provider == client.connector_type
    assert proof.source_binding
    if isinstance(proof, SourceTarget):
        assert proof.item_id == "people/one"
        read.assert_awaited_once_with("people/one", use_cache=False)
    else:
        read.assert_not_awaited()
    assert proof.source_binding not in str(resumed.content.get("current_contact"))


@pytest.mark.parametrize("operation", ["create", "update", "delete"])
async def test_task_preview_checkpoint_pins_the_concrete_list(
    monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    owner = uuid4()
    client = GoogleTasksClient(
        owner,
        ConnectorCredentials(access_token="unit", account_binding="preview"),
        DetachedConnectorService(),
    )
    read_list = AsyncMock(return_value={"id": "concrete-list", "title": "Inbox"})
    read_task = AsyncMock(return_value={"id": "task-one", "title": "Before"})
    monkeypatch.setattr(client, "get_task_list", read_list)
    monkeypatch.setattr(client, "get_task", read_task)
    monkeypatch.setattr(
        tasks_tools, "new_task_list", AsyncMock(return_value={"id": "@default", "title": "Inbox"})
    )
    monkeypatch.setattr(tasks_tools, "own_task_list_id", AsyncMock(return_value="@default"))
    tools = {
        "create": tasks_tools.CreateTaskDraftTool(),
        "update": tasks_tools.UpdateTaskDraftTool(),
        "delete": tasks_tools.DeleteTaskDraftTool(),
    }
    tool = tools[operation]
    result = await tool.execute_api_call(client, owner, title="After", task_id="task-one")
    resumed = _resumed(tool.format_registry_response(result))
    proof_type = SourceDestination if operation == "create" else SourceTarget
    proof = proof_type.model_validate(resumed.content.get("source_target"))
    assert proof.container_id == resumed.content["task_list_id"] == "concrete-list"
    assert "source_target" not in resumed.content.get("current_task", {})
    read_list.assert_awaited_once_with("@default")
    if operation != "create":
        read_task.assert_awaited_once_with("concrete-list", "task-one")
    else:
        read_task.assert_not_awaited()


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize("record", [{}, {"id": "different-task"}])
async def test_a_missing_or_different_task_is_not_a_preview(
    monkeypatch: pytest.MonkeyPatch, operation: str, record: dict[str, object]
) -> None:
    owner = uuid4()
    client = GoogleTasksClient(
        owner,
        ConnectorCredentials(access_token="unit", account_binding="preview"),
        DetachedConnectorService(),
    )
    monkeypatch.setattr(client, "get_task", AsyncMock(return_value=record))
    monkeypatch.setattr(tasks_tools, "own_task_list_id", AsyncMock(return_value="concrete-list"))
    tool = (
        tasks_tools.UpdateTaskDraftTool()
        if operation == "update"
        else tasks_tools.DeleteTaskDraftTool()
    )
    with pytest.raises(ToolValidationError):
        await tool.execute_api_call(client, owner, task_id="task-one", title="After")


async def test_task_read_failure_never_manufactures_a_before_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = uuid4()
    client = GoogleTasksClient(
        owner,
        ConnectorCredentials(access_token="unit", account_binding="preview"),
        DetachedConnectorService(),
    )
    monkeypatch.setattr(client, "get_task", AsyncMock(side_effect=TimeoutError))
    monkeypatch.setattr(tasks_tools, "own_task_list_id", AsyncMock(return_value="concrete-list"))
    with pytest.raises(TimeoutError):
        await tasks_tools.UpdateTaskDraftTool().execute_api_call(
            client, owner, task_id="task-one", title="After"
        )


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize("record", [{}, {"resourceName": "people/different"}])
async def test_a_missing_or_different_contact_is_not_a_preview(
    monkeypatch: pytest.MonkeyPatch, operation: str, record: dict[str, object]
) -> None:
    owner = uuid4()
    client = GooglePeopleClient(
        owner,
        ConnectorCredentials(access_token="unit", account_binding="preview"),
        DetachedConnectorService(),
    )
    monkeypatch.setattr(client, "get_person", AsyncMock(return_value=record))
    tool = (
        google_contacts_tools.UpdateContactDraftTool()
        if operation == "update"
        else google_contacts_tools.DeleteContactDraftTool()
    )
    with pytest.raises(ToolValidationError):
        await tool.execute_api_call(client, owner, resource_name="people/one", name="After")


@pytest.mark.parametrize("malformed", [None, [None]])
async def test_optional_contact_fields_cannot_break_a_verified_deletion_preview(
    monkeypatch: pytest.MonkeyPatch, malformed: object
) -> None:
    owner = uuid4()
    client = GooglePeopleClient(
        owner,
        ConnectorCredentials(access_token="unit", account_binding="preview"),
        DetachedConnectorService(),
    )
    monkeypatch.setattr(
        client,
        "get_person",
        AsyncMock(
            return_value={
                "resourceName": "people/one",
                "names": malformed,
                "emailAddresses": malformed,
            }
        ),
    )
    tool = google_contacts_tools.DeleteContactDraftTool()
    result = await tool.execute_api_call(client, owner, resource_name="people/one")
    draft = _resumed(tool.format_registry_response(result))
    assert draft.content["email"] is None
