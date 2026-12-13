"""A personal MCP server managed by a platform: created and configured by its platform alone.

The public create and update forms never accept the ``managed`` authentication: the
platform's key is in its connector, never in a server's credentials, and a person cannot
turn their own server into a platform's (nor the reverse).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.user_mcp.models import UserMCPAuthType, UserMCPServer
from src.domains.user_mcp.schemas import (
    UserMCPServerCreate,
    UserMCPServerResponse,
    UserMCPServerUpdate,
)
from src.domains.user_mcp.service import UserMCPServerService
from src.domains.users.models import User

pytestmark = pytest.mark.unit


def _composio_server(**fields: object) -> UserMCPServer:
    """A platform's server as a read hands it back: transient, no session needed."""
    return UserMCPServer(
        **{
            "id": uuid4(),
            "user_id": uuid4(),
            "name": "Composio gmail",
            "url": "https://backend.composio.dev/tool_router/trs_1/mcp",
            "auth_type": "managed",
            "managed_by": "composio",
            "status": "active",
            **fields,
        }
    )


def _db() -> AsyncSession:
    """A session nothing here reaches: the readers it would serve are replaced."""
    return MagicMock(spec=AsyncSession)


def _listed(server_id: UUID) -> UserMCPServerResponse:
    """A listing's entry, whole: the listing cases only read which servers it holds."""
    from datetime import UTC, datetime

    from src.domains.user_mcp.models import UserMCPServerStatus

    now = datetime(2026, 12, 9, tzinfo=UTC)
    return UserMCPServerResponse.model_construct(
        id=server_id,
        name="Server",
        url="https://mcp.example.test/mcp",
        auth_type=UserMCPAuthType.NONE,
        status=UserMCPServerStatus.ACTIVE,
        is_enabled=True,
        timeout_seconds=30,
        hitl_required=None,
        last_connected_at=None,
        last_error=None,
        created_at=now,
        updated_at=now,
    )


def test_the_managed_authentication_is_a_member_of_the_vocabulary() -> None:
    assert UserMCPAuthType.MANAGED.value == "managed"


def test_a_person_cannot_create_a_platform_s_server() -> None:
    with pytest.raises(ValidationError, match="platform"):
        UserMCPServerCreate(name="Mine", url="https://mcp.example.test/mcp", auth_type="managed")


def test_a_person_cannot_turn_a_server_into_a_platform_s() -> None:
    with pytest.raises(ValidationError, match="platform"):
        UserMCPServerUpdate(auth_type="managed")


