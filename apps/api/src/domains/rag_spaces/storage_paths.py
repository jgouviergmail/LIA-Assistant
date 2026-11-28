"""One exact owned path for stored knowledge files, shared by writers and processing."""

from pathlib import Path
from uuid import UUID

from fastapi import status

from src.core.exceptions import BaseAPIException
from src.domains.rag_spaces.document_access import owned_document_path


def stored_file_path(user_id: UUID, space_id: UUID, stored_filename: str) -> Path:
    """Refuse traversal and linked scopes before a reader or writer reaches any bytes.

    Args:
        user_id: Account that owns the file.
        space_id: Exact space beneath that account's storage tree.
        stored_filename: Literal server-minted filename.

    Returns:
        Absolute path within the exact unlinked space.

    Raises:
        BaseAPIException: The path does not belong to that account and space.
    """
    path = owned_document_path(user_id, space_id, stored_filename)
    if path is None:
        raise BaseAPIException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid file path",
            log_event="rag_path_traversal_blocked",
        )
    return path
