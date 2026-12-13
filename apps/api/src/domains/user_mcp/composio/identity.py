"""Who a LIA account is at Composio, and the client that speaks for it.

The Composio user of an account is a fixed prefix and the account's UUID: stable,
isolating one account's connected accounts from another's in the person's project, and
carrying no personal datum. The client runs on the key the one door reads.
"""

from __future__ import annotations

from uuid import UUID

from src.core.constants import COMPOSIO_USER_ID_PREFIX
from src.domains.connectors.clients.composio_client import ComposioClient
from src.domains.connectors.schemas import APIKeyCredentials
from src.domains.user_mcp.platform_credentials import platform_key
from src.domains.user_mcp.platforms import ManagedPlatform


def composio_user_id(account_id: UUID) -> str:
    """The Composio user of a LIA account.

    Args:
        account_id: The account.

    Returns:
        ``lia-`` followed by the account's UUID.
    """
    return f"{COMPOSIO_USER_ID_PREFIX}{account_id}"


async def client_for(account_id: UUID) -> ComposioClient:
    """A client on the account's Composio key, read through the platform's one door.

    Args:
        account_id: The account.

    Returns:
        The client (the caller closes it).

    Raises:
        PlatformUnavailableError: Composio is switched off, or the connector is not active.
    """
    key = await platform_key(account_id, ManagedPlatform.COMPOSIO)
    return ComposioClient(account_id, APIKeyCredentials(api_key=key))
