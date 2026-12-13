"""What the page is told about a server's icon, and the lookup the page asks for.

The page draws, in order: the icon found for the server's CURRENT address, a known
server's own icon (``public/mcp-icons``, shipped with the page), the generic glyph. It
asks for a lookup only when one is due (:func:`icon_view`), which the claim decides again
atomically (``UserMCPServerIconRepository.claim``): the same rule twice, proven equal on
PostgreSQL. The lookup holds no transaction while it asks the web (ADR-304): it claims
and commits, asks, then writes on its claim and commits.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

from src.core.constants import MCP_SERVER_ICON_RETRY_DAYS
from src.domains.user_mcp.icons import resolve_server_icon
from src.domains.user_mcp.platforms import platform_logo
from src.domains.user_mcp.server_icon_repository import UserMCPServerIconRepository
from src.infrastructure.mcp.known_servers import known_server_at

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.domains.user_mcp.models import UserMCPServer


class StoredIcon(Protocol):
    """What a stored icon row says (``UserMCPServerIcon``)."""

    @property
    def address_digest(self) -> str: ...

    @property
    def icon(self) -> str | None: ...

    @property
    def looked_up_at(self) -> datetime: ...


@dataclass(frozen=True, slots=True)
class ServerIconView:
    """What the page draws for a server, and whether it should ask for a lookup.

    Attributes:
        icon: The icon found for the current address (a WebP data URI), or None.
        known_icon: A known server's shipped icon file (``public/mcp-icons``), or None.
        due: Whether a lookup is due (never for a known server nor a platform's).
        platform_logo: A platform's server's logo of its item (drawn by the page), or None.
    """

    icon: str | None
    known_icon: str | None
    due: bool
    platform_logo: str | None = None


def address_digest(url: str) -> str:
    """The digest an icon row names its address by (never the address: it may hold a key)."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def icon_view(url: str, row: StoredIcon | None, *, now: datetime) -> ServerIconView:
    """What the page is told about a server's icon.

    Args:
        url: The server's current address.
        row: Its icon row, None when never looked up.
        now: The present (a nothing-found older than the retry delay is due again).

    Returns:
        The icon to draw and whether a lookup is due.
    """
    known = known_server_at(url)
    if known is not None:
        return ServerIconView(icon=None, known_icon=known.icon or None, due=False)
    if row is None or row.address_digest != address_digest(url):
        return ServerIconView(icon=None, known_icon=None, due=True)
    retry_before = now - timedelta(days=MCP_SERVER_ICON_RETRY_DAYS)
    due = row.icon is None and row.looked_up_at < retry_before
    return ServerIconView(icon=row.icon, known_icon=None, due=due)


async def icon_views(
    db: AsyncSession, servers: Sequence[UserMCPServer]
) -> dict[UUID, ServerIconView]:
    """What the page is told about each server's icon, in one read.

    Args:
        db: The session.
        servers: The servers of one listing.

    Returns:
        Each server's view, by server id.
    """
    rows = await UserMCPServerIconRepository(db).for_servers([server.id for server in servers])
    now = datetime.now(UTC)
    views: dict[UUID, ServerIconView] = {}
    for server in servers:
        logo = platform_logo(server)
        views[server.id] = (
            ServerIconView(icon=None, known_icon=None, due=False, platform_logo=logo)
            if logo is not None
            else icon_view(server.url, rows.get(server.id), now=now)
        )
    return views


async def look_up_server_icon(
    db: AsyncSession, server: UserMCPServer, *, user_id: UUID
) -> str | None:
    """Look a server's product icon up once for its current address, and store it.

    Args:
        db: The request's session; committed after the claim and after the write.
        server: The server, already checked as the person's.
        user_id: Whose lookup (the instance search's logging and read budget).

    Returns:
        The icon found by THIS lookup, or None: nothing found, or a lookup was not due
        (another tab's, or this address's, already ran) — the listing tells what is stored.
    """
    if platform_logo(server) is not None:
        # A platform's server shows its item's logo: its address is the platform's.
        return None
    # Read once, up front: what follows must not depend on the caller's expiry policy.
    server_id, url, name = server.id, server.url, server.name
    digest = address_digest(url)
    repository = UserMCPServerIconRepository(db)
    claimed_at = await repository.claim(server_id, digest, datetime.now(UTC))
    await db.commit()
    if claimed_at is None:
        return None
    icon = await resolve_server_icon(url, name, user_id=user_id)
    if icon is None:
        return None
    stored = await repository.store(server_id, digest, claimed_at, icon)
    await db.commit()
    return icon if stored else None
