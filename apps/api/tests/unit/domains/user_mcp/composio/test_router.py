"""The Composio routes, through HTTP: what each guards, validates, releases and answers.

The return is the one route without the person's session (a native shell's system
browser has none): its single-use state proves it, and it lands on the settings section
saying how it went — on the web, or through the app's own link. Every other route
authenticates and commits the request's session before the vendor is asked (ADR-304).
Composio switched off, the router itself refuses (ADR-280).
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.config import settings
from src.core.constants import (
    COMPOSIO_CATALOGUE_PAGE_SIZE_MAX,
    COMPOSIO_SETUP_FIELDS_MAX,
    COMPOSIO_SETUP_VALUE_MAX_CHARS,
    MCP_TOOL_CHOICE_NAME_MAX_LENGTH,
)
from src.core.dependencies import get_db
from src.core.native_client import NATIVE_CLIENT_HEADER
from src.core.session_dependencies import get_current_active_session
from src.domains.connectors.clients.composio_models import (
    ComposioError,
    ComposioErrorCode,
    ComposioToolkit,
)
from src.domains.feature_switches import guard
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.user_mcp.composio import router as composio_router
from src.domains.user_mcp.composio.connection import ReturnOutcome
from src.domains.user_mcp.composio.schemas import (
    ComposioConnectResponse,
    ComposioDisconnectResponse,
)
from src.domains.user_mcp.platform_credentials import PlatformUnavailableError
from src.domains.user_mcp.platforms import ManagedPlatform
from tests._routes import RouteContext, served_routes

pytestmark = pytest.mark.unit

OWNER = SimpleNamespace(id=UUID(int=5))


class _Session:
    """The request's session: what it was asked, in order."""

    def __init__(self) -> None:
        self.rows: list[Any] = []
        self.events: list[str] = []

    async def scalars(self, statement: Any) -> list[Any]:
        self.events.append("read")
        return self.rows

    async def commit(self) -> None:
        self.events.append("commit")


class _World(SimpleNamespace):
    pass


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Iterator[_World]:
    session = _Session()
    switched_off: set[PlatformCapability] = set()

    async def enabled(capability: PlatformCapability) -> bool:
        return capability not in switched_off

    monkeypatch.setattr(guard, "is_capability_enabled", enabled)
    app = FastAPI()
    app.include_router(composio_router.router)
    app.dependency_overrides[get_current_active_session] = lambda: OWNER
    app.dependency_overrides[get_db] = lambda: session
    with TestClient(app) as client:
        yield _World(client=client, session=session, switched_off=switched_off)


def _bypass(monkeypatch: pytest.MonkeyPatch, name: str, result: Any = None) -> list[Any]:
    """Stand in for one flow, recording what it was asked and what the session had done."""
    calls: list[Any] = []

    async def flow(*args: Any, **kwargs: Any) -> Any:
        calls.append((args, kwargs))
        return result

    monkeypatch.setattr(composio_router.connection, name, flow)
    return calls


class TestTheGuards:
    def test_composio_switched_off_refuses_the_whole_router(self, world: _World) -> None:
        world.switched_off.add(PlatformCapability.COMPOSIO)

        answer = world.client.get("/mcp/composio/toolkits")

        assert answer.status_code == 403
        assert answer.json()["detail"]["capability"] == "composio"

    def test_only_the_return_goes_without_the_person_s_session(self) -> None:
        routes = served_routes(composio_router.router)

        def authenticated(route: RouteContext) -> bool:
            return any(
                dependency.call is get_current_active_session
                for dependency in route.dependant.dependencies
            )

        assert sorted(r.path for r in routes if not authenticated(r)) == ["/mcp/composio/callback"]
        assert len(routes) == 10

    def test_no_answer_echoes_a_refused_value_nor_is_cached(self, world: _World) -> None:
        """A project auth config is created from the person's secrets (ADR-413)."""
        secret = "the-person-s-own-secret"

        answer = world.client.post(
            "/mcp/composio/toolkits/spotify/setup",
            json={"mode": "OAUTH2", "values": {"client_secret": secret * 300}},
        )

        assert answer.status_code == 422
        assert answer.json() == {"detail": {"error_code": "INVALID_INPUT"}}
        assert secret not in answer.text
        assert answer.headers["cache-control"] == "no-store"


