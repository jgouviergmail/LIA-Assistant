"""Every registered external-source callback proves refusal before a provider operation.

Only ledger wrappers are unwrapped: their admission must not hide a callback that forgot
its source check. Account lookup and provider transports are hermetic; callback bodies,
source validation, adapter composition and source-error verdicts remain real.
"""

import inspect
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from unittest.mock import AsyncMock, MagicMock, call
from uuid import UUID, uuid4

import pytest

from src.core.tool_outcome import error_code_of, explicit_success
from src.domains.agents.draft_source import (
    SOURCE_TARGET_FIELD,
    SourceTargetChangedError,
    capture_source_destination,
    capture_source_target,
)
from src.domains.agents.services import draft_executor_registry, draft_executor_types
from src.domains.agents.services.draft_executor_types import (
    SOURCE_POLICY_ATTRIBUTE,
    DraftSourceKind,
    DraftSourcePolicy,
    ExecutorFn,
)
from src.domains.agents.tools import (
    label_draft_execution,
    mailbox_draft_send_tools,
    mailbox_settings_tools,
    tasks_draft_executors,
    workspace_docs_executors,
)
from src.domains.connectors import provider_resolver
from src.domains.connectors.models import ConnectorType
from tests.helpers.draft_sources import opened_source, source_client

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class SourceCase:
    """The smallest valid source address for this callback, not its implementation."""

    provider: ConnectorType
    content: Mapping[str, object]
    item_id: str | None = None
    container_id: str | None = None


_CASES: dict[str, SourceCase] = {
    "email": SourceCase(ConnectorType.GOOGLE_GMAIL, {}),
    "email_reply": SourceCase(ConnectorType.GOOGLE_GMAIL, {"message_id": "mail"}, "mail"),
    "email_forward": SourceCase(ConnectorType.GOOGLE_GMAIL, {"message_id": "mail"}, "mail"),
    "email_delete": SourceCase(ConnectorType.GOOGLE_GMAIL, {"message_id": "mail"}, "mail"),
    "mailbox_draft_send": SourceCase(
        ConnectorType.GOOGLE_GMAIL, {"mailbox_draft_id": "draft"}, "draft"
    ),
    "event": SourceCase(
        ConnectorType.GOOGLE_CALENDAR,
        {"calendar_id": "calendar@example.org"},
        container_id="calendar@example.org",
    ),
    "event_update": SourceCase(
        ConnectorType.GOOGLE_CALENDAR,
        {"calendar_id": "calendar@example.org", "event_id": "event"},
        "event",
        "calendar@example.org",
    ),
    "event_delete": SourceCase(
        ConnectorType.GOOGLE_CALENDAR,
        {"calendar_id": "calendar@example.org", "event_id": "event"},
        "event",
        "calendar@example.org",
    ),
    "event_answer": SourceCase(
        ConnectorType.GOOGLE_CALENDAR,
        {"calendar_id": "calendar@example.org", "event_id": "event", "response": "accepted"},
        "event",
        "calendar@example.org",
    ),
    "file_share": SourceCase(
        ConnectorType.GOOGLE_DRIVE, {"file_id": "file", "role": "reader"}, "file"
    ),
    "file_delete": SourceCase(ConnectorType.GOOGLE_DRIVE, {"file_id": "file"}, "file"),
    "contact": SourceCase(ConnectorType.GOOGLE_CONTACTS, {}),
    "contact_update": SourceCase(
        ConnectorType.GOOGLE_CONTACTS, {"resource_name": "people/item"}, "people/item"
    ),
    "contact_delete": SourceCase(
        ConnectorType.GOOGLE_CONTACTS, {"resource_name": "people/item"}, "people/item"
    ),
    "task": SourceCase(ConnectorType.GOOGLE_TASKS, {"task_list_id": "list"}, container_id="list"),
    "task_update": SourceCase(
        ConnectorType.GOOGLE_TASKS, {"task_list_id": "list", "task_id": "task"}, "task", "list"
    ),
    "task_delete": SourceCase(
        ConnectorType.GOOGLE_TASKS, {"task_list_id": "list", "task_id": "task"}, "task", "list"
    ),
    "label_delete": SourceCase(ConnectorType.GOOGLE_GMAIL, {"label_id": "label"}, "label"),
    "vacation_responder": SourceCase(ConnectorType.GOOGLE_GMAIL, {"enable": False}),
    "email_filter": SourceCase(ConnectorType.GOOGLE_GMAIL, {}),
    "email_filter_delete": SourceCase(
        ConnectorType.GOOGLE_GMAIL, {"filter_id": "filter"}, "filter"
    ),
    "spreadsheet_write": SourceCase(
        ConnectorType.GOOGLE_DRIVE, {"file_id": "book", "sheet_name": "Tab"}, "book", "0"
    ),
    "document_append": SourceCase(ConnectorType.GOOGLE_DRIVE, {"file_id": "file"}, "file"),
    "document_replace": SourceCase(ConnectorType.GOOGLE_DRIVE, {"file_id": "file"}, "file"),
}


@pytest.fixture
def registered(monkeypatch: pytest.MonkeyPatch) -> dict[str, ExecutorFn]:
    """Populate the actual registration door without changing another test's singleton."""
    registry: dict[str, ExecutorFn] = {}
    monkeypatch.setattr(draft_executor_types, "EXECUTOR_REGISTRY", registry)
    monkeypatch.setattr(draft_executor_registry, "EXECUTOR_REGISTRY", registry)
    draft_executor_registry.ensure_executors_registered()
    draft_executor_registry.assert_draft_source_completeness()
    return registry


