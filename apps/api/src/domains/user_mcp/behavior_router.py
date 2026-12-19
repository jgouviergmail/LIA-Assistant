"""What a personal MCP server will do, and each tool's own choices (ADR-368).

The routes that read and preview a server's behavior and record its tools' choices and
states — one tool, or every tool in one request (owner request 2026-12-18). Extracted from
``user_mcp/router.py`` for the file-size ratchet: the main router includes them where they
stood, so they keep its prefix, its capability guard and their registration order.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.user_mcp.behavior_schemas import (
    BehaviorPreview,
    BehaviorPreviewRequest,
    ServerBehavior,
    StrategyPreview,
    StrategyPreviewRequest,
    ToolConfirmationRequest,
    ToolConfirmationsRequest,
    ToolStateRequest,
    ToolStatesRequest,
)
from src.domains.user_mcp.behavior_service import MCPBehaviorService
from src.domains.users.models import User

behavior_router = APIRouter()


@behavior_router.post(
    "/strategy/preview",
    response_model=StrategyPreview,
    summary="Preview a confirmation strategy",
    description=(
        "What LIA would stop asking about across the account's servers if its "
        "confirmation strategy changed. Writes nothing."
    ),
)
async def preview_confirmation_strategy(
    request: StrategyPreviewRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> StrategyPreview:
    """The questions a strategy change would remove, server by server."""
    return await MCPBehaviorService(db).strategy_preview(user, request.mcp_hitl_required)


@behavior_router.get(
    "/{server_id}/behavior",
    response_model=ServerBehavior,
    summary="What a server will do",
    description="Who drives the server and when LIA asks, mode by mode and tool by tool.",
)
async def get_server_behavior(
    server_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ServerBehavior:
    """The synthesis of the server as stored."""
    return await MCPBehaviorService(db).behavior(server_id, user)


@behavior_router.post(
    "/{server_id}/behavior/preview",
    response_model=BehaviorPreview,
    summary="Preview a server's behavior",
    description=(
        "The synthesis under the form's candidate values, and what LIA would stop "
        "asking about. Writes nothing."
    ),
)
async def preview_server_behavior(
    server_id: UUID,
    request: BehaviorPreviewRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> BehaviorPreview:
    """The synthesis of the server as the form would leave it."""
    return await MCPBehaviorService(db).server_preview(server_id, user, request)


@behavior_router.put(
    "/{server_id}/tool-confirmations",
    response_model=ServerBehavior,
    summary="Choose when LIA asks before one tool",
    description=(
        "Always ask, never ask, or null to follow the levels below. A choice is "
        "bound to the tool's current declaration and refused for a tool the "
        "server's last catalogue does not list."
    ),
)
async def set_tool_confirmation(
    server_id: UUID,
    request: ToolConfirmationRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ServerBehavior:
    """Record the person's choice for one tool; answer with the server's synthesis."""
    behavior = await MCPBehaviorService(db).set_tool_choice(
        server_id, user, request.tool_name, request.choice
    )
    await db.commit()
    return behavior


@behavior_router.put(
    "/{server_id}/tool-confirmations/batch",
    response_model=ServerBehavior,
    summary="Choose when LIA asks before several tools at once",
    description=(
        "Always ask, never ask, or null, by tool name, written whole or not at all: one "
        "name the server's last catalogue does not list refuses the batch."
    ),
)
async def set_tool_confirmations(
    server_id: UUID,
    request: ToolConfirmationsRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ServerBehavior:
    """Record several tools' choices in one transaction; answer with the synthesis."""
    behavior = await MCPBehaviorService(db).set_tool_choices(server_id, user, request.choices)
    await db.commit()
    return behavior


@behavior_router.put(
    "/{server_id}/tool-states/batch",
    response_model=ServerBehavior,
    summary="Switch several tools off or back on at once",
    description=(
        "By tool name, written whole or not at all: off only for tools the server's last "
        "catalogue lists, on for any name."
    ),
)
async def set_tool_states(
    server_id: UUID,
    request: ToolStatesRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ServerBehavior:
    """Record several tools' states in one transaction; answer with the synthesis."""
    behavior = await MCPBehaviorService(db).set_tools_enabled(server_id, user, request.states)
    await db.commit()
    return behavior


@behavior_router.put(
    "/{server_id}/tool-states",
    response_model=ServerBehavior,
    summary="Switch one tool off or back on",
    description=(
        "A switched-off tool is never offered to LIA, in any mode. Off only for a tool the "
        "server's last catalogue lists; on for any name."
    ),
)
async def set_tool_state(
    server_id: UUID,
    request: ToolStateRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ServerBehavior:
    """Record one tool's state; answer with the server's synthesis."""
    behavior = await MCPBehaviorService(db).set_tool_enabled(
        server_id, user, request.tool_name, request.enabled
    )
    await db.commit()
    return behavior


__all__ = ["behavior_router"]
