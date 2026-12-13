"""The rows of the person's Composio servers: claimed before anything exists at the vendor.

A connection CLAIMS its row first, under the account's creation lock every creation path
takes, re-reading under it: two connections of one toolkit at once — a double click, two
tabs — leave one row, the second told it exists, so no second Composio session is ever
created (the partial unique index is the database's own net). The row waits on the
vendor's origin, ``auth_required``, until its session and its authorization arrive; a
claim whose session cannot be created is released. Each function runs on its caller's
session and never commits: the caller ends its transaction before any network call.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import MCP_DEFAULT_TIMEOUT_SECONDS
from src.domains.connectors.clients.composio_models import ComposioToolkit
from src.domains.user_mcp.composio.errors import ComposioRefusal, refuse
from src.domains.user_mcp.models import UserMCPAuthType, UserMCPServer, UserMCPServerStatus
from src.domains.user_mcp.platforms import ManagedPlatform
from src.domains.user_mcp.repository import UserMCPServerRepository

#: The longest name a server takes (the public form's bound).
_NAME_MAX = 100
#: A routing description's bound (the public form's).
_DESCRIPTION_MAX = 500
#: What a second server of one toolkit's name is told apart by.
_BRAND = "Composio"


@dataclass(frozen=True, slots=True)
class ClaimedServer:
    """A Composio server's row, as a claim found or made it.

    Attributes:
        server_id: The row.
        created: Whether THIS claim made it (False: it existed).
        status: Its status.
        is_enabled: Whether the person left it on.
        state: Its ``managed_state`` (a copy).
    """

    server_id: UUID
    created: bool
    status: str
    is_enabled: bool
    state: dict[str, Any]


def _claimed(server: UserMCPServer, *, created: bool) -> ClaimedServer:
    state = server.managed_state if isinstance(server.managed_state, dict) else {}
    return ClaimedServer(server.id, created, server.status, server.is_enabled, dict(state))


async def find_server(db: AsyncSession, user_id: UUID, toolkit: str) -> UserMCPServer | None:
    """The account's Composio server of a toolkit, if any.

    Args:
        db: The caller's session.
        user_id: The account.
        toolkit: The toolkit's slug.

    Returns:
        The row, or None.
    """
    statement = select(UserMCPServer).where(
        UserMCPServer.user_id == user_id,
        UserMCPServer.managed_by == ManagedPlatform.COMPOSIO.value,
        UserMCPServer.managed_item == toolkit,
    )
    result: UserMCPServer | None = await db.scalar(statement)
    return result


async def _free_name(repository: UserMCPServerRepository, user_id: UUID, base: str) -> str:
    """The toolkit's name, told apart from the person's own servers when it is taken."""
    stem = base[: _NAME_MAX - len(_BRAND) - 8].strip() or _BRAND
    candidates = [base[:_NAME_MAX], f"{stem} ({_BRAND})"]
    candidates.extend(f"{stem} ({_BRAND} {index})" for index in range(2, 100))
    for name in candidates:
        if not await repository.get_by_name_for_user(user_id, name):
            return name
    refuse(ComposioRefusal.SERVER_LIMIT, 409)


async def claim_server(db: AsyncSession, user_id: UUID, toolkit: ComposioToolkit) -> ClaimedServer:
    """Claim the account's row for a toolkit, or find the one that exists.

    Args:
        db: The caller's session (it commits the claim before any network call).
        user_id: The account.
        toolkit: The toolkit, as the vendor describes it.

    Returns:
        The claim; ``created`` says whether this call made the row.

    Raises:
        BaseAPIException: ``COMPOSIO_SERVER_LIMIT`` when the account holds its maximum.
    """
    existing = await find_server(db, user_id, toolkit.slug)
    if existing is not None:
        return _claimed(existing, created=False)
    repository = UserMCPServerRepository(db)
    await repository.lock_owner_for_creation(user_id)
    # Re-read under the lock: a concurrent claim committed while this one waited.
    existing = await find_server(db, user_id, toolkit.slug)
    if existing is not None:
        return _claimed(existing, created=False)
    if await repository.count_for_user(user_id) >= settings.mcp_user_max_servers_per_user:
        refuse(ComposioRefusal.SERVER_LIMIT, 409)
    server = await repository.create(
        {
            "user_id": user_id,
            "name": await _free_name(repository, user_id, toolkit.name),
            # The vendor's origin until the session's own endpoint is known.
            "url": settings.composio_api_base_url,
            "auth_type": UserMCPAuthType.MANAGED.value,
            "status": UserMCPServerStatus.AUTH_REQUIRED.value,
            "is_enabled": True,
            "domain_description": toolkit.description[:_DESCRIPTION_MAX] or None,
            "timeout_seconds": MCP_DEFAULT_TIMEOUT_SECONDS,
            "iterative_mode": False,
            "managed_by": ManagedPlatform.COMPOSIO.value,
            "managed_item": toolkit.slug,
            "managed_state": {"phase": "claimed"},
        }
    )
    return _claimed(server, created=True)


async def load_server(db: AsyncSession, user_id: UUID, server_id: UUID) -> UserMCPServer:
    """One of the account's Composio servers.

    Args:
        db: The caller's session.
        user_id: The account.
        server_id: The server.

    Returns:
        The row.

    Raises:
        BaseAPIException: ``COMPOSIO_NOT_MANAGED`` for a server that is not one (or not
            the account's: its existence is not told).
    """
    server = await db.get(UserMCPServer, server_id)
    if (
        server is None
        or server.user_id != user_id
        or server.managed_by != ManagedPlatform.COMPOSIO.value
    ):
        refuse(ComposioRefusal.NOT_MANAGED, 404)
    return server


def with_state(server: UserMCPServer, **facts: Any) -> dict[str, Any]:
    """The server's ``managed_state`` with these facts — a NEW dict (never in place)."""
    current = server.managed_state if isinstance(server.managed_state, dict) else {}
    return {**current, **facts}
