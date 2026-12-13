"""The assistant reads the person's Composio catalogue through its port (ADR-413).

The request's session is committed before the vendor is asked; the page carries its
exact total and where the next one starts; every Composio refusal reaches the run under
the tool error vocabulary, and the port turns each failure of the settings' flows into
its closed code — never an HTTP exception, never the vendor's words.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions_domains import raise_private_refusal
from src.domains.agents.application import composio_read, composio_refusals
from src.domains.agents.application.composio_read_schemas import ComposioReadInput
from src.domains.agents.tools import application_composio_tools
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.connectors.clients.composio_models import ComposioError, ComposioErrorCode
from src.domains.user_mcp.composio import assistant_port
from src.domains.user_mcp.composio.errors import ComposioRefusal
from src.domains.user_mcp.platform_credentials import PlatformUnavailableError
from src.domains.user_mcp.platforms import ManagedPlatform
from src.infrastructure.mcp import composio_contract
from src.infrastructure.mcp.composio_contract import (
    ComposioConnectView,
    ComposioPageView,
    ComposioPortRefusal,
    ComposioServerView,
    ComposioToolkitView,
    ComposioToolView,
    ToolkitState,
)

pytestmark = pytest.mark.unit

OWNER = UUID(int=31)


def _kit(slug: str) -> ComposioToolkitView:
    return ComposioToolkitView(
        slug=slug,
        name=slug.title(),
        description="Vendor words.",
        tools_count=3,
        connection="managed",
        state="available",
        server_id=None,
    )


def _session(events: list[str]) -> AsyncSession:
    """A session recording when the request's transaction ends."""
    session = MagicMock(spec=AsyncSession)
    session.commit = AsyncMock(side_effect=lambda: events.append("commit"))
    return session


class _Port:
    """The person's Composio as the read reaches it: a catalogue, and nothing else asked."""

    def __init__(self, events: list[str], total: int) -> None:
        self.events = events
        self.total = total
        self.asked: dict[str, Any] = {}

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
        self.events.append("vendor")
        self.asked = {
            "actor": actor_id,
            "query": query,
            "category": category,
            "state": state,
            "offset": offset,
            "limit": limit,
        }
        return ComposioPageView(items=(_kit("gmail"), _kit("slack")), total=self.total)

    async def toolkit(self, actor_id: UUID, slug: str) -> ComposioToolkitView:
        raise AssertionError("a read asks no toolkit")

    async def server(self, actor_id: UUID, server_id: UUID) -> ComposioServerView:
        raise AssertionError("a read asks no server")

    async def tools(self, actor_id: UUID, server_id: UUID) -> tuple[ComposioToolView, ...]:
        raise AssertionError("a read asks no tools")

    async def connect(self, actor_id: UUID, slug: str) -> ComposioConnectView:
        raise AssertionError("a read connects nothing")

    async def disconnect(self, actor_id: UUID, server_id: UUID) -> bool:
        raise AssertionError("a read disconnects nothing")

    async def choose_tools(self, actor_id: UUID, server_id: UUID, chosen: list[str]) -> None:
        raise AssertionError("a read chooses nothing")