def _source_callbacks(registry: Mapping[str, ExecutorFn]) -> dict[str, ExecutorFn]:
    selected: dict[str, ExecutorFn] = {}
    for name, callback in registry.items():
        policy = getattr(callback, SOURCE_POLICY_ATTRIBUTE, None)
        assert isinstance(policy, DraftSourcePolicy)
        if policy.kind in {DraftSourceKind.RECORD, DraftSourceKind.DESTINATION}:
            unwrapped = getattr(callback, "__wrapped__", callback)
            assert inspect.iscoroutinefunction(unwrapped)
            selected[name] = unwrapped
    return selected


def _assert_exact_coverage(registry: Mapping[str, ExecutorFn]) -> None:
    actual = set(_source_callbacks(registry))
    assert actual == set(_CASES), (
        f"Missing source refusal witnesses: {sorted(actual - _CASES.keys())}; "
        f"stale witnesses: {sorted(_CASES.keys() - actual)}"
    )


def test_every_source_callback_has_exact_behavioral_coverage(
    registered: dict[str, ExecutorFn],
) -> None:
    _assert_exact_coverage(registered)


def test_a_new_source_callback_cannot_silently_leave_the_matrix(
    registered: dict[str, ExecutorFn],
) -> None:
    registered["future_record"] = registered["file_share"]
    with pytest.raises(AssertionError, match="Missing source refusal witnesses"):
        _assert_exact_coverage(registered)


def _content(case: SourceCase, client: MagicMock, change: str) -> dict[str, object]:
    proof = (
        capture_source_destination(client, case.provider, container_id=case.container_id)
        if case.item_id is None
        else capture_source_target(
            client, case.provider, item_id=case.item_id, container_id=case.container_id
        )
    )
    content = {**case.content, SOURCE_TARGET_FIELD: proof.model_dump(mode="json")}
    if change == "missing":
        content.pop(SOURCE_TARGET_FIELD)
    else:
        client.credentials.account_binding = "another-account"
    return content


def _wire_account(monkeypatch: pytest.MonkeyPatch, client: MagicMock) -> MagicMock:
    """Replace account/adapter acquisition only; every provider method remains observable."""
    resolved = AsyncMock(return_value=(client, client.connector_type))
    monkeypatch.setattr(provider_resolver, "resolve_client_for_category", resolved)
    monkeypatch.setattr(mailbox_draft_send_tools, "resolve_client_for_category", resolved)
    monkeypatch.setattr(
        tasks_draft_executors, "_resolve_tasks_client", AsyncMock(return_value=client)
    )
    monkeypatch.setattr(label_draft_execution, "GoogleGmailClient", MagicMock(return_value=client))
    monkeypatch.setitem(
        workspace_docs_executors._DRIVES, client.connector_type, lambda *args: client
    )
    monkeypatch.setattr(mailbox_settings_tools, "open_active_client", opened_source(client))

    @asynccontextmanager
    async def settings(*args: object, **kwargs: object) -> AsyncIterator[MagicMock]:
        yield client

    monkeypatch.setattr(mailbox_settings_tools, "mailbox_settings_of", settings)
    service = MagicMock(get_connector_credentials=AsyncMock(return_value=client.credentials))
    return MagicMock(get_connector_service=AsyncMock(return_value=service))


async def _assert_source_refused(
    callback: ExecutorFn, content: dict[str, object], client: MagicMock, deps: object
) -> None:
    try:
        result = await callback(content, uuid4(), deps)
    except SourceTargetChangedError:
        refused = True
    else:
        refused = not explicit_success(result) and error_code_of(result) == "STALE_STATE"
    assert refused, "The callback did not explicitly refuse the source"
    assert all(
        operation == call.close() for operation in client.mock_calls
    ), "The callback reached a provider operation before refusing the source"


@pytest.mark.parametrize("name", sorted(_CASES))
@pytest.mark.parametrize("change", ["missing", "account"])
async def test_registered_callback_refuses_before_any_provider_operation(
    monkeypatch: pytest.MonkeyPatch, registered: dict[str, ExecutorFn], name: str, change: str
) -> None:
    _assert_exact_coverage(registered)
    case = _CASES[name]
    client = source_client(case.provider)
    content = _content(case, client, change)
    deps = _wire_account(monkeypatch, client)
    client.reset_mock()
    await _assert_source_refused(_source_callbacks(registered)[name], content, client, deps)


async def test_guard_rejects_a_callback_that_acts_before_raising_source_refusal() -> None:
    client = source_client(ConnectorType.GOOGLE_DRIVE, delete_file=AsyncMock())

    async def broken(content: dict[str, object], user_id: UUID, deps: object) -> dict[str, object]:
        await client.delete_file("file")
        raise SourceTargetChangedError("The source changed after the act.")

    with pytest.raises(AssertionError, match="reached a provider operation"):
        await _assert_source_refused(broken, {}, client, object())


async def test_guard_rejects_a_callback_that_forgot_source_validation() -> None:
    client = source_client(ConnectorType.GOOGLE_DRIVE)

    async def broken(content: dict[str, object], user_id: UUID, deps: object) -> dict[str, object]:
        return {"success": True}

    with pytest.raises(AssertionError, match="did not explicitly refuse"):
        await _assert_source_refused(broken, {}, client, object())
