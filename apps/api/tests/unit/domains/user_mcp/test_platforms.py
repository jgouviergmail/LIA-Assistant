"""Managed platforms: declared once, available only while their connector and switch are.

A platform's server never holds its key: one door reads it from the platform's connector,
in a session of its own, stamping nothing (« last used » is the acting door's), and holds
it briefly — a connector switched off or rotated reaches every pooled connection within
the cache's life, on every worker, without a signal. A request never leaves without its
key: an unavailable platform refuses before anything is sent.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.connectors.models import ConnectorStatus, ConnectorType
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.user_mcp import platform_credentials, platforms
from src.domains.user_mcp.models import UserMCPServer
from src.domains.user_mcp.platform_credentials import MCPPlatformAuth, PlatformUnavailableError
from src.domains.user_mcp.platforms import PLATFORMS, ManagedPlatform
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


@dataclass
class _World:
    """The platform's switch and the person's connector, as a case sets them."""

    enabled: bool = True
    status: ConnectorStatus | None = ConnectorStatus.ACTIVE


@dataclass
class _Keys:
    """The key door, counted, and the clock its hold reads."""

    loads: int = 0
    key: str = "ak_one"
    now: float = 1000.0
    unavailable: bool = False


def _server(**fields: object) -> UserMCPServer:
    """A server as a read hands it back: transient, no session needed."""
    return UserMCPServer(**{"id": uuid4(), "user_id": uuid4(), **fields})


def _db() -> AsyncSession:
    """A session nothing here reaches: the readers it would serve are replaced."""
    return AsyncMock(spec=AsyncSession)


def test_composio_is_declared_with_its_connector_its_switch_and_its_header() -> None:
    composio = PLATFORMS[ManagedPlatform.COMPOSIO]

    assert composio.connector_type is ConnectorType.COMPOSIO
    assert composio.capability is PlatformCapability.COMPOSIO
    assert composio.header_name == "x-api-key"
    assert set(PLATFORMS) == set(ManagedPlatform)


def test_a_platform_without_its_declaration_stops_the_boot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(platforms, "PLATFORMS", {})

    with pytest.raises(StartupCompletenessError, match="composio"):
        platforms.assert_platform_registry_completeness()


class TestAvailability:
    @pytest.fixture
    def world(self, monkeypatch: pytest.MonkeyPatch) -> _World:
        world = _World()

        async def enabled(capability: PlatformCapability) -> bool:
            return world.enabled

        class _Repository:
            def __init__(self, db: Any) -> None:
                pass

            async def get_by_user_and_type(self, user_id: Any, connector_type: Any) -> Any:
                if world.status is None:
                    return None
                return SimpleNamespace(status=world.status, connector_type=connector_type)

        monkeypatch.setattr(platforms, "is_capability_enabled", enabled)
        monkeypatch.setattr(platforms, "ConnectorRepository", _Repository)
        return world

    async def test_a_platform_is_available_with_its_switch_on_and_its_connector_active(
        self, world: _World
    ) -> None:
        assert await platforms.available_platforms(_db(), uuid4()) == {ManagedPlatform.COMPOSIO}

    @pytest.mark.parametrize("state", ["switched_off", "inactive", "absent"])
    async def test_otherwise_it_is_not(self, world: _World, state: str) -> None:
        world.enabled = state != "switched_off"
        world.status = {"inactive": ConnectorStatus.INACTIVE, "absent": None}.get(
            state, ConnectorStatus.ACTIVE
        )

        assert await platforms.available_platforms(_db(), uuid4()) == frozenset()


class TestTheAuth:
    @pytest.fixture
    def keys(self, monkeypatch: pytest.MonkeyPatch) -> _Keys:
        state = _Keys()

        async def load(owner_id: Any, platform: ManagedPlatform) -> str:
            state.loads += 1
            if state.unavailable:
                raise PlatformUnavailableError(platform)
            return state.key

        monkeypatch.setattr(platform_credentials, "platform_key", load)
        monkeypatch.setattr(platform_credentials, "monotonic", lambda: state.now)
        return state

    async def _send(self, auth: MCPPlatformAuth) -> httpx2.Request:
        request = httpx2.Request("POST", "https://backend.composio.dev/tool_router/trs_1/mcp")
        flow = auth.async_auth_flow(request)
        return await flow.__anext__()

    async def test_the_key_travels_in_the_platform_s_header(self, keys: _Keys) -> None:
        sent = await self._send(MCPPlatformAuth(uuid4(), ManagedPlatform.COMPOSIO))

        assert sent.headers["x-api-key"] == "ak_one"

    async def test_the_key_is_held_briefly_then_read_again(self, keys: _Keys) -> None:
        from src.core.constants import MCP_PLATFORM_KEY_CACHE_SECONDS

        auth = MCPPlatformAuth(uuid4(), ManagedPlatform.COMPOSIO)
        await self._send(auth)
        await self._send(auth)
        assert keys.loads == 1

        keys.now += MCP_PLATFORM_KEY_CACHE_SECONDS + 1
        keys.key = "ak_rotated"
        sent = await self._send(auth)

        assert keys.loads == 2 and sent.headers["x-api-key"] == "ak_rotated"

    async def test_nothing_leaves_without_its_key(self, keys: _Keys) -> None:
        keys.unavailable = True

        with pytest.raises(PlatformUnavailableError):
            await self._send(MCPPlatformAuth(uuid4(), ManagedPlatform.COMPOSIO))

    def test_its_identity_names_the_owner_and_the_platform_never_the_key(self) -> None:
        owner = uuid4()
        first = MCPPlatformAuth(owner, ManagedPlatform.COMPOSIO).catalogue_identity

        assert first == MCPPlatformAuth(owner, ManagedPlatform.COMPOSIO).catalogue_identity
        assert first != MCPPlatformAuth(uuid4(), ManagedPlatform.COMPOSIO).catalogue_identity


def test_a_managed_server_authenticates_through_its_platform() -> None:
    from src.infrastructure.mcp.auth import build_auth_for_server

    owner = uuid4()
    server = _server(user_id=owner, auth_type="managed", managed_by="composio")

    auth = build_auth_for_server(server)

    assert isinstance(auth, MCPPlatformAuth)
    assert (auth.owner_id, auth.platform) == (owner, ManagedPlatform.COMPOSIO)


class TestUsableServers:
    """What a run may use: the person's own servers always, a platform's while available."""

    async def test_a_platform_s_server_is_left_out_while_its_platform_is_unavailable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def none(db: Any, user_id: Any) -> frozenset[ManagedPlatform]:
            return frozenset()

        monkeypatch.setattr(platforms, "available_platforms", none)
        own, managed = _server(managed_by=None), _server(managed_by="composio")

        assert await platforms.usable_servers(_db(), uuid4(), [own, managed]) == [own]

    async def test_it_is_kept_while_available(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def composio(db: Any, user_id: Any) -> frozenset[ManagedPlatform]:
            return frozenset({ManagedPlatform.COMPOSIO})

        monkeypatch.setattr(platforms, "available_platforms", composio)
        managed = _server(managed_by="composio")

        assert await platforms.usable_servers(_db(), uuid4(), [managed]) == [managed]

    async def test_no_platform_is_asked_about_when_no_server_is_managed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def refuse(db: Any, user_id: Any) -> frozenset[ManagedPlatform]:
            raise AssertionError("asked")

        monkeypatch.setattr(platforms, "available_platforms", refuse)
        own = [_server(managed_by=None)]

        assert await platforms.usable_servers(_db(), uuid4(), own) == own


class TestAnUnknownPlatformIsInertNeverFatal:
    """A value no platform answers to (one retired by a later version, a downgrade) leaves
    its server inert: it never breaks the person's whole turn."""

    def test_it_is_not_usable(self) -> None:
        server = _server(managed_by="retired")

        assert platforms.platform_usable(server, frozenset(ManagedPlatform)) is False
        assert platforms.managed_platform_of(server) is None

    async def test_a_turn_leaves_it_out_and_keeps_the_others(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def composio(db: Any, user_id: Any) -> frozenset[ManagedPlatform]:
            return frozenset({ManagedPlatform.COMPOSIO})

        monkeypatch.setattr(platforms, "available_platforms", composio)
        own, retired = _server(managed_by=None), _server(managed_by="retired")

        assert await platforms.usable_servers(_db(), uuid4(), [own, retired]) == [own]

    def test_its_auth_sends_no_key(self) -> None:
        from src.infrastructure.mcp.auth import MCPNoAuth, build_auth_for_server

        server = _server(auth_type="managed", managed_by="retired")

        assert isinstance(build_auth_for_server(server), MCPNoAuth)


def test_the_person_s_choice_of_tools_is_part_of_the_configuration() -> None:
    """Changing the exposed tools is the person's own change: a catalogue taken under the
    previous choice reads as another configuration, never as a contract change."""
    from src.infrastructure.mcp.auth import build_auth_for_server

    owner = uuid4()

    def identity(tools: list[str]) -> str:
        server = _server(
            user_id=owner,
            auth_type="managed",
            managed_by="composio",
            managed_state={"tools": tools},
        )
        auth = build_auth_for_server(server)
        assert isinstance(auth, MCPPlatformAuth)
        return auth.catalogue_identity

    assert identity(["A", "B"]) == identity(["B", "A"])
    assert identity(["A"]) != identity(["A", "B"])


class TestTheLogo:
    """A platform's server is drawn with the platform's logo of its item, on the one host
    the platform's logos are accepted from; the person's own server has none."""

    def test_a_composio_server_s_logo_is_its_toolkit_s(self) -> None:
        logo = platforms.platform_logo(_server(managed_by="composio", managed_item="gmail"))

        assert logo == "https://logos.composio.dev/api/gmail"

    def test_an_item_is_one_path_segment_whatever_it_holds(self) -> None:
        logo = platforms.platform_logo(_server(managed_by="composio", managed_item="../x?y"))

        assert logo == "https://logos.composio.dev/api/..%2Fx%3Fy"

    @pytest.mark.parametrize(
        ("managed_by", "item"), [(None, None), ("retired", "gmail"), ("composio", None)]
    )
    def test_otherwise_there_is_none(self, managed_by: str | None, item: str | None) -> None:
        assert platforms.platform_logo(_server(managed_by=managed_by, managed_item=item)) is None


@pytest.mark.parametrize(
    ("managed_by", "enabled", "listed"),
    [(None, False, True), (None, True, True), ("composio", True, True), ("composio", False, False)],
)
def test_only_a_platform_s_server_switched_off_leaves_lia_s_list(
    managed_by: str | None, enabled: bool, listed: bool
) -> None:
    server = _server(managed_by=managed_by, is_enabled=enabled)

    assert platforms.listed_in_lia(server) is listed


class TestWhatDescribesAToolsAnswer:
    """ADR-390 amendment 2026-12-12: the server's own declaration first, then its
    platform's; the person's own server never reads a platform's facts."""

    OWN = {"type": "object", "properties": {"own": {"type": "string"}}}
    PLATFORM = {"type": "object", "properties": {"trails": {"type": "array"}}}

    def _managed(self) -> UserMCPServer:
        return _server(managed_by="composio", managed_state={"answers": {"FIND": self.PLATFORM}})

    def test_a_server_s_own_declaration_wins(self) -> None:
        tool = {"name": "FIND", "output_schema": self.OWN}

        assert platforms.declared_output_schema(self._managed(), tool) == self.OWN

    def test_a_platform_s_server_declaring_its_envelope_is_read_through_it(self) -> None:
        """The adapter opens the platform's envelope: the paths a plan passes are those of
        the answer's part, never ``result.data…``."""
        envelope = {
            "type": "object",
            "properties": {
                "data": self.OWN,
                "successful": {"type": "boolean"},
                "error": {"type": "string"},
            },
        }
        tool = {"name": "FIND", "output_schema": envelope}

        assert platforms.declared_output_schema(self._managed(), tool) == self.OWN

    def test_an_own_declaration_naming_no_field_yields_to_the_platform_s(self) -> None:
        tool = {"name": "FIND", "output_schema": {"type": "object"}}

        assert platforms.declared_output_schema(self._managed(), tool) == self.PLATFORM

    def test_the_person_s_own_server_keeps_its_declaration_as_sent(self) -> None:
        opaque = {"type": "object"}
        tool = {"name": "FIND", "output_schema": opaque}

        assert platforms.declared_output_schema(_server(managed_by=None), tool) == opaque

    def test_a_platform_s_declaration_serves_a_tool_declaring_none(self) -> None:
        tool = {"name": "FIND", "output_schema": None}

        assert platforms.declared_output_schema(self._managed(), tool) == self.PLATFORM

    def test_a_tool_neither_declares_has_none(self) -> None:
        assert platforms.declared_output_schema(self._managed(), {"name": "OTHER"}) is None

    def test_the_person_s_own_server_never_reads_a_platform_s_facts(self) -> None:
        server = _server(managed_by=None, managed_state={"answers": {"FIND": self.PLATFORM}})

        assert platforms.declared_output_schema(server, {"name": "FIND"}) is None

    def test_the_answers_never_change_the_configuration_s_identity(self) -> None:
        """Kept beside the chosen tools, they are not the person's change of tools."""
        plain = _server(managed_by="composio", managed_state={"tools": ["FIND"]})
        described = _server(
            managed_by="composio",
            managed_state={"tools": ["FIND"], "answers": {"FIND": self.PLATFORM}},
        )

        assert platforms.server_selection(plain) == platforms.server_selection(described)
