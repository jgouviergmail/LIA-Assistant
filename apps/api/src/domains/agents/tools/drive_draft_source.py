"""Resolve a Drive preview's documented root alias to one concrete record."""

from collections.abc import Mapping

from src.domains.agents.tools.exceptions import ToolValidationError
from src.domains.connectors.clients.file_targets import concrete_file_id


def preview_file_id(record: Mapping[str, object], requested: str) -> str:
    """Verify a concrete ID or freeze the actual ID returned for the root alias.

    Args:
        record: Metadata from the actual Drive client.
        requested: The file ID or documented root alias sent to that client.

    Returns:
        The concrete ID both the preview and confirmation must retain.

    Raises:
        ToolValidationError: The response is missing, mismatched, or still an alias.
    """
    item_id = concrete_file_id(record, requested)
    if item_id is None:
        raise ToolValidationError("The preview record cannot be verified.", field="id")
    return item_id