async def test_a_test_of_a_platform_s_server_says_its_platform_is_unavailable_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Testing it would fail on the platform, not on the server: its status stays."""
    from src.domains.user_mcp import service as service_module

    row = _composio_server()
    service = UserMCPServerService(_db())
    update = AsyncMock()
    monkeypatch.setattr(service, "get_with_ownership_check", AsyncMock(return_value=row))
    monkeypatch.setattr(service_module, "available_platforms", AsyncMock(return_value=frozenset()))
    monkeypatch.setattr(service.repository, "update", update)

    result = await service.test_connection(row.id, row.user_id)

    assert (result["success"], result["error_code"]) == (False, "platform_unavailable")
    update.assert_not_awaited()


class TestAPlatformsDeclarationsLoosenNothing:
    """Q5: under « follow declarations », a platform's tool skips confirmation only when it
    declares itself read-only — a platform assigns its hints « on a best-effort basis ».
    A choice the person made for the tool still applies."""

    _WRITE = {
        "name": "send",
        "description": "Sends.",
        "input_schema": {"type": "object"},
        "annotations": {"read_only_hint": False, "destructive_hint": False},
    }
    _READ = {
        "name": "read",
        "description": "Reads.",
        "input_schema": {"type": "object"},
        "annotations": {"read_only_hint": True},
    }

    def test_only_a_declared_read_skips_confirmation_when_declarations_are_not_trusted(
        self,
    ) -> None:
        from src.infrastructure.mcp.confirmation import resolve_tool_confirmation

        def standing(tool: dict[str, Any], trusted: bool) -> bool:
            return resolve_tool_confirmation(
                False, None, tool, follow_declarations=True, declarations_trusted=trusted
            ).standing_approval

        assert standing(self._WRITE, trusted=True)
        assert not standing(self._WRITE, trusted=False)
        assert standing(self._READ, trusted=False)

    def test_the_person_s_own_never_still_applies(self) -> None:
        from src.infrastructure.mcp.confirmation import (
            StoredToolChoice,
            ToolChoice,
            declaration_fingerprint,
            resolve_tool_confirmation,
        )

        never = StoredToolChoice(ToolChoice.NEVER, declaration_fingerprint(self._WRITE))

        assert resolve_tool_confirmation(
            False, never, self._WRITE, follow_declarations=True, declarations_trusted=False
        ).standing_approval

    def test_the_synthesis_and_a_run_agree(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from src.core.config import settings
        from src.core.context import UserMCPToolsContext
        from src.domains.agents.registry.confirmation_rule import requires_confirmation
        from src.domains.user_mcp.behavior import BehaviorInputs, describe_server_behavior
        from src.infrastructure.mcp.catalogue_snapshot import catalogue_fingerprint
        from src.infrastructure.mcp.pool_catalogue import PoolEntry
        from src.infrastructure.mcp.user_context import _register_user_standard_server

        monkeypatch.setattr(settings, "mcp_hitl_required", False)
        tools = [self._WRITE, self._READ]
        server = _composio_server(
            id=UUID("abcd1234-0000-4000-8000-000000000001"),
            timeout_seconds=30,
            hitl_required=None,
            iterative_mode=False,
            react_expand_iterative=None,
            domain_description="Mail",
        )
        entry = PoolEntry(
            user_id=UUID(int=7),
            server_id=server.id,
            last_used=0.0,
            tools=tools,
            catalogue_fingerprint=catalogue_fingerprint(tools),
            configuration_fingerprint="cfg",
            has_reference_tool=False,
        )
        ctx = UserMCPToolsContext()
        _register_user_standard_server(
            server,
            entry,
            UUID(int=7),
            ctx,
            False,
            {},
            "gmail",
            "abcd1234",
            follow_declarations=True,
        )
        run_asks = {
            manifest.name.removeprefix("abcd1234_").split("__")[-1]: requires_confirmation(manifest)
            for manifest in ctx.tool_manifests
        }
        behavior = describe_server_behavior(
            BehaviorInputs(
                server_id=server.id,
                server_name=server.name,
                hitl_required=None,
                iterative_mode=False,
                react_expand_iterative=None,
                tools=tuple(tools),
                declarations_trusted=False,
            ),
            False,
        )
        page_asks = {tool.tool_name: tool.asks for tool in behavior.tools}

        assert page_asks == {"send": True, "read": False}
        assert sorted(run_asks.values()) == sorted(page_asks.values())


class TestAPlatformsServerIsItsPlatforms:
    """Its address and authentication are the platform's, it leaves through the platform,
    and it is never shared (a recipient has no platform behind it)."""

    @dataclass(frozen=True)
    class _Faked:
        """The real service, its reads and writes replaced: what the case asserts on."""

        service: UserMCPServerService
        delete: AsyncMock
        update: AsyncMock

    def _service(self, row: UserMCPServer, monkeypatch: pytest.MonkeyPatch) -> _Faked:
        service = UserMCPServerService(_db())
        repository = MagicMock()
        repository.delete = AsyncMock()
        repository.update = AsyncMock(return_value=row)
        repository.get_by_name_for_user = AsyncMock(return_value=None)
        monkeypatch.setattr(service, "repository", repository)
        monkeypatch.setattr(service, "get_with_ownership_check", AsyncMock(return_value=row))
        monkeypatch.setattr(service, "_disconnect_from_pool", AsyncMock())
        return self._Faked(service, repository.delete, repository.update)

    async def test_it_is_not_deleted_from_lia_s_list(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from src.core.exceptions import ValidationError

        row = _composio_server()
        faked = self._service(row, monkeypatch)
        with pytest.raises(ValidationError):
            await faked.service.delete_server(row.id, row.user_id)
        faked.delete.assert_not_awaited()

        await faked.service.delete_server(row.id, row.user_id, allow_platform_owned=True)
        faked.delete.assert_awaited_once()

    @pytest.mark.parametrize(
        "change",
        [
            {"url": "https://evil.example/mcp"},
            {"auth_type": "api_key", "api_key": "k" * 20},
            {"bearer_token": "t" * 20},
        ],
    )
    async def test_its_address_and_authentication_are_not_changed(
        self, change: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from unittest.mock import patch

        from src.core.exceptions import ValidationError

        row = _composio_server()
        faked = self._service(row, monkeypatch)

        # The address check passes: only the platform's ownership may refuse.
        with (
            patch(
                "src.domains.user_mcp.service.validate_http_endpoint",
                AsyncMock(return_value=(True, None)),
            ),
            pytest.raises(ValidationError),
        ):
            await faked.service.update_server(row.id, row.user_id, UserMCPServerUpdate(**change))
        faked.update.assert_not_awaited()

    async def test_its_own_settings_are_changed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        row = _composio_server()
        faked = self._service(row, monkeypatch)

        await faked.service.update_server(row.id, row.user_id, UserMCPServerUpdate(name="Mail"))

        faked.update.assert_awaited_once()

    def test_it_is_never_shared(self) -> None:
        from src.domains.peers.capability_sources import _mcp_config

        row = _composio_server(
            extra_headers=None, domain_description=None, timeout_seconds=30, iterative_mode=False
        )

        with pytest.raises(ValueError, match="platform"):
            _mcp_config(MagicMock(), row)

    def test_a_received_package_cannot_claim_a_platform(self) -> None:
        from src.domains.peers.capability_contracts import PortableMCPConfig

        with pytest.raises(ValidationError):
            PortableMCPConfig(
                name="Mail", url="https://backend.composio.dev/x/mcp", auth_type="managed"
            )

    async def test_it_is_not_authorized_through_oauth(self) -> None:
        from unittest.mock import patch

        from src.core.exceptions import ValidationError as APIValidationError
        from src.domains.user_mcp.authorization import initiate_personal_mcp_authorization

        row = _composio_server()
        with (
            patch(
                "src.domains.user_mcp.authorization.UserMCPServerService.get_with_ownership_check",
                AsyncMock(return_value=row),
            ),
            pytest.raises(APIValidationError),
        ):
            await initiate_personal_mcp_authorization(_db(), row.user_id, row.id)


class TestWhatThePageAndTheAssistantAreTold:
    """A server says its platform and whether it is usable now; the listing says each
    platform's state (its button on the page)."""

    def test_the_response_carries_the_platform_facts(self) -> None:
        from src.domains.user_mcp.schemas import UserMCPServerListResponse, UserMCPServerResponse

        fields = UserMCPServerResponse.model_fields
        assert {"managed_by", "managed_item", "platform_available"} <= set(fields)
        assert "platforms" in UserMCPServerListResponse.model_fields

    async def test_the_listing_reads_the_platforms_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from unittest.mock import patch

        from src.domains.user_mcp import router
        from src.domains.user_mcp.platforms import ManagedPlatform

        available = AsyncMock(return_value=frozenset({ManagedPlatform.COMPOSIO}))
        monkeypatch.setattr(router, "available_platforms", available)
        user = User(id=UUID(int=3), mcp_hitl_required=None)
        service = MagicMock()
        service.list_servers = AsyncMock(return_value=[])
        service.repository.tool_choices = AsyncMock(return_value={})
        service.repository.disabled_tools = AsyncMock(return_value={})
        with (
            patch.object(router, "UserMCPServerService", return_value=service),
            patch.object(router, "capability_origins", AsyncMock(return_value={})),
            patch.object(router, "capability_shares", AsyncMock(return_value={})),
            patch.object(router, "icon_views", AsyncMock(return_value={})),
        ):
            answer = await router.list_servers(user, _db())

        available.assert_awaited_once()
        assert [(p.platform, p.label, p.available) for p in answer.platforms] == [
            ("composio", "Composio", True)
        ]

    async def test_a_platform_s_server_switched_off_leaves_lia_s_list_and_its_count(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from unittest.mock import patch

        from src.domains.user_mcp import router

        own_off = UserMCPServer(id=UUID(int=1), managed_by=None, is_enabled=False)
        platform_on = _composio_server(id=UUID(int=2), is_enabled=True)
        platform_off = _composio_server(id=UUID(int=3), is_enabled=False)
        monkeypatch.setattr(router, "available_platforms", AsyncMock(return_value=frozenset()))
        monkeypatch.setattr(
            router,
            "_server_to_response",
            lambda server, *args, **kwargs: _listed(server.id),
        )
        user = User(id=UUID(int=3), mcp_hitl_required=None)
        service = MagicMock()
        service.list_servers = AsyncMock(return_value=[own_off, platform_on, platform_off])
        service.repository.tool_choices = AsyncMock(return_value={})
        service.repository.disabled_tools = AsyncMock(return_value={})
        with (
            patch.object(router, "UserMCPServerService", return_value=service),
            patch.object(router, "capability_origins", AsyncMock(return_value={})),
            patch.object(router, "capability_shares", AsyncMock(return_value={})),
            patch.object(router, "icon_views", AsyncMock(return_value={})),
        ):
            answer = await router.list_servers(user, _db())

        assert [s.id for s in answer.servers] == [own_off.id, platform_on.id]
        assert answer.total == 2
