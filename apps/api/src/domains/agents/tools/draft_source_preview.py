"""Capture a native draft's source through the actual client at preparation time."""

from collections.abc import Mapping

from src.domains.agents.draft_source import (
    SourceDestination,
    SourceTarget,
    SourceTargetChangedError,
    capture_source_destination,
    capture_source_target,
    require_source_record,
)
from src.domains.agents.tools.exceptions import ToolValidationError
from src.domains.connectors.models import ConnectorType


def require_preview_record(record: Mapping[str, object], identity_field: str, item_id: str) -> None:
    """Refuse a missing or different record before preparing a mutation preview.

    Args:
        record: The normalized response of the fresh provider read.
        identity_field: The canonical identity field of that provider contract.
        item_id: The exact record requested by the preparation.

    Raises:
        ToolValidationError: The response does not identify that record.
    """
    try:
        require_source_record(record, identity_field, item_id)
    except SourceTargetChangedError as error:
        raise ToolValidationError(
            "The preview record cannot be verified.", field=identity_field
        ) from error


def source_provider(client: object) -> ConnectorType:
    """Read the concrete adapter's provider, never the tool class's default.

    Args:
        client: The client selected for this preparation.

    Returns:
        Its declared native connector type.

    Raises:
        ToolValidationError: The supplied adapter has no declared provider.
    """
    provider = getattr(client, "connector_type", None)
    if not isinstance(provider, ConnectorType):
        raise ToolValidationError("The preview source cannot be verified.", field="source_target")
    return provider


def capture_preview_source(
    client: object, *, item_id: str, container_id: str | None = None
) -> SourceTarget:
    """Capture a selected record or refuse it through the tool's validation contract.

    Args:
        client: The actual adapter whose credentials read the item.
        item_id: The canonical item read for the preview.
        container_id: Its concrete container, when identity is container-scoped.

    Returns:
        Private server proof retained through the draft's lifetime.

    Raises:
        ToolValidationError: The preview cannot be bound to its source.
    """
    try:
        return capture_source_target(
            client, source_provider(client), item_id=item_id, container_id=container_id
        )
    except SourceTargetChangedError as error:
        raise ToolValidationError(
            "The preview source cannot be verified.", field="source_target"
        ) from error


def capture_preview_destination(
    client: object, *, container_id: str | None = None
) -> SourceDestination:
    """Capture a creation destination without inventing an existing item.

    Args:
        client: The actual adapter selected for the preparation.
        container_id: Its concrete destination, where applicable.

    Returns:
        Private server proof retained through editing and confirmation.

    Raises:
        ToolValidationError: The destination cannot be bound to its source.
    """
    try:
        return capture_source_destination(
            client, source_provider(client), container_id=container_id
        )
    except SourceTargetChangedError as error:
        raise ToolValidationError(
            "The preview source cannot be verified.", field="source_target"
        ) from error
