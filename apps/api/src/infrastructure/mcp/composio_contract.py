"""The Composio port the assistant's operations use (ADR-413); they never import its owner.

``user_mcp`` implements it and the startup installs it, like the personal MCP state
gateway: the assistant reads the person's catalogue and connects, disconnects or
chooses tools through these typed views, never through ``domains.user_mcp``. A refusal
crosses the port as its closed code (:class:`ComposioPortRefusal`), never the vendor's
words.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import UUID

#: Where the person stands with a toolkit: no server, one connected, one switched off,
#: one awaiting its authorization, one in error.
ToolkitState = Literal["available", "connected", "disabled", "pending", "error"]
#: How a toolkit connects: nothing to do, Composio's own app, an app Composio registers,
#: credentials the person enters, or an auth config the person's project must hold.
ToolkitConnectionKind = Literal["none", "managed", "oauth", "credentials", "setup"]
#: What a connection started: usable now, a page to authorize on, or prepared elsewhere.
ConnectStatus = Literal["connected", "authorize", "pending"]


@dataclass(frozen=True, slots=True)
class ComposioToolkitView:
    """One toolkit and where the person stands with it."""

    slug: str
    name: str
    description: str
    tools_count: int
    connection: ToolkitConnectionKind
    state: ToolkitState
    server_id: UUID | None


@dataclass(frozen=True, slots=True)
class ComposioPageView:
    """One page of the catalogue and its exact total."""

    items: tuple[ComposioToolkitView, ...]
    total: int


@dataclass(frozen=True, slots=True)
class ComposioServerView:
    """One of the person's Composio servers."""

    server_id: UUID
    name: str
    toolkit: str
    status: str
    is_enabled: bool


@dataclass(frozen=True, slots=True)
class ComposioToolView:
    """One tool of a toolkit, and whether the person's server exposes it."""

    slug: str
    name: str
    description: str
    read_only: bool
    exposed: bool


@dataclass(frozen=True, slots=True)
class ComposioConnectView:
    """What a connection started."""

    server_id: UUID
    status: ConnectStatus
    redirect_url: str | None


class ComposioPortRefusal(Exception):
    """A Composio request refused, by its closed code (``COMPOSIO_*``)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class ComposioPort(Protocol):
    """The person's Composio, as the assistant's operations reach it.

    Every method raises :class:`ComposioPortRefusal` on a refusal; none holds a
    database session across a call to the vendor.
    """

    async def catalogue(
        self,
        actor_id: UUID,
        *,
        query: str,
        category: str | None,
        state: ToolkitState | None,
        offset: int,
        limit: int,
    ) -> ComposioPageView: ...

    async def toolkit(self, actor_id: UUID, slug: str) -> ComposioToolkitView: ...

    async def server(self, actor_id: UUID, server_id: UUID) -> ComposioServerView: ...

    async def tools(self, actor_id: UUID, server_id: UUID) -> tuple[ComposioToolView, ...]: ...

    async def connect(self, actor_id: UUID, slug: str) -> ComposioConnectView: ...

    async def disconnect(self, actor_id: UUID, server_id: UUID) -> bool: ...

    async def choose_tools(self, actor_id: UUID, server_id: UUID, chosen: list[str]) -> None: ...


_port: ComposioPort | None = None


def configure_composio_port(port: ComposioPort | None) -> ComposioPort | None:
    """Install (or withdraw) the port; answers the one it replaces."""
    global _port
    previous, _port = _port, port
    return previous


def get_composio_port() -> ComposioPort:
    """The installed port.

    Raises:
        ComposioPortRefusal: ``COMPOSIO_PLATFORM_UNAVAILABLE`` when none is installed.
    """
    if _port is None:
        raise ComposioPortRefusal("COMPOSIO_PLATFORM_UNAVAILABLE")
    return _port


__all__ = [
    "ComposioConnectView",
    "ComposioPageView",
    "ComposioPort",
    "ComposioPortRefusal",
    "ComposioServerView",
    "ComposioToolView",
    "ComposioToolkitView",
    "ConnectStatus",
    "ToolkitConnectionKind",
    "ToolkitState",
    "configure_composio_port",
    "get_composio_port",
]
