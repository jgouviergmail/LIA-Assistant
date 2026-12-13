"""The Composio port the assistant's operations reach (ADR-413), on the settings' flows.

Each method runs the very flow the settings run (``catalogue``, ``connection``), in
sessions of its own, none held across a call to the vendor; a refusal leaves as its
closed code (:class:`ComposioPortRefusal`). A connection the assistant starts returns
to the web settings: the chat holds no native shell's state.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TypeVar
from uuid import UUID

from sqlalchemy import select

from src.core.exceptions import BaseAPIException
from src.domains.connectors.clients.composio_models import ComposioError
from src.domains.user_mcp.composio import connection
from src.domains.user_mcp.composio.catalogue import CatalogueQuery, catalogue_page, read_toolkits
from src.domains.user_mcp.composio.errors import VENDOR_REFUSALS, ComposioRefusal
from src.domains.user_mcp.composio.rows import load_server
from src.domains.user_mcp.composio.schemas import ComposioToolkitItem
from src.domains.user_mcp.models import UserMCPServer
from src.domains.user_mcp.platform_credentials import PlatformUnavailableError
from src.domains.user_mcp.platforms import ManagedPlatform
from src.infrastructure.database.session import get_db_context
from src.infrastructure.mcp.composio_contract import (
    ComposioConnectView,
    ComposioPageView,
    ComposioPortRefusal,
    ComposioServerView,
    ComposioToolkitView,
    ComposioToolView,
    ToolkitState,
)

_T = TypeVar("_T")


def _code_of(error: BaseAPIException) -> str:
    code = error.detail.get("error_code") if isinstance(error.detail, dict) else None
    return code if isinstance(code, str) else ComposioRefusal.UNAVAILABLE.value


async def _refused_as_codes(act: Callable[[], Awaitable[_T]]) -> _T:
    """Run a flow; a refusal leaves as its closed code, never as an HTTP exception."""
    try:
        return await act()
    except PlatformUnavailableError as error:
        raise ComposioPortRefusal(ComposioRefusal.PLATFORM_UNAVAILABLE.value) from error
    except ComposioError as error:
        raise ComposioPortRefusal(VENDOR_REFUSALS[error.code][0].value) from error
    except BaseAPIException as error:
        raise ComposioPortRefusal(_code_of(error)) from error


def _view(item: ComposioToolkitItem) -> ComposioToolkitView:
    return ComposioToolkitView(
        slug=item.slug,
        name=item.name,
        description=item.description,
        tools_count=item.tools_count,
        connection=item.connection,
        state=item.state,
        server_id=item.server_id,
    )


class ComposioAssistantPort:
    """The settings' Composio flows, for the assistant's operations."""

    async def catalogue(
        self,
        actor_id: UUID,
        *,
        query: str,
        category: str | None,
        state: ToolkitState | None,
        offset: int,
        limit: int,
    ) -> ComposioPageView:
        """One page of the person's catalogue (the vendor read on their key, cached)."""
        async with get_db_context() as db:
            rows = list(
                await db.scalars(
                    select(UserMCPServer).where(
                        UserMCPServer.user_id == actor_id,
                        UserMCPServer.managed_by == ManagedPlatform.COMPOSIO.value,
                    )
                )
            )
        toolkits = await _refused_as_codes(lambda: read_toolkits(actor_id))
        page = catalogue_page(toolkits, rows, CatalogueQuery(query, category, state, offset, limit))
        return ComposioPageView(items=tuple(_view(item) for item in page.items), total=page.total)

    async def toolkit(self, actor_id: UUID, slug: str) -> ComposioToolkitView:
        """One toolkit of the person's catalogue, by its exact slug."""
        page = await self.catalogue(
            actor_id, query="", category=None, state=None, offset=0, limit=10_000
        )
        found = next((item for item in page.items if item.slug == slug), None)
        if found is None:
            raise ComposioPortRefusal(ComposioRefusal.NOT_FOUND.value)
        return found

    async def server(self, actor_id: UUID, server_id: UUID) -> ComposioServerView:
        """One of the person's Composio servers."""

        async def read() -> ComposioServerView:
            async with get_db_context() as db:
                row = await load_server(db, actor_id, server_id)
                return ComposioServerView(
                    server_id=row.id,
                    name=row.name,
                    toolkit=str(row.managed_item),
                    status=row.status,
                    is_enabled=row.is_enabled,
                )

        return await _refused_as_codes(read)

    async def tools(self, actor_id: UUID, server_id: UUID) -> tuple[ComposioToolView, ...]:
        """Every tool of a server's toolkit, and which it exposes."""
        answer = await _refused_as_codes(lambda: connection.tools_of(actor_id, server_id))
        return tuple(
            ComposioToolView(
                slug=tool.slug,
                name=tool.name,
                description=tool.description,
                read_only=tool.read_only,
                exposed=tool.exposed,
            )
            for tool in answer.tools
        )

    async def connect(self, actor_id: UUID, slug: str) -> ComposioConnectView:
        """Connect a toolkit; its authorization, if any, returns to the web settings."""
        answer = await _refused_as_codes(
            lambda: connection.connect_toolkit(actor_id, slug, native=False)
        )
        return ComposioConnectView(
            server_id=answer.server_id, status=answer.status, redirect_url=answer.redirect_url
        )

    async def disconnect(self, actor_id: UUID, server_id: UUID) -> bool:
        """Disconnect; answers whether the vendor's session and accounts were removed."""
        answer = await _refused_as_codes(lambda: connection.disconnect(actor_id, server_id))
        return answer.vendor_cleared

    async def choose_tools(self, actor_id: UUID, server_id: UUID, chosen: list[str]) -> None:
        """Expose exactly these tools."""
        await _refused_as_codes(lambda: connection.choose_tools(actor_id, server_id, chosen))


__all__ = ["ComposioAssistantPort"]
