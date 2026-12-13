"""What the page is told about a server's icon, and the lookup the page asks for.

The page draws, in order: the icon found for the server's CURRENT address, a known
server's own icon (shipped with the page), the generic glyph. It asks for a lookup only
when one is due — never for a known server. The lookup claims before it asks the web,
holds no database transaction while it does (ADR-304), and writes only on its claim.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MCP_SERVER_ICON_RETRY_DAYS
from src.domains.user_mcp import icon_lookup
from src.domains.user_mcp.icon_lookup import address_digest, icon_view
from src.domains.user_mcp.models import UserMCPServer
from src.infrastructure.mcp.known_servers import KNOWN_MCP_SERVERS

pytestmark = pytest.mark.unit

URL = "https://mcp.acme.example/mcp"
ICON = "data:image/webp;base64,UklGRg=="
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)


@dataclass(frozen=True)
class _Row:
    address_digest: str
    icon: str | None
    looked_up_at: datetime


def test_the_icon_found_for_the_current_address_is_drawn() -> None:
    view = icon_view(URL, _Row(address_digest(URL), ICON, NOW), now=NOW)

    assert (view.icon, view.known_icon, view.due) == (ICON, None, False)


def test_an_icon_found_for_another_address_is_not_drawn_and_a_lookup_is_due() -> None:
    view = icon_view(URL, _Row(address_digest(URL + "/old"), ICON, NOW), now=NOW)

    assert (view.icon, view.due) == (None, True)


def test_nothing_found_is_looked_up_again_only_after_the_retry_delay() -> None:
    soon = _Row(address_digest(URL), None, NOW - timedelta(days=MCP_SERVER_ICON_RETRY_DAYS - 1))
    late = _Row(address_digest(URL), None, NOW - timedelta(days=MCP_SERVER_ICON_RETRY_DAYS + 1))

    assert not icon_view(URL, soon, now=NOW).due
    assert icon_view(URL, late, now=NOW).due


def test_a_known_server_draws_its_shipped_icon_and_is_never_looked_up() -> None:
    known = next(server for server in KNOWN_MCP_SERVERS if server.icon)

    view = icon_view(known.url, None, now=NOW)

    assert (view.icon, view.known_icon, view.due) == (None, known.icon, False)


def test_a_server_never_looked_up_is_due() -> None:
    assert icon_view(URL, None, now=NOW).due


def _server(
    url: str, name: str, managed_by: str | None = None, managed_item: str | None = None
) -> UserMCPServer:
    """A server as a read hands it back: transient, no session needed."""
    return UserMCPServer(
        id=uuid4(), url=url, name=name, managed_by=managed_by, managed_item=managed_item
    )


SESSION_URL = "https://backend.composio.dev/tool_router/trs_1/mcp"
GMAIL_LOGO = "https://logos.composio.dev/api/gmail"


def _session(events: list[str]) -> AsyncSession:
    """A session recording the order of what the lookup does with the database."""
    session = MagicMock(spec=AsyncSession)
    session.commit = AsyncMock(side_effect=lambda: events.append("commit"))
    return session


async def test_the_lookup_claims_commits_asks_the_web_then_writes_on_its_claim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    claimed_at = NOW
    repo = AsyncMock()

    async def claim(*args: object) -> datetime:
        events.append("claim")
        return claimed_at

    async def store(*args: object) -> bool:
        events.append("store")
        return True

    repo.claim.side_effect = claim
    repo.store.side_effect = store
    monkeypatch.setattr(icon_lookup, "UserMCPServerIconRepository", lambda db: repo)

    async def resolve(url: str, name: str, **kwargs: Any) -> str | None:
        events.append("web")
        assert (url, name) == (URL, "Acme")
        return ICON

    monkeypatch.setattr(icon_lookup, "resolve_server_icon", resolve)
    server = _server(URL, "Acme")

    icon = await icon_lookup.look_up_server_icon(_session(events), server, user_id=uuid4())

    assert icon == ICON
    assert events == ["claim", "commit", "web", "store", "commit"]
    repo.store.assert_awaited_once_with(server.id, address_digest(URL), claimed_at, ICON)


async def test_a_lookup_not_due_asks_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []
    repo = AsyncMock()
    repo.claim.return_value = None
    monkeypatch.setattr(icon_lookup, "UserMCPServerIconRepository", lambda db: repo)
    resolve = AsyncMock()
    monkeypatch.setattr(icon_lookup, "resolve_server_icon", resolve)
    server = _server(URL, "Acme")

    assert await icon_lookup.look_up_server_icon(_session(events), server, user_id=uuid4()) is None
    resolve.assert_not_awaited()
    repo.store.assert_not_awaited()


async def test_nothing_found_writes_nothing_more_than_the_claim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    repo = AsyncMock()
    repo.claim.return_value = NOW
    monkeypatch.setattr(icon_lookup, "UserMCPServerIconRepository", lambda db: repo)
    monkeypatch.setattr(icon_lookup, "resolve_server_icon", AsyncMock(return_value=None))

    server = _server(URL, "Acme")
    assert await icon_lookup.look_up_server_icon(_session(events), server, user_id=uuid4()) is None
    repo.store.assert_not_awaited()


async def test_one_read_tells_every_server_s_icon(monkeypatch: pytest.MonkeyPatch) -> None:
    found, never = _server(URL, "Acme"), _server(URL + "/other", "Other")
    repo = AsyncMock()
    repo.for_servers.return_value = {found.id: _Row(address_digest(URL), ICON, NOW)}
    monkeypatch.setattr(icon_lookup, "UserMCPServerIconRepository", lambda db: repo)

    views = await icon_lookup.icon_views(_session([]), [found, never])

    repo.for_servers.assert_awaited_once_with([found.id, never.id])
    assert views[found.id].icon == ICON and not views[found.id].due
    assert views[never.id].icon is None and views[never.id].due


def test_the_listing_carries_the_icon_and_says_nothing_when_not_read() -> None:
    from src.domains.user_mcp.projection import server_to_response
    from src.domains.user_mcp.schemas import UserMCPServerResponse

    view = icon_lookup.ServerIconView(icon=ICON, known_icon=None, due=False)
    fields = UserMCPServerResponse.model_fields

    assert {"icon", "known_icon", "icon_due"} <= set(fields)
    assert fields["icon_due"].default is False
    assert server_to_response.__kwdefaults__ is not None
    assert server_to_response.__kwdefaults__["icon"] is None
    assert view.icon == ICON


class TestAPlatformServer:
    """A platform's server shows the platform's logo of its item, and is never looked up:
    its address is the platform's session, whose own icon is the platform's, not the
    product's."""

    async def test_it_draws_its_item_s_logo_and_is_never_due(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        server = _server(SESSION_URL, "Gmail", "composio", "gmail")
        repo = AsyncMock()
        repo.for_servers.return_value = {}
        monkeypatch.setattr(icon_lookup, "UserMCPServerIconRepository", lambda db: repo)

        view = (await icon_lookup.icon_views(_session([]), [server]))[server.id]

        assert (view.platform_logo, view.icon, view.due) == (GMAIL_LOGO, None, False)

    async def test_a_lookup_asks_neither_the_store_nor_the_web(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = AsyncMock()
        resolve = AsyncMock()
        monkeypatch.setattr(icon_lookup, "UserMCPServerIconRepository", lambda db: repo)
        monkeypatch.setattr(icon_lookup, "resolve_server_icon", resolve)
        server = _server(SESSION_URL, "Gmail", "composio", "gmail")

        found = await icon_lookup.look_up_server_icon(_session([]), server, user_id=uuid4())

        assert found is None
        repo.claim.assert_not_awaited()
        resolve.assert_not_awaited()

    def test_the_listing_carries_the_logo(self) -> None:
        from src.domains.user_mcp.schemas import UserMCPServerResponse

        assert UserMCPServerResponse.model_fields["platform_logo"].default is None
