"""Confirmed contacts/tasks act on the source prepared, or perform no provider write."""

from asyncio import CancelledError
from collections.abc import Awaitable, Callable
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from src.domains.agents.draft_source import (
    SourceTargetChangedError,
    capture_source_destination,
    capture_source_target,
)
from src.domains.agents.tools import contacts_draft_executors, tasks_draft_executors
from src.domains.connectors import provider_resolver
from src.domains.connectors.clients.google_people_client import GooglePeopleClient
from src.domains.connectors.clients.google_tasks_client import GoogleTasksClient
from src.domains.connectors.clients.microsoft_contacts_client import MicrosoftContactsClient
from src.domains.connectors.clients.microsoft_tasks_client import MicrosoftTasksClient
from src.domains.connectors.schemas import ConnectorCredentials
from src.domains.connectors.session_scope import DetachedConnectorService

type Client = GooglePeopleClient | GoogleTasksClient | MicrosoftContactsClient | MicrosoftTasksClient
type Executor = Callable[[dict[str, object], UUID, object], Awaitable[object]]
_EXECUTORS: dict[str, Executor] = {
    "contact-create": contacts_draft_executors.execute_contact_draft,
    "contact-update": contacts_draft_executors.execute_contact_update_draft,
    "contact-delete": contacts_draft_executors.execute_contact_delete_draft,
    "task-create": tasks_draft_executors.execute_task_draft,
    "task-update": tasks_draft_executors.execute_task_update_draft,
    "task-delete": tasks_draft_executors.execute_task_delete_draft,
}


def _client(
    family: str, owner: UUID, *, microsoft: bool = False, account: str = "preview-account"
) -> Client:
    credentials = ConnectorCredentials(access_token="unit-token", account_binding=account)
    service = DetachedConnectorService()
    if family.startswith("contact"):
        return (
            MicrosoftContactsClient(owner, credentials, service)
            if microsoft
            else GooglePeopleClient(owner, credentials, service)
        )
    return (
        MicrosoftTasksClient(owner, credentials, service)
        if microsoft
        else GoogleTasksClient(owner, credentials, service)
    )


def _content(family: str, client: Client) -> dict[str, object]:
    is_task = family.startswith("task")
    container = "list-1" if is_task else None
    content: dict[str, object] = {
        "title": "Task",
        "name": "Contact",
        "resource_name": "people/item-1",
        "task_id": "item-1",
        "task_list_id": "list-1",
    }
    source = (
        capture_source_destination(client, client.connector_type, container_id=container)
        if family.endswith("create")
        else capture_source_target(
            client,
            client.connector_type,
            item_id="item-1" if is_task else "people/item-1",
            container_id=container,
        )
    )
    content["source_target"] = source.model_dump(mode="json")
    return content


@pytest.mark.parametrize("family", _EXECUTORS)
@pytest.mark.parametrize("change", ["absent-proof", "account", "provider", "target"])
async def test_a_source_change_refuses_before_the_provider_mutates(
    monkeypatch: pytest.MonkeyPatch, family: str, change: str
) -> None:
    owner = uuid4()
    preview = _client(family, owner)
    content = _content(family, preview)
    current = _client(
        family,
        owner,
        microsoft=change == "provider",
        account="another-account" if change == "account" else "preview-account",
    )
    if change == "absent-proof":
        content.pop("source_target")
    elif change == "target":
        if family.startswith("task"):
            content["task_list_id"] = "another-list"
        elif family.endswith("create"):
            proof = content["source_target"]
            assert isinstance(proof, dict)
            proof["container_id"] = "invented-book"
        else:
            content["resource_name"] = "people/another-item"
    writes = [
        AsyncMock(return_value={"resourceName": "people/item-1", "id": "item-1"}) for _ in range(3)
    ]
    names = (
        ("create_contact", "update_contact", "delete_contact")
        if family.startswith("contact")
        else ("create_task", "update_task", "delete_task")
    )
    for name, call in zip(names, writes, strict=True):
        monkeypatch.setattr(current, name, call)
    close = AsyncMock()
    monkeypatch.setattr(current, "close", close)
    monkeypatch.setattr(
        provider_resolver,
        "resolve_client_for_category",
        AsyncMock(return_value=(current, current.connector_type)),
    )
    monkeypatch.setattr(
        tasks_draft_executors, "_resolve_tasks_client", AsyncMock(return_value=current)
    )
    with pytest.raises(SourceTargetChangedError):
        await _EXECUTORS[family](content, owner, object())
    for write in writes:
        write.assert_not_awaited()
    close.assert_awaited_once()


@pytest.mark.parametrize("family", _EXECUTORS)
@pytest.mark.parametrize("microsoft", [False, True])
async def test_the_same_source_acts_once_and_closes_its_client(
    monkeypatch: pytest.MonkeyPatch, family: str, microsoft: bool
) -> None:
    owner = uuid4()
    client = _client(family, owner, microsoft=microsoft)
    content = _content(family, client)
    operation = family.split("-")[1]
    name = f"{operation}_{'contact' if family.startswith('contact') else 'task'}"
    write = AsyncMock(return_value={"resourceName": "people/item-1", "id": "item-1"})
    monkeypatch.setattr(client, name, write)
    close = AsyncMock()
    monkeypatch.setattr(client, "close", close)
    monkeypatch.setattr(
        provider_resolver,
        "resolve_client_for_category",
        AsyncMock(return_value=(client, client.connector_type)),
    )
    monkeypatch.setattr(
        tasks_draft_executors, "_resolve_tasks_client", AsyncMock(return_value=client)
    )
    result = await _EXECUTORS[family](content, owner, object())
    assert isinstance(result, dict) and result["success"] is True
    write.assert_awaited_once()
    close.assert_awaited_once()


@pytest.mark.parametrize("family", _EXECUTORS)
@pytest.mark.parametrize("failure", [CancelledError, TimeoutError])
async def test_provider_failure_or_cancellation_closes_without_another_attempt(
    monkeypatch: pytest.MonkeyPatch, family: str, failure: type[BaseException]
) -> None:
    owner = uuid4()
    client = _client(family, owner)
    content = _content(family, client)
    operation = family.split("-")[1]
    write = AsyncMock(side_effect=failure)
    monkeypatch.setattr(
        client, f"{operation}_{'contact' if family.startswith('contact') else 'task'}", write
    )
    close = AsyncMock()
    monkeypatch.setattr(client, "close", close)
    monkeypatch.setattr(
        provider_resolver,
        "resolve_client_for_category",
        AsyncMock(return_value=(client, client.connector_type)),
    )
    monkeypatch.setattr(
        tasks_draft_executors, "_resolve_tasks_client", AsyncMock(return_value=client)
    )
    with pytest.raises(failure):
        await _EXECUTORS[family](content, owner, object())
    write.assert_awaited_once()
    close.assert_awaited_once()
