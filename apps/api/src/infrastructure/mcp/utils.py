"""
MCP Shared Utilities.

Provides helpers shared by both admin and user MCP subsystems:
- ``extract_app_meta``: Extract MCP Apps metadata from SDK Tool objects.
- ``is_app_only``: Check if a tool is iframe-only (not exposed to LLM).
- ``offered_to_model``: whether a run registers a tool (not iframe-only, not switched off).
- ``build_mcp_app_output``: Build a UnifiedToolOutput for MCP Apps (interactive widgets).
- ``unwrap_exception_group`` / ``is_modern_only_rejection`` /
  ``MCPModernOnlyServerError``: root-cause surfacing for anyio-wrapped
  transport failures and protocol-revision rejections (ADR-224).
- ``build_client_info``: LIA's ``clientInfo`` identity for the MCP handshake.

Phase: evolution F2.5 — MCP Apps
Created: 2026-03-04
"""

from __future__ import annotations

import json
import time
from collections.abc import Collection, Container, Mapping
from contextlib import suppress
from typing import Any

import httpx2
from mcp.shared.exceptions import MCPError
from mcp.types import Implementation

from src.core.config import settings
from src.core.constants import (
    MCP_APP_RESULT_CONTENT_MAX_BYTES,
    MCP_CLIENT_INFO_NAME,
    MCP_ERROR_UNSUPPORTED_PROTOCOL_VERSION,
)
from src.core.field_names import FIELD_REGISTRY_ID
from src.domains.agents.constants import CONTEXT_DOMAIN_MCP_APPS
from src.domains.agents.data_registry.models import (
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
    generate_registry_id,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.infrastructure.mcp.semantic_observations import observation_notice


def extract_output_schema(tool: object) -> dict[str, Any] | None:
    """Keep the SDK's declared output contract, if it is an actual schema object."""
    declared = getattr(tool, "output_schema", None)
    return declared if isinstance(declared, dict) else None


class MCPResultText(str):
    """The compatible text transport, carrying what the server sent beside the words.

    MCP servers may return structuredContent AND human-readable caveats. The
    adapters copy those caveats into their model data before this transient
    transport value crosses any serialisation boundary. The words are the string
    every reader already reads; the content blocks the server sent (pictures
    included) and the result's ``_meta`` ride beside them for the readers that
    show them — a widget, a card — never for the model (owner request 2026-12-11).
    """

    text_content: str
    blocks: tuple[dict[str, Any], ...]
    meta: dict[str, Any]

    def __new__(
        cls,
        value: str,
        *,
        text_content: str = "",
        blocks: tuple[dict[str, Any], ...] = (),
        meta: dict[str, Any] | None = None,
    ) -> MCPResultText:
        instance = super().__new__(cls, value)
        instance.text_content = text_content
        instance.blocks = blocks
        instance.meta = meta or {}
        return instance


def result_text_data(raw_result: str) -> dict[str, str]:
    """Publish received auxiliary notes; ordinary text results already carry theirs."""
    if isinstance(raw_result, MCPResultText) and raw_result.text_content:
        return {"mcp_text": raw_result.text_content}
    return {}


def result_blocks(raw_result: str) -> tuple[dict[str, Any], ...]:
    """The content blocks a result carried, in their wire form; none for plain text."""
    return raw_result.blocks if isinstance(raw_result, MCPResultText) else ()


def result_meta(raw_result: str) -> dict[str, Any]:
    """The result's ``_meta`` as the server sent it; empty for plain text."""
    return raw_result.meta if isinstance(raw_result, MCPResultText) else {}


def _wire_blocks(result: object) -> tuple[dict[str, Any], ...]:
    """Every content block of an SDK result in its wire form (``mimeType``, not ``mime_type``)."""
    content = getattr(result, "content", None)
    blocks: list[dict[str, Any]] = []
    for block in content if isinstance(content, list) else []:
        dump = getattr(block, "model_dump", None)
        if not callable(dump):
            continue
        wire = dump(mode="json", by_alias=True, exclude_none=True)
        if isinstance(wire, dict):
            blocks.append(wire)
    return tuple(blocks)


def _result_meta(result: object) -> dict[str, Any]:
    """The result's ``_meta``, only when it is the JSON object the protocol declares."""
    meta = getattr(result, "meta", None)
    if not isinstance(meta, dict):
        return {}
    try:
        json.dumps(meta)
    except TypeError, ValueError:
        return {}
    return meta


def structured_result_text(result: object) -> str | None:
    """Preserve MCP structuredContent through the existing text transport seam."""
    structured = getattr(result, "structured_content", None)
    if not isinstance(structured, dict):
        return None
    try:
        serialized = json.dumps(structured, ensure_ascii=False)
    except TypeError, ValueError:
        return None
    notes: list[str] = []
    content = getattr(result, "content", None)
    for block in content if isinstance(content, list) else []:
        text = getattr(block, "text", None)
        if not isinstance(text, str) or not text:
            continue
        with suppress(ValueError, TypeError):
            # The backwards-compatible text copy is often exactly the same
            # structuredContent JSON; it is the same facts, not a caveat.
            if json.loads(text) == structured:
                continue
        notes.append(text)
    return MCPResultText(serialized, text_content="\n".join(notes))


def decode_mcp_result(raw_result: str) -> object:
    """Expose received JSON objects/lists as data; retain other text verbatim.

    The text is a plain ``str``: the transport (``MCPResultText``) never crosses a
    serialisation boundary.
    """
    try:
        decoded = json.loads(raw_result)
    except ValueError, TypeError:
        return str(raw_result)
    return decoded if isinstance(decoded, dict | list) else str(raw_result)


def mcp_result_text(result: object) -> str:
    """A tool result as LIA reads it: its words, and what it sent beside them.

    The one transport of both pools (admin and personal servers). The words prefer
    complete structured content; a result that sent nothing but text and no ``_meta``
    stays a plain string, exactly as before.

    Args:
        result: The SDK's ``CallToolResult``.

    Returns:
        The words, as an ``MCPResultText`` carrying the content blocks and the
        ``_meta`` whenever the server sent anything beyond plain text.
    """
    blocks = _wire_blocks(result)
    meta = _result_meta(result)
    structured_text = structured_result_text(result)
    if structured_text is not None:
        return MCPResultText(
            structured_text,
            text_content=getattr(structured_text, "text_content", ""),
            blocks=blocks,
            meta=meta,
        )
    text = "\n".join(
        block.text for block in getattr(result, "content", []) if hasattr(block, "text")
    )
    if meta or any(block.get("type") != "text" for block in blocks):
        return MCPResultText(text, blocks=blocks, meta=meta)
    return text


class MCPAuthRequiredError(RuntimeError):
    """A user MCP server refuses service until the user re-authenticates it.

    Raised as a FAST refusal when the stored status already says
    ``auth_required``: every call to that server is doomed until the user
    reconnects it, so hammering the token endpoint again (six 400s in one
    turn, measured 2026-09-02) only hides the remedy. The message is
    deliberately self-contained — it is the only signal the reasoning model
    gets, and the model is what relays the remedy to the user.
    """

    def __init__(self, server_name: str) -> None:
        self.server_name = server_name
        super().__init__(
            f"MCP server '{server_name}' requires re-authentication: its "
            "OAuth session is no longer valid. Do not retry this tool and do "
            "not call this server's other tools this turn - they will fail "
            "the same way. Tell the user to reconnect the server in "
            "Settings > MCP servers."
        )


class MCPModernOnlyServerError(RuntimeError):
    """The MCP server rejected every protocol revision this client speaks.

    LIA's dual-era client speaks revision 2026-07-28 AND falls back to the
    legacy ``initialize`` handshake; a rejection therefore means the server
    only accepts revisions outside that range. The message is deliberately
    self-contained: this diagnostic is the only signal the user ever sees
    (spec 2026-07-28, Versioning & Compatibility).
    """

    def __init__(self) -> None:
        super().__init__(
            "This MCP server rejected every protocol revision this LIA "
            "version speaks (2026-07-28 and the legacy handshake down to "
            "2024-11-05). The server likely requires a newer MCP revision — "
            "check the server's documentation or update LIA."
        )


def unwrap_exception_group(exc: BaseException) -> BaseException:
    """Recursively unwrap single-child ``ExceptionGroup`` nesting.

    The MCP SDK's transports run inside anyio TaskGroups: a failure gets
    wrapped in one ``ExceptionGroup`` per nesting level, and ``str(exc)``
    then reads "unhandled errors in a TaskGroup" — hiding the root cause.
    Groups with several children are returned as-is (no arbitration).

    Args:
        exc: Any exception, possibly nested in ExceptionGroups.

    Returns:
        The innermost single cause, or ``exc`` unchanged.
    """
    while isinstance(exc, BaseExceptionGroup) and len(exc.exceptions) == 1:
        exc = exc.exceptions[0]
    return exc


def is_modern_only_rejection(exc: BaseException) -> bool:
    """Whether an exception is a modern-only server rejecting a legacy client.

    Two rejection shapes exist on the wire (spec 2026-07-28, compatibility
    matrix):

    - Streamable HTTP: the request is rejected with ``400 Bad Request``
      (missing/unacceptable protocol headers) — the SDK surfaces
      ``httpx2.HTTPStatusError``.
    - A server that parses JSON-RPC answers
      ``UnsupportedProtocolVersionError`` (``-32022``).

    Args:
        exc: The root-cause exception (already unwrapped).

    Returns:
        True when the failure identifies a protocol-revision rejection.
    """
    if isinstance(exc, httpx2.HTTPStatusError):
        return exc.response.status_code == 400
    if isinstance(exc, MCPError):
        # bool(): the SDK's ErrorData.code resolves as Any under MyPy strict.
        return bool(exc.code == MCP_ERROR_UNSUPPORTED_PROTOCOL_VERSION)
    return False


def build_client_info() -> Implementation:
    """MCP ``clientInfo`` identifying LIA in the handshake (spec SHOULD).

    Returns:
        Implementation with the LIA client name and the running app version.
    """
    return Implementation(name=MCP_CLIENT_INFO_NAME, version=settings.app_version)


def drop_none_values(
    arguments: dict[str, Any], *, keep_nullable: Container[str] = ()
) -> dict[str, Any]:
    """Drop top-level keys whose value is ``None`` from MCP tool arguments.

    Optional MCP parameters left unset are materialised as ``None`` by the
    Pydantic args schema (``Field(default=None)``). Forwarding them verbatim
    makes strictly-typed MCP servers (e.g. Go-based) reject the call with
    ``parameter X is not of type string, is <nil>``. Per the MCP/JSON-RPC
    convention an unset optional must be omitted, not sent as ``null``.

    Explicitly nullable fields retain null, including required cursors. Other
    ``None`` values are removed — falsy-but-valid values (``False``, ``0``, ``""``,
    ``[]``) are preserved. Non-recursive by design: nested objects pass as-is.

    Args:
        arguments: Tool arguments mapping (keyword args from the LLM/schema).
        keep_nullable: Wire names whose server contract explicitly admits null.

    Returns:
        A new dict without ``None``-valued keys.
    """
    return {
        key: value for key, value in arguments.items() if value is not None or key in keep_nullable
    }


def extract_app_meta(tool: Any) -> tuple[str | None, list[str] | None]:
    """Extract MCP Apps UI metadata from an MCP SDK Tool object.

    Reads ``Tool.meta.ui.resourceUri`` and ``Tool.meta.ui.visibility``
    as defined by the MCP Apps protocol (SEP-1865).

    Args:
        tool: MCP SDK ``Tool`` object from ``list_tools()``.

    Returns:
        Tuple of ``(resource_uri, visibility)`` where both can be ``None``
        when the tool has no MCP Apps UI associated.
    """
    meta = getattr(tool, "meta", None)
    if not isinstance(meta, dict):
        return None, None
    ui = meta.get("ui")
    if not isinstance(ui, dict):
        return None, None
    resource_uri = ui.get("resourceUri")
    visibility = ui.get("visibility")
    # Validate types
    if resource_uri is not None and not isinstance(resource_uri, str):
        return None, None
    if visibility is not None and not isinstance(visibility, list):
        return None, None
    return resource_uri, visibility


def is_app_only(visibility: list[str] | None) -> bool:
    """Check if a tool is app-only (iframe-only, not exposed to LLM catalogue).

    A tool with ``visibility == ["app"]`` is rendered only as an interactive
    iframe widget and should be skipped during LLM tool registration.

    Args:
        visibility: The ``app_visibility`` field from tool metadata.

    Returns:
        ``True`` if the tool is iframe-only.
    """
    return visibility is not None and set(visibility) == {"app"}


def offered_to_model(tool: Mapping[str, Any], disabled: Collection[str]) -> bool:
    """Whether a run may register this tool for a model: not iframe-only, not switched off.

    Args:
        tool: One declaration as LIA keeps it (``name``, ``app_visibility``…).
        disabled: The names the person switched off on this server.

    Returns:
        ``True`` when the tool reaches the run's catalogue.
    """
    return not is_app_only(tool.get("app_visibility")) and tool.get("name") not in disabled


def _fits_widget(part: object) -> bool:
    """Whether a part of a result fits what a widget's payload may carry."""
    try:
        size = len(json.dumps(part, ensure_ascii=False).encode("utf-8"))
    except TypeError, ValueError:
        return False
    return size <= MCP_APP_RESULT_CONTENT_MAX_BYTES


def widget_result_parts(raw_result: str) -> tuple[list[dict[str, Any]] | None, dict[str, Any]]:
    """What a widget receives of a result beyond its words (owner request 2026-12-11).

    The MCP Apps protocol hands a widget the whole ``CallToolResult``: its content blocks
    and its ``_meta`` (AllTrails' map reads its pins there). Each part travels when it fits
    ``MCP_APP_RESULT_CONTENT_MAX_BYTES``; past it, the widget reads the words alone.

    Args:
        raw_result: What a pool answered.

    Returns:
        ``(content, meta)``: the wire blocks or None, and the ``_meta`` or an empty dict.
    """
    blocks = result_blocks(raw_result)
    meta = result_meta(raw_result)
    content = list(blocks) if blocks and _fits_widget(blocks) else None
    return content, meta if _fits_widget(meta) else {}


def build_mcp_app_output(
    *,
    raw_result: str,
    html_content: str,
    tool_name: str,
    adapter_name: str,
    server_display_name: str,
    server_id: str,
    server_key: str,
    server_source: str,
    resource_uri: str,
    source_label: str,
    tool_arguments: dict[str, object] | None = None,
    tool_input_schema: dict[str, object] | None = None,
    semantic_observations: dict[str, object] | None = None,
) -> UnifiedToolOutput:
    """Build a UnifiedToolOutput for an MCP Apps interactive widget.

    Shared by both ``MCPToolAdapter`` (admin) and ``UserMCPToolAdapter`` (user)
    to avoid duplication of MCP_APP RegistryItem construction logic.

    Args:
        raw_result: Raw text result from ``call_tool()``.
        html_content: HTML content fetched from ``read_resource()``.
        tool_name: MCP tool name (e.g., ``create_view``).
        adapter_name: Prefixed adapter name (e.g., ``mcp_excalidraw_create_view``).
        server_display_name: Human-readable server name (for card badge).
        server_id: UUID string for user MCP servers, ``""`` for admin.
        server_key: String key for admin MCP servers, ``""`` for user.
        server_source: ``"user"`` or ``"admin"``.
        resource_uri: The ``ui://`` URI used to fetch the HTML.
        source_label: Prometheus-style label for the ``meta.source`` field.
        tool_arguments: Original tool call arguments (for ``ui/notifications/tool-input``).
        tool_input_schema: JSON Schema of the tool's input parameters.

    Returns:
        ``UnifiedToolOutput`` with a single ``MCP_APP`` RegistryItem.
    """
    unique_key = f"{server_source}_{server_key or server_id}_{tool_name}_{time.time_ns()}"
    rid = generate_registry_id(RegistryItemType.MCP_APP, unique_key)
    content, meta = widget_result_parts(raw_result)

    registry_item = RegistryItem(
        id=rid,
        type=RegistryItemType.MCP_APP,
        payload={
            FIELD_REGISTRY_ID: rid,  # Needed by McpAppSentinel to emit data-registry-id attr
            "tool_name": tool_name,
            "server_name": server_display_name,
            "html_content": html_content,
            "tool_result": str(raw_result),
            # The rest of the CallToolResult the widget was built for (owner request
            # 2026-12-11), each part only when a page can hold it.
            "tool_result_content": content,
            "tool_result_meta": meta,
            "server_id": server_id,
            "server_key": server_key,
            "server_source": server_source,
            "resource_uri": resource_uri,
            "tool_arguments": tool_arguments or {},
            "tool_input_schema": tool_input_schema or {"type": "object"},
        },
        meta=RegistryItemMeta(
            source=f"mcp_{source_label}",
            domain=CONTEXT_DOMAIN_MCP_APPS,
            tool_name=adapter_name,
        ),
    )

    # Short summary for LLM context — raw_result is already stored in the
    # registry payload (tool_result) and sent to the iframe via the MCP Apps
    # protocol (ui/notifications/tool-result).  Passing the full raw_result
    # here would cause the response LLM to include the raw JSON verbatim.
    summary = (
        f"[MCP App] Interactive widget rendered for tool '{tool_name}' "
        f"on server '{server_display_name}' (registry: {rid})"
    )

    return UnifiedToolOutput.data_success(
        message=summary + observation_notice(semantic_observations or {}),
        registry_updates={rid: registry_item},
        structured_data={
            "result": decode_mcp_result(raw_result),
            **result_text_data(raw_result),
            **(semantic_observations or {}),
            CONTEXT_DOMAIN_MCP_APPS: [
                {
                    "tool_name": tool_name,
                    "server_name": server_display_name,
                    FIELD_REGISTRY_ID: rid,
                }
            ],
        },
        metadata={"mcp_result_projection": True},
    )


#: The tool annotation vocabulary the spec defines, as (wire key, internal key).
#: Anything else a server sends is dropped: only what is named here travels into
#: a manifest, so an unknown hint cannot quietly acquire meaning later.
_TOOL_ANNOTATION_KEYS: tuple[tuple[str, str], ...] = (
    ("title", "title"),
    ("readOnlyHint", "read_only_hint"),
    ("destructiveHint", "destructive_hint"),
    ("idempotentHint", "idempotent_hint"),
    ("openWorldHint", "open_world_hint"),
)


def extract_tool_annotations(tool: Any) -> dict[str, Any] | None:
    """Extract a tool's behaviour hints, normalised to a plain dict.

    ``Tool.annotations`` reaches us either as an SDK model (snake_case
    attributes) or, from a cache or a hand-built payload, as the wire form
    (camelCase keys). It then crosses a Pydantic schema, the per-user pool cache
    and the manifest builder, none of which would carry an SDK model — hence the
    normalisation here rather than at each reader.

    Values are type-checked, and not out of caution: ``getattr("junk", "title")``
    returns the ``str.title`` METHOD, so a malformed annotations value would
    otherwise put a bound method into a manifest.

    Args:
        tool: MCP SDK ``Tool`` object from ``list_tools()``, or anything shaped
            like one.

    Returns:
        The declared hints keyed by internal name, or None when the server
        declared none.
    """
    raw = getattr(tool, "annotations", None)
    if raw is None:
        return None

    hints: dict[str, Any] = {}
    for wire_key, key in _TOOL_ANNOTATION_KEYS:
        if isinstance(raw, dict):
            value = raw.get(wire_key, raw.get(key))
        else:
            value = getattr(raw, key, None)
        if value is None:
            continue
        if key == "title":
            if isinstance(value, str) and value.strip():
                hints[key] = value.strip()
        elif isinstance(value, bool):
            hints[key] = value
    return hints or None


def extract_tool_title(tool: Any) -> str | None:
    """Extract a tool's human-readable display name.

    The spec fixes the order: "Display name precedence order is: ``title``,
    ``annotations.title``, then ``name``". The ``name`` fallback belongs to the
    display layer — a caller with no title still has one — so this answers for
    the first two only.

    A blank title is refused: an empty display name is worse than the tool name
    it would replace.

    Args:
        tool: MCP SDK ``Tool`` object from ``list_tools()``, or anything shaped
            like one.

    Returns:
        The declared display name, or None when the server named neither.
    """
    declared = getattr(tool, "title", None)
    if isinstance(declared, str) and declared.strip():
        return declared.strip()
    fallback = (extract_tool_annotations(tool) or {}).get("title")
    return fallback if isinstance(fallback, str) else None
