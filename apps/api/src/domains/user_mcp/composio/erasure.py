"""What LIA created at Composio in a person's name, erased with their account (ADR-413).

The connected accounts of LIA's user for the person (``lia-<account id>``) and the
sessions LIA created are deleted on every distinct key the person stored, whatever the
connector's status or the instance's switch: erasing the person's data at the vendor is
no use of the capability. Read in a short session of its own, then asked of the vendor
with none held (ADR-304). Best effort: one failure never stops the rest, and nothing is
raised but a cancellation. A project auth config created from the setup form stays: it is
a setting of the person's own project, made from their own application's values.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select

from src.domains.connectors.api_key_credentials import stored_api_key_credentials
from src.domains.connectors.clients.composio_client import ComposioClient
from src.domains.connectors.clients.composio_models import ComposioError
from src.domains.connectors.models import Connector, ConnectorType
from src.domains.connectors.schemas import APIKeyCredentials
from src.domains.user_mcp.composio.identity import composio_user_id
from src.domains.user_mcp.models import UserMCPServer
from src.domains.user_mcp.platforms import ManagedPlatform
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Erasable:
    """What the erasure asks the vendor to delete.

    Attributes:
        keys: The keys the person stored for Composio, one per connector row.
        sessions: The sessions LIA created for the person's servers.
    """

    keys: tuple[str, ...]
    sessions: tuple[str, ...]


async def _erasable(owner: UUID) -> Erasable:
    """Read the person's keys and sessions, and release the session at once."""
    async with get_db_context() as db:
        connectors = list(
            await db.scalars(
                select(Connector).where(
                    Connector.user_id == owner,
                    Connector.connector_type == ConnectorType.COMPOSIO,
                )
            )
        )
        states = list(
            await db.scalars(
                select(UserMCPServer.managed_state).where(
                    UserMCPServer.user_id == owner,
                    UserMCPServer.managed_by == ManagedPlatform.COMPOSIO.value,
                )
            )
        )
    stored = (stored_api_key_credentials(connector) for connector in connectors)
    keys = [credentials.api_key for credentials in stored if credentials and credentials.api_key]
    sessions = [
        state["session_id"]
        for state in states
        if isinstance(state, dict) and isinstance(state.get("session_id"), str)
    ]
    return Erasable(keys=tuple(keys), sessions=tuple(sessions))


async def _delete_each(client: ComposioClient, owner: UUID, sessions: tuple[str, ...]) -> int:
    """Delete every account and session one project holds for the person; count them."""
    removed = 0
    try:
        accounts = await client.list_connected_accounts(composio_user_id(owner))
    except ComposioError as error:
        logger.warning("composio_erasure_listing_failed", code=error.code.value)
        accounts = ()
    for account in accounts:
        try:
            await client.delete_connected_account(account.id)
            removed += 1
        except ComposioError as error:
            logger.warning("composio_erasure_account_failed", code=error.code.value)
    for session_id in sessions:
        try:
            # A session of another project answers « not found », which is no failure.
            await client.delete_session(session_id)
            removed += 1
        except ComposioError as error:
            logger.warning("composio_erasure_session_failed", code=error.code.value)
    return removed


async def erase_composio_account(owner: UUID) -> int:
    """Delete what LIA created at Composio for the person, on each of their keys.

    Args:
        owner: The account being erased.

    Returns:
        How many vendor resources were deleted.
    """
    erasable = await _erasable(owner)
    removed = 0
    # Two rows holding one key are one project: asked once.
    for key in dict.fromkeys(erasable.keys):
        client = ComposioClient(owner, APIKeyCredentials(api_key=key))
        try:
            removed += await _delete_each(client, owner, erasable.sessions)
        finally:
            await client.close()
    return removed


__all__ = ["Erasable", "erase_composio_account"]
