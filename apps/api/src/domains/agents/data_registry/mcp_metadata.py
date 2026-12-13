"""Application-authored MCP presentation identity, separate from server fields."""

from collections.abc import Mapping
from typing import NotRequired, TypedDict
from urllib.parse import urlsplit

from src.core.field_names import FIELD_DISPLAY_ONLY
from src.domains.agents.data_registry.media import MediaSet, find_media, media_display
from src.domains.agents.data_registry.models import RegistryItemType


class MCPSource(TypedDict):
    version: int
    server_name: str
    tool_name: str
    server_url: NotRequired[str]


def mcp_server_origin(value: object) -> str:
    """Public HTTP origin only: MCP URLs can carry credentials in any path/query.

    Never persist those credentials as presentation metadata. Reject malformed
    URLs rather than trying to repair a browser navigation target.
    """
    if not isinstance(value, str) or len(value) > 2048:
        return ""
    if any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value:
        return ""
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return ""
        host = parsed.hostname.encode("idna").decode("ascii")
        if any(char in host for char in "<>\"'"):
            return ""
        host = f"[{host}]" if ":" in host else host
        port = f":{parsed.port}" if parsed.port is not None else ""
    except ValueError, UnicodeError:
        return ""
    return f"{parsed.scheme}://{host}{port}"


def mcp_item_payload(
    item: Mapping[str, object], server_name: str, tool_name: str, server_url: str = ""
) -> dict[str, object]:
    """One structured item of a result, its identity and its media held for display only.

    Args:
        item: One object of the server's list.
        server_name: The server's display name.
        tool_name: The tool called.
        server_url: The server's address (only its public origin is kept).

    Returns:
        The registry payload; its display-only part names the source and the media.
    """
    return {
        "server_name": server_name,
        "tool_name": tool_name,
        **item,
        "_mcp_structured": True,
        FIELD_DISPLAY_ONLY: mcp_source_display(
            server_name, tool_name, server_url, media=find_media(item)
        ),
    }


def mcp_source_display(
    server_name: str,
    tool_name: str,
    server_url: str = "",
    *,
    media: MediaSet | None = None,
) -> dict[str, object]:
    """The display-only fields of an MCP item: its source, and the media it names.

    Args:
        server_name: The server's display name.
        tool_name: The tool called.
        server_url: The server's address (only its public origin is kept).
        media: The pictures and videos the result names, when any (owner request
            2026-12-11); display-only, so no model reads them.

    Returns:
        The fields for ``RegistryItemMeta.display``.
    """
    source: MCPSource = {"version": 1, "server_name": server_name, "tool_name": tool_name}
    if origin := mcp_server_origin(server_url):
        source["server_url"] = origin
    return {"_mcp_source": source, **(media_display(media) if media is not None else {})}


def source_identity(value: object) -> MCPSource | None:
    if (
        not isinstance(value, dict)
        or type(value.get("version")) is not int
        or value.get("version") != 1
    ):
        return None
    server, tool = value.get("server_name"), value.get("tool_name")
    if not isinstance(server, str) or not isinstance(tool, str):
        return None
    source: MCPSource = {"version": 1, "server_name": server, "tool_name": tool}
    if origin := mcp_server_origin(value.get("server_url")):
        source["server_url"] = origin
    return source


def authoritative_mcp_source(item: object, display: Mapping[str, object]) -> MCPSource | None:
    """Historical registry metadata also wins over an externally forged marker."""
    kind = item.get("type") if isinstance(item, dict) else getattr(item, "type", None)
    if kind != RegistryItemType.MCP_RESULT:
        return None
    if source := source_identity(display.get("_mcp_source")):
        return source
    meta = item.get("meta") if isinstance(item, dict) else getattr(item, "meta", None)
    server = meta.get("source") if isinstance(meta, dict) else getattr(meta, "source", None)
    tool = meta.get("tool_name") if isinstance(meta, dict) else getattr(meta, "tool_name", None)
    return {
        "version": 1,
        "server_name": server.removeprefix("mcp_") if isinstance(server, str) else "MCP",
        "tool_name": tool if isinstance(tool, str) else "",
    }