class TestTheReturn:
    def test_the_web_lands_on_the_section_saying_how_it_went(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _bypass(monkeypatch, "complete_return", ReturnOutcome("connected", "gmail", False))

        answer = world.client.get(
            "/mcp/composio/callback?state=s1&connected_account_id=ca_1&status=success",
            follow_redirects=False,
        )

        assert answer.status_code == 302
        assert answer.headers["location"] == (
            f"{settings.frontend_url}/dashboard/settings"
            "?section=mcp-servers&composio=connected&toolkit=gmail"
        )
        assert calls == [(("s1", "ca_1"), {})]

    def test_a_shell_is_brought_back_through_its_own_link(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _bypass(monkeypatch, "complete_return", ReturnOutcome("pending", "gmail", True))

        answer = world.client.get("/mcp/composio/callback?state=s1", follow_redirects=False)

        assert answer.headers["location"] == (
            f"{settings.native_app_scheme}://mcp-callback"
            "?section=mcp-servers&composio=pending&toolkit=gmail"
        )

    def test_an_unreadable_return_names_no_toolkit(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _bypass(monkeypatch, "complete_return", ReturnOutcome("failed", None, False))

        answer = world.client.get("/mcp/composio/callback?state=x", follow_redirects=False)

        assert answer.headers["location"].endswith(
            "/dashboard/settings?section=mcp-servers&composio=failed"
        )

    def test_a_return_without_its_state_never_reaches_the_flow(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _bypass(monkeypatch, "complete_return")

        assert world.client.get("/mcp/composio/callback", follow_redirects=False).status_code == 422
        assert calls == []


class TestTheCatalogue:
    def test_the_person_s_servers_are_read_and_released_before_the_vendor(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        row = SimpleNamespace(
            id=UUID(int=9),
            managed_item="gmail",
            status="active",
            is_enabled=True,
            managed_by=ManagedPlatform.COMPOSIO.value,
        )
        world.session.rows = [row]

        async def read(account_id: UUID) -> list[ComposioToolkit]:
            assert world.session.events == ["read", "commit"] and account_id == OWNER.id
            return [
                ComposioToolkit(slug="gmail", name="Gmail", managed_auth_schemes=("OAUTH2",)),
                ComposioToolkit(slug="slack", name="Slack", managed_auth_schemes=("OAUTH2",)),
            ]

        monkeypatch.setattr(composio_router, "read_toolkits", read)

        page = world.client.get("/mcp/composio/toolkits?state=connected").json()

        assert [(i["slug"], i["state"], i["server_id"]) for i in page["items"]] == [
            ("gmail", "connected", str(row.id))
        ]
        assert page["total"] == 1

    @pytest.mark.parametrize(
        ("failure", "status", "code"),
        [
            (
                PlatformUnavailableError(ManagedPlatform.COMPOSIO),
                409,
                "COMPOSIO_PLATFORM_UNAVAILABLE",
            ),
            (ComposioError(ComposioErrorCode.RATE_LIMITED), 429, "COMPOSIO_RATE_LIMITED"),
            (ComposioError(ComposioErrorCode.KEY_REJECTED), 400, "COMPOSIO_KEY_REJECTED"),
        ],
    )
    def test_a_failure_is_said_by_its_code(
        self,
        world: _World,
        monkeypatch: pytest.MonkeyPatch,
        failure: Exception,
        status: int,
        code: str,
    ) -> None:
        async def read(account_id: UUID) -> list[ComposioToolkit]:
            raise failure

        monkeypatch.setattr(composio_router, "read_toolkits", read)

        answer = world.client.get("/mcp/composio/toolkits")

        assert (answer.status_code, answer.json()["detail"]) == (status, {"error_code": code})

    @pytest.mark.parametrize(
        "query",
        ["limit=0", f"limit={COMPOSIO_CATALOGUE_PAGE_SIZE_MAX + 1}", "offset=-1", "state=unknown"],
    )
    def test_a_query_out_of_bounds_is_refused_before_anything(
        self, world: _World, query: str
    ) -> None:
        assert world.client.get(f"/mcp/composio/toolkits?{query}").status_code == 422
        assert world.session.events == []


class TestAConnection:
    def test_the_session_is_released_and_the_surface_that_asked_is_said(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _bypass(
            monkeypatch,
            "connect_toolkit",
            ComposioConnectResponse(server_id=UUID(int=1), status="connected"),
        )

        answer = world.client.post(
            "/mcp/composio/toolkits/gmail/connect", headers={NATIVE_CLIENT_HEADER: "1"}
        )

        assert answer.json()["status"] == "connected"
        assert world.session.events == ["commit"]
        assert calls == [((OWNER.id, "gmail"), {"native": True})]

    @pytest.mark.parametrize("slug", ["Gmail", "gm%20ail", "a" * 101])
    def test_a_slug_that_names_no_toolkit_is_refused(
        self, world: _World, monkeypatch: pytest.MonkeyPatch, slug: str
    ) -> None:
        calls = _bypass(monkeypatch, "connect_toolkit")

        assert world.client.post(f"/mcp/composio/toolkits/{slug}/connect").status_code == 422
        assert calls == []


class TestTheTools:
    @pytest.mark.parametrize("tools", [[], [""], ["X" * (MCP_TOOL_CHOICE_NAME_MAX_LENGTH + 1)]])
    def test_a_choice_out_of_bounds_is_refused_before_anything(
        self, world: _World, monkeypatch: pytest.MonkeyPatch, tools: list[str]
    ) -> None:
        calls = _bypass(monkeypatch, "choose_tools")

        answer = world.client.put(
            f"/mcp/composio/servers/{UUID(int=3)}/tools", json={"tools": tools}
        )

        assert answer.status_code == 422 and calls == []

    def test_a_disconnection_says_whether_the_vendor_was_cleared(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _bypass(monkeypatch, "disconnect", ComposioDisconnectResponse(vendor_cleared=False))

        answer = world.client.delete(f"/mcp/composio/servers/{UUID(int=3)}")

        assert (answer.status_code, answer.json()) == (200, {"vendor_cleared": False})
        assert calls == [((OWNER.id, UUID(int=3)), {})]
        assert world.session.events == ["commit"]


class TestTheSetup:
    """A toolkit's project auth config, from the settings: the session released before the
    vendor, the values bounded, never answered back."""

    def _flow(self, monkeypatch: pytest.MonkeyPatch, name: str, result: Any = None) -> list[Any]:
        calls: list[Any] = []

        async def flow(*args: Any, **kwargs: Any) -> Any:
            calls.append(args)
            return result

        monkeypatch.setattr(composio_router.setup, name, flow)
        return calls

    def test_the_form_is_read_once_the_session_is_released(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from src.domains.user_mcp.composio.schemas import ComposioSetupForm

        form = ComposioSetupForm(slug="spotify", name="Spotify", configured=False, schemes=[])
        calls = self._flow(monkeypatch, "setup_form", form)

        answer = world.client.get("/mcp/composio/toolkits/spotify/setup")

        assert answer.status_code == 200 and answer.json()["slug"] == "spotify"
        assert calls == [(OWNER.id, "spotify")] and world.session.events == ["commit"]

    def test_the_values_reach_the_flow_and_are_never_answered(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = self._flow(monkeypatch, "create_setup")
        secret = "the-person-s-own-secret"

        answer = world.client.post(
            "/mcp/composio/toolkits/spotify/setup",
            json={"mode": "OAUTH2", "values": {"client_id": "id", "client_secret": secret}},
        )

        assert answer.status_code == 200 and answer.json() == {"configured": True}
        assert secret not in answer.text
        ((account, slug, mode, values),) = calls
        assert (account, slug, mode) == (OWNER.id, "spotify", "OAUTH2")
        assert values["client_secret"].get_secret_value() == secret
        assert world.session.events == ["commit"]

    @pytest.mark.parametrize(
        "values",
        [
            {f"field_{n}": "v" for n in range(COMPOSIO_SETUP_FIELDS_MAX + 1)},
            {"client_secret": "x" * (COMPOSIO_SETUP_VALUE_MAX_CHARS + 1)},
            {"not a name": "v"},
        ],
    )
    def test_values_out_of_bounds_are_refused_before_anything(
        self, world: _World, monkeypatch: pytest.MonkeyPatch, values: dict[str, str]
    ) -> None:
        calls = self._flow(monkeypatch, "create_setup")

        answer = world.client.post(
            "/mcp/composio/toolkits/spotify/setup", json={"mode": "OAUTH2", "values": values}
        )

        assert answer.status_code == 422
        assert calls == [] and world.session.events == []
        assert "x" * 64 not in answer.text
