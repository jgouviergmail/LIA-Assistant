"""A connector row's stored API-key credentials, read WHATEVER the row's status.

``ConnectorService.get_api_key_credentials`` answers only for an ACTIVE
connector: it is the door of whoever uses a key to ACT. A switch removes the
capability, never the record (ADR-280) — and a switched-off row still holds the
person's key, which what remains OWED after the switch needs: the end of a call
already placed (its post-call signature is verified with the stored secret),
the cleanup of what the connector left at its vendor when the person unlinks.

One decryption for every reader of the stored value: the active door reads
through this function too.
"""

from __future__ import annotations

import structlog

from src.core.security import decrypt_data
from src.domains.connectors.models import Connector
from src.domains.connectors.schemas import APIKeyCredentials

logger = structlog.get_logger(__name__)


def stored_api_key_credentials(connector: Connector) -> APIKeyCredentials | None:
    """Decrypt a row's stored API-key credentials, without reading its status.

    Nothing is written and nothing is stamped: « last used » belongs to the
    active door.

    Args:
        connector: The connector row.

    Returns:
        The stored credentials, or None when the value cannot be read — the
        failure is logged by its type, never its text (ADR-317).
    """
    try:
        return APIKeyCredentials.model_validate_json(decrypt_data(connector.credentials_encrypted))
    except ValueError as exc:
        # Both failures are ValueErrors: a value that cannot be decrypted, and a
        # decrypted one that is not the stored shape (pydantic's own error).
        logger.error(
            "api_key_credentials_decryption_failed",
            connector_id=str(connector.id),
            error_type=type(exc).__name__,
        )
        return None


__all__ = ["stored_api_key_credentials"]