@pytest.fixture
def events(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    async def access(db: Any, actor_id: UUID) -> None:
        seen.append("access")

    monkeypatch.setattr(composio_read, "require_personal_mcp_access", access)
    return seen


class TestTheRead:
    async def test_the_session_is_released_before_the_vendor_and_the_page_is_exact(
        self, events: list[str]
    ) -> None:
        port = _Port(events, total=5)
        previous = composio_contract.configure_composio_port(port)
        try:
            page = await composio_read.read_composio_catalogue(
                _session(events),
                OWNER,
                ComposioReadInput(query="mail", state="available", offset=2, limit=2),
            )
        finally:
            composio_contract.configure_composio_port(previous)

        assert events == ["access", "commit", "vendor"]
        assert port.asked == {
            "actor": OWNER,
            "query": "mail",
            "category": None,
            "state": "available",
            "offset": 2,
            "limit": 2,
        }
        assert [item.slug for item in page.items] == ["gmail", "slack"]
        assert (page.total, page.next_offset) == (5, 4)

    async def test_the_last_page_names_no_next(self, events: list[str]) -> None:
        previous = composio_contract.configure_composio_port(_Port(events, total=2))
        try:
            page = await composio_read.read_composio_catalogue(
                _session(events), OWNER, ComposioReadInput()
            )
        finally:
            composio_contract.configure_composio_port(previous)

        assert page.next_offset is None

    async def test_without_a_port_composio_is_unavailable(self, events: list[str]) -> None:
        previous = composio_contract.configure_composio_port(None)
        try:
            with pytest.raises(ComposioPortRefusal) as refused:
                await composio_read.read_composio_catalogue(
                    _session(events), OWNER, ComposioReadInput()
                )
        finally:
            composio_contract.configure_composio_port(previous)

        assert refused.value.code == "COMPOSIO_PLATFORM_UNAVAILABLE"


class TestTheRunReadsEveryRefusal:
    def test_every_refusal_has_its_tool_error(self) -> None:
        assert set(composio_refusals.COMPOSIO_TOOL_ERRORS) == {
            member.value for member in ComposioRefusal
        }

    @pytest.mark.parametrize(
        ("code", "tool_error"),
        [
            ("COMPOSIO_PLATFORM_UNAVAILABLE", ToolErrorCode.CONNECTOR_NOT_ACTIVATED),
            ("COMPOSIO_RATE_LIMITED", ToolErrorCode.RATE_LIMIT_EXCEEDED),
            ("SOMETHING_NEW", ToolErrorCode.EXTERNAL_API_ERROR),
        ],
    )
    def test_a_refusal_is_returned_under_its_code(
        self, code: str, tool_error: ToolErrorCode
    ) -> None:
        output = application_composio_tools.composio_refusal_output(ComposioPortRefusal(code))

        assert output.success is False
        assert output.error_code == tool_error.value


class TestThePortSpeaksInCodes:
    @pytest.mark.parametrize(
        ("failure", "code"),
        [
            (PlatformUnavailableError(ManagedPlatform.COMPOSIO), "COMPOSIO_PLATFORM_UNAVAILABLE"),
            (ComposioError(ComposioErrorCode.RATE_LIMITED), "COMPOSIO_RATE_LIMITED"),
            (ComposioError(ComposioErrorCode.KEY_REJECTED), "COMPOSIO_KEY_REJECTED"),
        ],
    )
    async def test_a_flow_s_failure_leaves_as_its_code(self, failure: Exception, code: str) -> None:
        async def flow() -> None:
            raise failure

        with pytest.raises(ComposioPortRefusal) as refused:
            await assistant_port._refused_as_codes(flow)

        assert refused.value.code == code

    async def test_a_settings_refusal_leaves_as_its_own_code(self) -> None:
        async def flow() -> None:
            raise_private_refusal("COMPOSIO_TOOLS_INVALID", 400, log_event="test")

        with pytest.raises(ComposioPortRefusal) as refused:
            await assistant_port._refused_as_codes(flow)

        assert refused.value.code == "COMPOSIO_TOOLS_INVALID"

    async def test_a_toolkit_absent_from_the_catalogue_is_not_found(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        port = assistant_port.ComposioAssistantPort()

        async def catalogue(actor_id: UUID, **query: Any) -> ComposioPageView:
            return ComposioPageView(items=(_kit("gmail"),), total=1)

        monkeypatch.setattr(port, "catalogue", catalogue)

        assert (await port.toolkit(OWNER, "gmail")).slug == "gmail"
        with pytest.raises(ComposioPortRefusal) as refused:
            await port.toolkit(OWNER, "notion")
        assert refused.value.code == "COMPOSIO_NOT_FOUND"
