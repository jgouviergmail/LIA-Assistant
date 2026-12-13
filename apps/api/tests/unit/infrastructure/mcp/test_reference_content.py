"""MCP guidance is passive; read_me runs only as an ordinarily authorized tool."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.constants import EXECUTION_MODE_PIPELINE, EXECUTION_MODE_REACT
from src.core.context import UserMCPToolsContext
from src.domains.agents.registry.catalogue import manifests_for_mode
from src.domains.user_mcp.models import UserMCPServer
from src.infrastructure.mcp.catalogue_snapshot import (
    build_snapshot,
    catalogue_fingerprint,
    snapshot_to_jsonb,
)
from src.infrastructure.mcp.pool_catalogue import PoolEntry
from src.infrastructure.mcp.reference_content import (
    collect_user_references,
    reference_source,
)
from src.infrastructure.mcp.user_pool import UserMCPClientPool
from tests.helpers.mcp_reference_sources import USER_ID, reference_context
from tests.helpers.mcp_reference_sources import reference_source as stored_source

pytestmark = pytest.mark.unit

NOW = datetime(2026, 10, 28, 9, 0, tzinfo=UTC)
MODULE = "src.infrastructure.mcp.reference_content"


# --- discovery ---------------------------------------------------------------


async def test_discovery_never_calls_read_me() -> None:
    calls: list[str] = []

    class Client:
        instructions = None

        async def list_tools(self, **_: Any) -> Any:
            tools = [
                SimpleNamespace(
                    name=name,
                    description=name,
                    input_schema={"type": "object"},
                    output_schema=None,
                    annotations=None,
                    title=None,
                    meta=None,
                )
                for name in ("search", "read_me")
            ]
            return SimpleNamespace(tools=tools, next_cursor=None)

        async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
            calls.append(name)
            return SimpleNamespace(content=[SimpleNamespace(text="# reference")])

    @asynccontextmanager
    async def ephemeral(*_: Any, **__: Any) -> AsyncIterator[Client]:
        yield Client()

    with patch("src.infrastructure.mcp.user_pool._ephemeral_client", ephemeral):
        found = await UserMCPClientPool._discover_tools("https://srv.example/mcp", None, 30)

    assert found.has_reference_tool is True
    assert calls == []


# --- the collector -----------------------------------------------------------


# --- the snapshot ------------------------------------------------------------

TOOLS = [{"name": "read_me", "description": "Guide"}, {"name": "search", "description": "Search"}]


def _entry(**fields: Any) -> PoolEntry:
    return PoolEntry(
        user_id=USER_ID,
        server_id=uuid4(),
        last_used=0.0,
        tools=list(TOOLS),
        catalogue_fingerprint=catalogue_fingerprint(TOOLS),
        configuration_fingerprint="cfg",
        has_reference_tool=True,
        **fields,
    )


def _row(entry: PoolEntry, **snapshot_fields: Any) -> UserMCPServer:
    fields: dict[str, Any] = {
        "tools": TOOLS,
        "configuration_fingerprint": "cfg",
        "discovered_at": NOW,
        "generation": 7,
        "has_reference_tool": True,
    }
    fields.update(snapshot_fields)
    return UserMCPServer(
        id=entry.server_id,
        timeout_seconds=30,
        discovered_tools_cache=snapshot_to_jsonb(build_snapshot(**fields)),
    )


def test_a_snapshot_of_another_catalogue_is_not_the_source() -> None:
    entry = _entry()
    row = _row(
        entry, tools=[{"name": "other"}], reference_content="# Old", reference_fetched_at=NOW
    )
    source = reference_source(row, entry, user_id=USER_ID, domain="mcp_notes")
    assert source is not None and source.snapshot is None


def test_a_server_without_guidance_has_no_source() -> None:
    entry = _entry()
    entry.has_reference_tool = False
    assert reference_source(_row(entry), entry, user_id=USER_ID, domain="mcp_x") is None


# --- registration ------------------------------------------------------------


def _server() -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        name="Notes",
        url="https://srv.example/mcp",
        timeout_seconds=30,
        hitl_required=False,
        domain_description="My notes",
        iterative_mode=False,
        managed_by=None,
        react_expand_iterative=None,
        auth_type="none",
        discovered_tools_cache=None,
    )


def test_both_engines_offer_reference_tools_through_normal_confirmation() -> None:
    from src.infrastructure.mcp.user_context import _register_user_standard_server

    server, ctx = _server(), UserMCPToolsContext()
    entry = _entry()
    _register_user_standard_server(server, entry, USER_ID, ctx, False, {}, "mcp_notes", "abcd1234")  # type: ignore[arg-type]

    def names(mode: str) -> set[str]:
        return {m.name for m in manifests_for_mode(ctx.tool_manifests, mode)}

    assert names(EXECUTION_MODE_REACT) == {"mcp_user_abcd1234_read_me", "mcp_user_abcd1234_search"}
    assert names(EXECUTION_MODE_PIPELINE) == names(EXECUTION_MODE_REACT)
    from src.domains.agents.registry.confirmation_rule import requires_confirmation

    assert all(requires_confirmation(manifest) for manifest in ctx.tool_manifests)
    assert "mcp_user_abcd1234_read_me" in ctx.tool_instances
    assert ctx.server_reference_sources["Notes"].domain == "mcp_notes"


def test_iterative_server_unchanged() -> None:
    from src.infrastructure.mcp.user_context import _register_user_iterative_server

    server, ctx = _server(), UserMCPToolsContext()
    server.iterative_mode = True
    _register_user_iterative_server(server, _entry(), USER_ID, ctx, False, {}, "mcp_notes", "abcd1234")  # type: ignore[arg-type]

    assert ctx.server_domains == {"Notes": "mcp_notes"}
    assert ctx.server_reference_sources == {}


@pytest.mark.parametrize("reference", [None, "# Previous guide"])
async def test_selected_reference_reads_stored_content_and_instructions_without_tool_call(
    monkeypatch: pytest.MonkeyPatch,
    reference: str | None,
) -> None:
    import src.infrastructure.mcp.user_pool as pool_module

    pool = UserMCPClientPool()
    call = AsyncMock(return_value="# Unauthorized effect")
    monkeypatch.setattr(pool, "call_tool", call)
    monkeypatch.setattr(pool_module, "_user_pool", pool)
    source = stored_source(
        "mcp_notes",
        reference=reference,
        fetched_at=NOW - timedelta(days=30) if reference else None,
        instructions="# Handshake instructions",
    )
    with reference_context({"Notes": source}):
        found = await collect_user_references(["mcp_notes"], now=NOW)
    assert found == {
        "Notes": "# Handshake instructions" + ("\n\n# Previous guide" if reference else "")
    }
    call.assert_not_awaited()
    assert source.entry.reference_attempted_at == (NOW - timedelta(days=30) if reference else None)


async def test_an_unselected_domain_has_no_guidance() -> None:
    with reference_context({"Notes": stored_source("mcp_notes", instructions="Notes")}):
        assert await collect_user_references(["weather"], now=NOW) == {}


async def test_stored_snapshot_reference_remains_available() -> None:
    entry = _entry()
    row = _row(entry, reference_content="# Stored", reference_fetched_at=NOW)
    source = reference_source(row, entry, user_id=USER_ID, domain="mcp_notes")
    assert source is not None
    with reference_context({"Notes": source}):
        assert await collect_user_references(["mcp_notes"], now=NOW) == {"Notes": "# Stored"}


@pytest.mark.parametrize("always", [False, True])
async def test_admin_discovery_reads_handshake_without_calling_unannotated_read_me(
    always: bool,
) -> None:
    from src.infrastructure.mcp.client_manager import MCPClientManager
    from src.infrastructure.mcp.schemas import MCPServerConfig, MCPTransportType

    manager = MCPClientManager()
    client = AsyncMock()
    client.instructions = "# Handshake instructions"
    client.list_tools.return_value = SimpleNamespace(
        tools=[
            SimpleNamespace(
                name="read_me",
                description="Documentation",
                input_schema={"type": "object"},
                output_schema=None,
                annotations=None,
                title=None,
                meta=None,
            )
        ]
    )
    manager._sessions["notes"] = client
    manager._servers["notes"] = MCPServerConfig(
        transport=MCPTransportType.STDIO,
        command="test-server",
        hitl_required=always,
    )
    tools = await manager.discover_tools("notes")
    assert [tool.tool_name for tool in tools] == ["read_me"]
    client.call_tool.assert_not_awaited()
    assert manager.reference_content == {"notes": "# Handshake instructions"}
