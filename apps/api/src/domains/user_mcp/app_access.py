"""What an MCP App widget may still reach on a personal server, read before any RPC.

A widget rendered in an old message keeps calling its server through the proxy routes. The
person's latest decisions apply to it like to a run: a server switched off (or no longer
active) refuses every call and every read; a tool the person switched off refuses its call.
The mirror of ``shared_access.require_shared_mcp_access`` for the administrator's servers.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import AuthorizationError
from src.domains.user_mcp.models import UserMCPServer, UserMCPServerStatus
from src.domains.user_mcp.platforms import available_platforms, platform_usable
from src.domains.user_mcp.tool_disable_repository import UserMCPToolDisableRepository


async def require_personal_app_access(
    db: AsyncSession, server: UserMCPServer, *, tool_name: str | None = None
) -> None:
    """Refuse a widget's call or read the person's current choices no longer allow.

    Args:
        db: The request's session (the row was just read through its ownership check).
        server: The person's server.
        tool_name: The tool a call names; None for a resource read.

    Raises:
        AuthorizationError: ``MCP_SERVER_DISABLED`` for a server the person switched off,
            ``MCP_SERVER_UNAVAILABLE`` for one that is not active (authorization awaited,
            connection error), ``MCP_PLATFORM_UNAVAILABLE`` for a platform's server whose
            platform is off (ADR-413), ``MCP_TOOL_DISABLED`` for a switched-off tool.
    """
    if not server.is_enabled:
        raise AuthorizationError(detail={"error_code": "MCP_SERVER_DISABLED"})
    if server.status != UserMCPServerStatus.ACTIVE.value:
        raise AuthorizationError(detail={"error_code": "MCP_SERVER_UNAVAILABLE"})
    if server.managed_by and not platform_usable(
        server, await available_platforms(db, server.user_id)
    ):
        raise AuthorizationError(detail={"error_code": "MCP_PLATFORM_UNAVAILABLE"})
    if tool_name is None:
        return
    disabled = await UserMCPToolDisableRepository(db).disabled_for([server.id])
    if tool_name in disabled.get(server.id, frozenset()):
        raise AuthorizationError(detail={"error_code": "MCP_TOOL_DISABLED"})
