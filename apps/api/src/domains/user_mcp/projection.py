"""One original UI metadata projection for HTTP and native personal management."""

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.capability_origin import CapabilityOrigin, CapabilityShare
from src.domains.shared.capability_origins import capability_origins
from src.domains.shared.capability_shares import capability_shares
from src.domains.user_mcp.icon_lookup import ServerIconView, icon_views
from src.domains.user_mcp.models import (
    UserMCPAuthType,
    UserMCPServer,
    UserMCPServerStatus,
)
from src.domains.user_mcp.platforms import available_platforms, platform_usable
from src.domains.user_mcp.schemas import (
    MCPDiscoveredToolResponse,
    UserMCPServerResponse,
)
from src.infrastructure.mcp.catalogue_snapshot import parse_catalogue_snapshot
from src.infrastructure.mcp.confirmation import (
    ServerToolConfirmations,
    StoredToolChoice,
    suspended_choices,
)

if TYPE_CHECKING:
    from src.domains.user_mcp.service import UserMCPServerService

#: What a listing that did not read the icons says about one.
_NO_ICON = ServerIconView(icon=None, known_icon=None, due=False)


def server_to_response(
    server: UserMCPServer,
    service: UserMCPServerService,
    *,
    tools_offset: int = 0,
    tools_limit: int | None = None,
    include_tool_schemas: bool = True,
    shared_origin: CapabilityOrigin | None = None,
    shared_with: Sequence[CapabilityShare] = (),
    tool_choices: Mapping[str, StoredToolChoice] | None = None,
    disabled_tools: frozenset[str] = frozenset(),
    icon: ServerIconView | None = None,
    platform_available: bool | None = None,
) -> UserMCPServerResponse:
    tools: list[MCPDiscoveredToolResponse] = []
    tool_count = 0
    # Every shape the column ever held (snapshot, legacy list or dict), one parser.
    tool_list = parse_catalogue_snapshot(server.discovered_tools_cache).tools
    if tool_list:
        tool_count = len(tool_list)
        end = tools_offset + tools_limit if tools_limit is not None else None
        confirmations = ServerToolConfirmations(False, tool_choices or {})
        tools = []
        for t in tool_list[tools_offset:end]:
            name = t.get("name", t.get("tool_name", ""))
            own = confirmations.for_tool({**t, "name": name})
            tools.append(
                MCPDiscoveredToolResponse(
                    tool_name=name,
                    description=t.get("description", ""),
                    input_schema=t.get("input_schema", {}) if include_tool_schemas else {},
                    title=t.get("title"),
                    choice=own.choice,
                    choice_suspended=own.suspended,
                    enabled=name not in disabled_tools,
                )
            )
    metadata = service.build_response_metadata(server)
    # Not read: says nothing, and asks for nothing (a lookup is the listing's to offer).
    shown = icon or _NO_ICON
    return UserMCPServerResponse(
        shared_origin=shared_origin,
        shared_with=list(shared_with),
        id=server.id,
        name=server.name,
        url=server.url,
        auth_type=UserMCPAuthType(server.auth_type),
        status=UserMCPServerStatus(server.status),
        is_enabled=server.is_enabled,
        plugin_id=server.plugin_id,
        domain_description=server.domain_description,
        timeout_seconds=server.timeout_seconds,
        hitl_required=server.hitl_required,
        iterative_mode=server.iterative_mode,
        react_expand_iterative=server.react_expand_iterative,
        suspended_tool_choices=suspended_choices(tool_list, tool_choices or {}),
        disabled_tool_count=sum(
            1 for tool in tool_list if tool.get("name", tool.get("tool_name")) in disabled_tools
        ),
        header_name=metadata["header_name"],
        has_credentials=metadata["has_credentials"],
        has_oauth_credentials=metadata["has_oauth_credentials"],
        oauth_scopes=metadata["oauth_scopes"],
        oauth_redirections=metadata["oauth_redirections"],
        tool_count=tool_count,
        tools=tools,
        icon=shown.icon,
        known_icon=shown.known_icon,
        icon_due=shown.due,
        platform_logo=shown.platform_logo,
        managed_by=server.managed_by,
        managed_item=server.managed_item,
        platform_available=platform_available if server.managed_by else None,
        last_connected_at=server.last_connected_at,
        last_used_at=server.last_used_at,
        last_error=server.last_error,
        created_at=server.created_at,
        updated_at=server.updated_at,
    )


async def owned_server_response(
    db: AsyncSession, server: UserMCPServer, service: UserMCPServerService
) -> UserMCPServerResponse:
    origins = await capability_origins(db, server.user_id, "mcp", [server.id])
    shares = await capability_shares(db, server.user_id, "mcp", [server.id])
    choices = await service.repository.tool_choices([server.id])
    disabled = await service.repository.disabled_tools([server.id])
    icons = await icon_views(db, [server])
    available = await available_platforms(db, server.user_id) if server.managed_by else frozenset()
    return server_to_response(
        server,
        service,
        shared_origin=origins.get(server.id),
        shared_with=shares.get(server.id, ()),
        tool_choices=choices.get(server.id),
        disabled_tools=disabled.get(server.id, frozenset()),
        icon=icons.get(server.id),
        platform_available=platform_usable(server, available),
    )
