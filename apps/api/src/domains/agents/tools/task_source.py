"""A confirmed task holds a concrete list, never a provider's moving default alias."""

from collections.abc import Awaitable, Callable, Mapping
from typing import Protocol

from src.core.time_utils import convert_to_user_timezone
from src.domains.agents.draft_source import (
    SourceTargetChangedError,
    confirmed_source_destination,
    confirmed_source_target,
)
from src.domains.agents.tools.draft_source_preview import (
    capture_preview_destination,
    capture_preview_source,
    require_preview_record,
    source_provider,
)
from src.domains.agents.tools.exceptions import ToolValidationError


class TaskListReader(Protocol):
    """The one read needed to resolve the provider's default list."""

    async def get_task_list(self, task_list_id: str) -> dict[str, object]: ...


class TaskRecordReader(Protocol):
    """The fresh record needed to describe an existing task before an update."""

    async def get_task(self, task_list_id: str, task_id: str) -> dict[str, object]: ...


async def read_task_preview(
    client: TaskRecordReader,
    task_list_id: str,
    task_id: str,
    preferences: Callable[[], Awaitable[tuple[str, str]]],
) -> dict[str, object]:
    """Read and verify the current task, preserving its date in the person's zone.

    Args:
        client: The actual provider adapter used for the preview.
        task_list_id: Its already resolved concrete list.
        task_id: The exact record requested.
        preferences: The existing preferences reader, needed only for a due date.

    Returns:
        A detached copy for the before/after preview.

    Raises:
        ToolValidationError: The response does not identify the requested task.
    """
    current = dict(await client.get_task(task_list_id, task_id))
    require_preview_record(current, "id", task_id)
    due = current.get("due")
    if isinstance(due, str) and due:
        timezone, _ = await preferences()
        converted = convert_to_user_timezone(due, timezone)
        if converted:
            current["due"] = converted.isoformat()
    return current


def _concrete_list(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value != "@default"


async def prepare_task_source(
    client: TaskListReader, container_id: object, *, item_id: str | None = None
) -> tuple[str, dict[str, object]]:
    """Resolve an alias once, then capture the exact destination or existing record.

    Args:
        client: Actual task adapter used by the preparation.
        container_id: The list selected by the existing list resolver.
        item_id: The record read, or None for creation.

    Returns:
        Concrete list id and its private serializable source proof.

    Raises:
        ToolValidationError: The provider did not name a concrete list.
    """
    if container_id == "@default":
        container_id = (await client.get_task_list("@default")).get("id")
    if not isinstance(container_id, str) or not _concrete_list(container_id):
        raise ToolValidationError("The task list could not be resolved.", field="task_list_id")
    proof = (
        capture_preview_destination(client, container_id=container_id)
        if item_id is None
        else capture_preview_source(client, item_id=item_id, container_id=container_id)
    )
    return container_id, proof.model_dump(mode="json")


def confirmed_task_list(content: Mapping[str, object], client: object, *, create: bool) -> str:
    """Verify the concrete destination immediately before the task mutation."""
    container_id = content.get("task_list_id")
    if not isinstance(container_id, str) or not _concrete_list(container_id):
        raise SourceTargetChangedError("Preview this task list again before confirming.")
    if create:
        confirmed_source_destination(
            content, client, source_provider(client), container_id=container_id
        )
    else:
        confirmed_source_target(
            content,
            client,
            source_provider(client),
            item_id=content.get("task_id"),
            container_id=container_id,
        )
    return container_id
