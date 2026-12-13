"""The one door to a managed platform's key, and the auth it travels in (ADR-413).

A platform's server holds no credential: its key stays in the person's platform
connector. ``platform_key`` reads it — in a session of its own, closed before the
request goes on (ADR-304), stamping nothing (« last used » belongs to the acting door)
— and refuses while the platform is unavailable (its capability off, its connector not
active). ``MCPPlatformAuth`` puts it in the platform's header, holding it at most
``MCP_PLATFORM_KEY_CACHE_SECONDS``: a connector switched off, deleted or rotated reaches
every pooled connection of every worker within that delay, without a signal. A request
never leaves without its key.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from time import monotonic
from uuid import UUID

import httpx2

from src.core.constants import MCP_PLATFORM_KEY_CACHE_SECONDS
from src.domains.connectors.api_key_credentials import stored_api_key_credentials
from src.domains.connectors.models import ConnectorStatus
from src.domains.connectors.repository import ConnectorRepository
from src.domains.feature_switches.registry import is_capability_enabled
from src.domains.user_mcp.platforms import PLATFORMS, ManagedPlatform
from src.infrastructure.database.session import get_db_context
from src.infrastructure.mcp.auth import outside_transport_cancellation
from src.infrastructure.mcp.catalogue_fingerprint import canonical_fingerprint


class PlatformUnavailableError(Exception):
    """A platform's server cannot be reached now: its capability or its connector is off.

    Attributes:
        platform: The platform.
    """

    def __init__(self, platform: ManagedPlatform) -> None:
        super().__init__(f"managed platform unavailable: {platform.value}")
        self.platform = platform


async def platform_key(owner_id: UUID, platform: ManagedPlatform) -> str:
    """The platform's key, read from the owner's connector.

    Args:
        owner_id: The account whose connector holds the key.
        platform: The platform.

    Returns:
        The key.

    Raises:
        PlatformUnavailableError: The capability is off, or the connector is not active
            or holds no key.
    """
    declaration = PLATFORMS[platform]
    if not await is_capability_enabled(declaration.capability):
        raise PlatformUnavailableError(platform)
    async with get_db_context() as db:
        connector = await ConnectorRepository(db).get_by_user_and_type(
            owner_id, declaration.connector_type
        )
        credentials = (
            stored_api_key_credentials(connector)
            if connector is not None and connector.status == ConnectorStatus.ACTIVE
            else None
        )
    if credentials is None or not credentials.api_key:
        raise PlatformUnavailableError(platform)
    return credentials.api_key


class MCPPlatformAuth(httpx2.Auth):
    """The platform's key in its header, read through the one door, held briefly."""

    requires_response_body = False

    def __init__(self, owner_id: UUID, platform: ManagedPlatform, selection: str = "") -> None:
        self.owner_id = owner_id
        self.platform = platform
        self.selection = selection
        self._key: str | None = None
        self._read_at = 0.0

    @property
    def catalogue_identity(self) -> str:
        """The owner, the platform and the person's chosen tools — never the key."""
        return canonical_fingerprint(
            {
                "platform": self.platform.value,
                "owner": str(self.owner_id),
                "selection": self.selection,
            }
        )

    async def _current_key(self) -> str:
        if self._key is None or monotonic() - self._read_at > MCP_PLATFORM_KEY_CACHE_SECONDS:
            # Shielded: the MCP transport cancels its task group at every await.
            self._key = await outside_transport_cancellation(
                lambda: platform_key(self.owner_id, self.platform)
            )
            self._read_at = monotonic()
        return self._key

    async def async_auth_flow(
        self, request: httpx2.Request
    ) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
        """Send the request with the platform's key.

        Raises:
            PlatformUnavailableError: Before anything is sent, when the platform is off.
        """
        request.headers[PLATFORMS[self.platform].header_name] = await self._current_key()
        yield request

    def sync_auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        """Refused: a platform's key is read asynchronously, and MCP clients are async."""
        raise RuntimeError("MCPPlatformAuth is asynchronous")


__all__ = ["MCPPlatformAuth", "PlatformUnavailableError", "platform_key"]
