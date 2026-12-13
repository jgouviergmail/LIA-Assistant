"""Connecting, verifying and disconnecting a Composio toolkit, the vendor played by a fake.

A connection claims its row, creates the session (releasing the claim when that fails),
then activates it or sends the person to the Connect Link with a single-use state. A
return is settled on the vendor's own word, once. Disconnecting removes what the vendor
holds first, then the row; a vendor failure keeps the row.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.core.exceptions_domains import raise_private_refusal
from src.domains.connectors.clients.composio_models import (
    ComposioConnectedAccount,
    ComposioConnectLink,
    ComposioError,
    ComposioErrorCode,
    ComposioSession,
    ComposioTool,
    ComposioToolkit,
)
from src.domains.user_mcp.composio import connection, identity
from src.domains.user_mcp.composio.rows import ClaimedServer

pytestmark = pytest.mark.unit

OWNER = UUID(int=11)
GMAIL = ComposioToolkit(
    slug="gmail", name="Gmail", auth_schemes=("OAUTH2",), managed_auth_schemes=("OAUTH2",)
)
FREE = ComposioToolkit(slug="hackernews", name="HN", auth_schemes=("NO_AUTH",), no_auth=True)
#: How the vendor describes ONE toolkit read alone (measured 2026-12-09): its modes under
#: ``auth_config_details``, without the list's ``no_auth`` and ``auth_schemes``.
HACKERNEWS_ALONE: dict[str, Any] = {
    "slug": "hackernews",
    "name": "HackerNews",
    "auth_config_details": [{"name": "HackerNews", "mode": "NO_AUTH"}],
    "composio_managed_auth_schemes": [],
    "meta": {"tools_count": 14},
}
SETUP = ComposioToolkit(slug="spotify", name="Spotify", auth_schemes=("OAUTH2",))


class _Vendor:
    """The vendor as the flows read it."""

    def __init__(self) -> None:
        self.toolkits = {kit.slug: kit for kit in (GMAIL, FREE, SETUP)}
        # What one toolkit read alone answers, where it differs from the list.
        self.alone: dict[str, ComposioToolkit] = {}
        self.accounts: list[ComposioConnectedAccount] = []
        self.sessions: dict[str, list[str]] = {}
        self.deleted: list[str] = []
        self.fail_on: str | None = None
        # The project's auth configs, by toolkit; and the one each session named.
        self.auth_configs: dict[str, str] = {}
        self.named: dict[str, str | None] = {}
        self.links: list[str] = []
        self.closed = 0
        # What the vendor's catalogue declares of each tool's answer (``output_parameters``).
        self.outputs: dict[str, dict[str, Any]] = {}

    def _maybe_fail(self, operation: str) -> None:
        if self.fail_on == operation:
            raise ComposioError(ComposioErrorCode.UNAVAILABLE)

    async def get_toolkit(self, slug: str) -> ComposioToolkit:
        return self.alone.get(slug, self.toolkits[slug])

    async def project_auth_config(self, slug: str) -> str | None:
        return self.auth_configs.get(slug)

    async def list_tools(self, toolkit: str) -> tuple[ComposioTool, ...]:
        return tuple(
            ComposioTool(
                slug=f"{toolkit.upper()}_{n}",
                name=str(n),
                tags=("readOnlyHint",) * (n % 2),
                output_schema=self.outputs.get(f"{toolkit.upper()}_{n}"),
            )
            for n in range(3)
        )

    async def create_session(
        self, user_id: str, toolkit: str, tools: Any, *, auth_config: str | None = None
    ) -> ComposioSession:
        self._maybe_fail("create_session")
        session_id = f"trs_{len(self.sessions) + 1}"
        self.sessions[session_id] = list(tools)
        self.named[session_id] = auth_config
        return ComposioSession(
            session_id=session_id,
            mcp_url=f"https://backend.composio.dev/tool_router/{session_id}/mcp",
            tools=tuple(tools),
        )

    async def update_session(self, session_id: str, toolkit: str, tools: Any) -> ComposioSession:
        self._maybe_fail("update_session")
        self.sessions[session_id] = list(tools)
        return ComposioSession(session_id=session_id, mcp_url="u", tools=tuple(tools))

    async def delete_session(self, session_id: str) -> None:
        self._maybe_fail("delete_session")
        self.deleted.append(session_id)

    async def create_link(
        self, session_id: str, toolkit: str, callback_url: str
    ) -> ComposioConnectLink:
        self.links.append(callback_url)
        account = ComposioConnectedAccount(
            id=f"ca_{len(self.links)}",
            toolkit=toolkit,
            status="INITIATED",
            user_id=identity.composio_user_id(OWNER),
        )
        self.accounts.append(account)
        return ComposioConnectLink(
            redirect_url=f"https://connect.composio.dev/link/lk_{len(self.links)}",
            connected_account_id=account.id,
        )

    async def list_connected_accounts(self, user_id: str, toolkits: Any = ()) -> tuple[Any, ...]:
        return tuple(
            a
            for a in self.accounts
            if a.user_id == user_id and (not toolkits or a.toolkit in toolkits)
        )

    async def get_connected_account(self, account_id: str) -> ComposioConnectedAccount:
        return next(a for a in self.accounts if a.id == account_id)

    async def delete_connected_account(self, account_id: str) -> None:
        self._maybe_fail("delete_account")
        self.deleted.append(account_id)

    async def close(self) -> None:
        self.closed += 1


class _World(SimpleNamespace):
    pass


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> _World:
    vendor = _Vendor()
    rows: dict[UUID, SimpleNamespace] = {}
    redis: dict[str, str] = {}
    calls: list[tuple[str, UUID]] = []
    world = _World(vendor=vendor, rows=rows, redis=redis, calls=calls)

    async def client_for(account_id: UUID) -> _Vendor:
        return vendor

    @asynccontextmanager
    async def session() -> Any:
        yield object()

    async def claim_server(db: Any, user_id: UUID, toolkit: ComposioToolkit) -> ClaimedServer:
        for row in rows.values():
            if row.managed_item == toolkit.slug:
                return ClaimedServer(
                    row.id, False, row.status, row.is_enabled, dict(row.managed_state)
                )
        row = SimpleNamespace(
            id=uuid4(),
            user_id=user_id,
            managed_item=toolkit.slug,
            status="auth_required",
            is_enabled=True,
            url=settings.composio_api_base_url,
            last_error=None,
            managed_state={"phase": "claimed"},
        )
        rows[row.id] = row
        return ClaimedServer(row.id, True, row.status, True, dict(row.managed_state))

    async def load_server(db: Any, user_id: UUID, server_id: UUID) -> SimpleNamespace:
        if server_id not in rows:
            raise_private_refusal("COMPOSIO_NOT_MANAGED", 404, log_event="test")
        return rows[server_id]

    class _Service:
        def __init__(self, db: Any) -> None:
            pass

        async def delete_server(self, server_id: UUID, user_id: UUID, **kwargs: Any) -> None:
            assert kwargs == {"allow_platform_owned": True}
            calls.append(("deleted", server_id))
            rows.pop(server_id)

        async def test_connection(self, server_id: UUID, user_id: UUID, **kwargs: Any) -> dict:
            assert "before_connect" in kwargs
            calls.append(("discovered", server_id))
            return {"success": True}

    class _Redis:
        async def set(self, key: str, value: str, ex: int | None = None) -> bool:
            assert ex == settings.composio_connect_state_ttl_seconds
            redis[key] = value
            return True

        async def getdel(self, key: str) -> str | None:
            return redis.pop(key, None)

    async def cache() -> _Redis:
        return _Redis()

    monkeypatch.setattr(connection, "client_for", client_for)

    async def read_toolkits(account_id: UUID) -> list[ComposioToolkit]:
        # The catalogue as the vendor LISTS it: the reading the person's tiles show.
        return list(vendor.toolkits.values())

    monkeypatch.setattr(connection, "read_toolkits", read_toolkits)
    monkeypatch.setattr(connection, "get_db_context", session)
    monkeypatch.setattr(connection, "claim_server", claim_server)
    monkeypatch.setattr(connection, "load_server", load_server)
    monkeypatch.setattr(connection, "UserMCPServerService", _Service)
    monkeypatch.setattr(connection, "get_redis_cache", cache)
    monkeypatch.setattr(settings, "mcp_user_oauth_callback_base_url", "https://lia-back.example")
    return world


def _state_of(world: _World) -> str:
    (url,) = world.vendor.links[-1:]
    return url.split("state=", 1)[1]


async def test_a_toolkit_is_judged_by_the_reading_its_tile_shows(world: _World) -> None:
    """Read alone, a toolkit comes in another shape than the list's: Hacker News, which
    needs no account at all, read as needing a project setup and Connect refused it
    (measured on 2026-12-09). The act decides on the catalogue the person's tile shows."""
    world.vendor.alone["hackernews"] = ComposioToolkit.from_api(HACKERNEWS_ALONE)

    answer = await connection.connect_toolkit(OWNER, "hackernews", native=False)

    assert answer.status == "connected"


class TestConnecting:
    async def test_a_toolkit_needing_no_account_is_connected_at_once(self, world: _World) -> None:
        answer = await connection.connect_toolkit(OWNER, "hackernews", native=False)

        (row,) = world.rows.values()
        assert answer.status == "connected"
        assert row.status == "active" and row.managed_state["phase"] == "connected"
        assert row.url.endswith("/tool_router/trs_1/mcp")
        assert world.vendor.sessions["trs_1"] == ["HACKERNEWS_0", "HACKERNEWS_1", "HACKERNEWS_2"]
        assert world.calls == [("discovered", row.id)]
        assert world.vendor.closed == 1

    async def test_an_account_to_authorize_sends_the_person_to_the_vendor(
        self, world: _World
    ) -> None:
        answer = await connection.connect_toolkit(OWNER, "gmail", native=True)

        (row,) = world.rows.values()
        assert answer.status == "authorize" and answer.redirect_url.startswith("https://connect.")
        assert row.status == "auth_required" and row.managed_state["account_id"] == "ca_1"
        assert world.vendor.links[0].startswith(
            "https://lia-back.example/api/v1/mcp/composio/callback?state="
        )
        pending = json.loads(next(iter(world.redis.values())))
        assert (pending["toolkit"], pending["native"], pending["account_id"]) == (
            "gmail",
            True,
            "ca_1",
        )

    async def test_a_toolkit_needing_a_project_config_it_lacks_is_refused_before_anything(
        self, world: _World
    ) -> None:
        with pytest.raises(BaseAPIException) as refused:
            await connection.connect_toolkit(OWNER, "spotify", native=False)

        assert refused.value.detail == {"error_code": "COMPOSIO_SETUP_REQUIRED"}
        assert world.rows == {} and world.vendor.sessions == {}

    async def test_without_a_return_address_nothing_needing_one_is_created(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "mcp_user_oauth_callback_base_url", None)

        with pytest.raises(BaseAPIException) as refused:
            await connection.connect_toolkit(OWNER, "gmail", native=False)
        free = await connection.connect_toolkit(OWNER, "hackernews", native=False)

        assert refused.value.detail == {"error_code": "COMPOSIO_RETURN_UNCONFIGURED"}
        assert free.status == "connected"
        assert [row.managed_item for row in world.rows.values()] == ["hackernews"]
        assert list(world.vendor.sessions) == ["trs_1"]

    async def test_a_session_that_cannot_be_created_releases_the_claim(self, world: _World) -> None:
        world.vendor.fail_on = "create_session"

        with pytest.raises(BaseAPIException) as refused:
            await connection.connect_toolkit(OWNER, "gmail", native=False)

        assert refused.value.detail == {"error_code": "COMPOSIO_UNAVAILABLE"}
        assert world.rows == {}

    async def test_a_second_click_while_the_first_prepares_is_told_pending(
        self, world: _World
    ) -> None:
        await connection.claim_server(object(), OWNER, GMAIL)  # the first click's claim

        answer = await connection.connect_toolkit(OWNER, "gmail", native=False)

        assert answer.status == "pending"
        assert world.vendor.sessions == {}

    async def test_an_abandoned_authorization_gets_a_new_link_on_its_session(
        self, world: _World
    ) -> None:
        await connection.connect_toolkit(OWNER, "gmail", native=False)

        again = await connection.connect_toolkit(OWNER, "gmail", native=False)

        assert again.status == "authorize" and len(world.vendor.links) == 2
        assert list(world.vendor.sessions) == ["trs_1"]

    async def test_connecting_a_switched_off_server_switches_it_back_on(
        self, world: _World
    ) -> None:
        await connection.connect_toolkit(OWNER, "hackernews", native=False)
        (row,) = world.rows.values()
        row.is_enabled = False

        answer = await connection.connect_toolkit(OWNER, "hackernews", native=False)

        assert answer.status == "connected" and row.is_enabled is True


class TestTheReturn:
    async def test_an_authorized_return_activates_once(self, world: _World) -> None:
        await connection.connect_toolkit(OWNER, "gmail", native=True)
        state = _state_of(world)
        world.vendor.accounts[0] = world.vendor.accounts[0].model_copy(update={"status": "ACTIVE"})

        outcome = await connection.complete_return(state, "ca_1")
        again = await connection.complete_return(state, "ca_1")

        (row,) = world.rows.values()
        assert (outcome.result, outcome.toolkit, outcome.native) == ("connected", "gmail", True)
        assert row.status == "active"
        assert again.result == "failed"

    async def test_a_return_naming_another_account_activates_nothing(self, world: _World) -> None:
        await connection.connect_toolkit(OWNER, "gmail", native=False)

        outcome = await connection.complete_return(_state_of(world), "ca_other")

        assert outcome.result == "failed"
        assert next(iter(world.rows.values())).status == "auth_required"

    async def test_a_return_before_the_authorization_completed_is_pending(
        self, world: _World
    ) -> None:
        await connection.connect_toolkit(OWNER, "gmail", native=False)

        assert (await connection.complete_return(_state_of(world), None)).result == "pending"

    async def test_an_unknown_state_is_a_failure(self, world: _World) -> None:
        assert (await connection.complete_return("forged", None)).result == "failed"

    async def test_a_return_for_a_server_removed_meanwhile_is_a_failure_never_an_error(
        self, world: _World
    ) -> None:
        await connection.connect_toolkit(OWNER, "gmail", native=False)
        world.rows.clear()
        world.vendor.accounts[0] = world.vendor.accounts[0].model_copy(update={"status": "ACTIVE"})

        outcome = await connection.complete_return(_state_of(world), "ca_1")

        assert (outcome.result, outcome.toolkit) == ("failed", "gmail")

    async def test_a_corrupt_state_is_a_failure_never_an_error(self, world: _World) -> None:
        world.redis["composio:connect:bad"] = json.dumps(
            {
                "user_id": "nope",
                "server_id": "x",
                "toolkit": "gmail",
                "account_id": "a",
                "native": False,
            }
        )

        assert (await connection.complete_return("bad", None)).result == "failed"

    async def test_a_lost_return_is_recovered_from_the_vendor(self, world: _World) -> None:
        await connection.connect_toolkit(OWNER, "gmail", native=False)
        (row,) = world.rows.values()
        world.vendor.accounts[0] = world.vendor.accounts[0].model_copy(update={"status": "ACTIVE"})

        await connection.verify(OWNER, row.id)

        assert row.status == "active"


class TestDisconnecting:
    async def test_the_vendor_s_account_and_session_go_first_then_the_row(
        self, world: _World
    ) -> None:
        await connection.connect_toolkit(OWNER, "gmail", native=False)
        (row,) = list(world.rows.values())

        answer = await connection.disconnect(OWNER, row.id)

        assert answer.vendor_cleared is True
        assert world.vendor.deleted == ["ca_1", "trs_1"]
        assert world.rows == {}

    async def test_without_the_platform_the_row_alone_goes_and_that_is_said(
        self, world: _World, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from src.domains.user_mcp.platform_credentials import PlatformUnavailableError
        from src.domains.user_mcp.platforms import ManagedPlatform

        await connection.connect_toolkit(OWNER, "gmail", native=False)
        (row,) = list(world.rows.values())

        async def unavailable(account_id: UUID) -> Any:
            raise PlatformUnavailableError(ManagedPlatform.COMPOSIO)

        monkeypatch.setattr(connection, "client_for", unavailable)

        answer = await connection.disconnect(OWNER, row.id)

        assert answer.vendor_cleared is False
        assert world.rows == {} and world.vendor.deleted == []

    async def test_a_vendor_failure_keeps_the_row(self, world: _World) -> None:
        await connection.connect_toolkit(OWNER, "gmail", native=False)
        (row,) = list(world.rows.values())
        world.vendor.fail_on = "delete_account"

        with pytest.raises(BaseAPIException):
            await connection.disconnect(OWNER, row.id)

        assert row.id in world.rows


class TestTheTools:
    async def test_the_picker_says_what_is_exposed_and_what_only_reads(self, world: _World) -> None:
        await connection.connect_toolkit(OWNER, "hackernews", native=False)
        (row,) = world.rows.values()
        row.managed_state = {**row.managed_state, "tools": ["HACKERNEWS_1"]}

        answer = await connection.tools_of(OWNER, row.id)

        assert [(t.slug, t.exposed, t.read_only) for t in answer.tools] == [
            ("HACKERNEWS_0", False, False),
            ("HACKERNEWS_1", True, True),
            ("HACKERNEWS_2", False, False),
        ]

    async def test_a_choice_reaches_the_session_then_the_server_then_its_catalogue(
        self, world: _World
    ) -> None:
        await connection.connect_toolkit(OWNER, "hackernews", native=False)
        (row,) = world.rows.values()
        world.calls.clear()

        await connection.choose_tools(OWNER, row.id, ["HACKERNEWS_2"])

        assert world.vendor.sessions["trs_1"] == ["HACKERNEWS_2"]
        assert row.managed_state["tools"] == ["HACKERNEWS_2"]
        assert world.calls == [("discovered", row.id)]

    async def test_a_choice_off_the_toolkit_is_refused_and_changes_nothing(
        self, world: _World
    ) -> None:
        await connection.connect_toolkit(OWNER, "hackernews", native=False)
        (row,) = world.rows.values()

        with pytest.raises(BaseAPIException) as refused:
            await connection.choose_tools(OWNER, row.id, ["NOT_A_TOOL"])

        assert refused.value.detail == {"error_code": "COMPOSIO_TOOLS_INVALID"}
        assert world.vendor.sessions["trs_1"] == ["HACKERNEWS_0", "HACKERNEWS_1", "HACKERNEWS_2"]


async def test_a_toolkit_with_no_managed_app_connects_through_the_project_s_config(
    world: _World,
) -> None:
    """Measured 2026-12-09: its session exists only when it NAMES the project's config."""
    world.vendor.auth_configs["spotify"] = "ac_1"

    answer = await connection.connect_toolkit(OWNER, "spotify", native=False)

    assert answer.status == "authorize"
    assert world.vendor.named == {"trs_1": "ac_1"}


async def test_a_toolkit_a_managed_app_serves_names_no_config(world: _World) -> None:
    world.vendor.auth_configs["gmail"] = "ac_custom"

    await connection.connect_toolkit(OWNER, "gmail", native=False)

    assert world.vendor.named == {"trs_1": None}


async def test_a_repair_names_the_project_s_config_again_or_says_it_is_gone(
    world: _World,
) -> None:
    world.vendor.auth_configs["spotify"] = "ac_1"
    await connection.connect_toolkit(OWNER, "spotify", native=False)
    (row,) = world.rows.values()

    await connection.repair(OWNER, row.id)
    assert world.vendor.named["trs_2"] == "ac_1"

    del world.vendor.auth_configs["spotify"]
    with pytest.raises(BaseAPIException) as refused:
        await connection.repair(OWNER, row.id)
    assert refused.value.detail == {"error_code": "COMPOSIO_SETUP_REQUIRED"}
    assert set(world.vendor.sessions) == {"trs_1", "trs_2"}


async def test_a_repair_gives_a_new_session_and_keeps_the_choice(world: _World) -> None:
    await connection.connect_toolkit(OWNER, "hackernews", native=False)
    (row,) = world.rows.values()
    row.managed_state = {**row.managed_state, "tools": ["HACKERNEWS_1"]}

    await connection.repair(OWNER, row.id)

    assert row.managed_state["session_id"] == "trs_2"
    assert world.vendor.sessions["trs_2"] == ["HACKERNEWS_1"]
    assert row.url.endswith("/tool_router/trs_2/mcp")


async def test_a_repair_removes_the_old_session_once_the_new_one_is_written(
    world: _World,
) -> None:
    await connection.connect_toolkit(OWNER, "hackernews", native=False)
    (row,) = world.rows.values()

    await connection.repair(OWNER, row.id)

    assert world.vendor.deleted == ["trs_1"]


async def test_a_repair_keeps_only_the_tools_the_toolkit_still_offers(world: _World) -> None:
    await connection.connect_toolkit(OWNER, "hackernews", native=False)
    (row,) = world.rows.values()
    row.managed_state = {**row.managed_state, "tools": ["HACKERNEWS_1", "HACKERNEWS_RETIRED"]}

    await connection.repair(OWNER, row.id)

    assert world.vendor.sessions["trs_2"] == ["HACKERNEWS_1"]
    assert row.managed_state["tools"] == ["HACKERNEWS_1"]


async def test_a_repair_whose_tools_are_all_gone_takes_the_defaults(world: _World) -> None:
    await connection.connect_toolkit(OWNER, "hackernews", native=False)
    (row,) = world.rows.values()
    row.managed_state = {**row.managed_state, "tools": ["HACKERNEWS_RETIRED"]}

    await connection.repair(OWNER, row.id)

    assert world.vendor.sessions["trs_2"] == ["HACKERNEWS_0", "HACKERNEWS_1", "HACKERNEWS_2"]


async def test_composio_switched_off_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.domains.user_mcp.platform_credentials import PlatformUnavailableError
    from src.domains.user_mcp.platforms import ManagedPlatform

    async def unavailable(account_id: UUID) -> Any:
        raise PlatformUnavailableError(ManagedPlatform.COMPOSIO)

    monkeypatch.setattr(connection, "client_for", unavailable)

    with pytest.raises(BaseAPIException) as refused:
        await connection.connect_toolkit(OWNER, "gmail", native=False)

    assert refused.value.detail == {"error_code": "COMPOSIO_PLATFORM_UNAVAILABLE"}


async def test_a_repair_holds_the_kept_choice_to_today_s_cap(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await connection.connect_toolkit(OWNER, "hackernews", native=False)
    (row,) = world.rows.values()
    monkeypatch.setattr(settings, "mcp_max_tools_per_server", 2)

    await connection.repair(OWNER, row.id)

    assert world.vendor.sessions["trs_2"] == ["HACKERNEWS_0", "HACKERNEWS_1"]


#: Three declarations as the vendor's catalogue may list them: the answer itself (AllTrails'
#: shape), the envelope with the answer in its definitions (YouTube's, Hacker News',
#: LinkedIn's — both measured on 2026-12-12), and an envelope naming no field of it.
_DESCRIBED = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {"type": "object"}}},
}
_REFERENCED = {
    "type": "object",
    "$defs": {
        "Stories": {
            "type": "object",
            "properties": {"ids": {"type": "array", "items": {"type": "integer"}}},
        }
    },
    "properties": {
        "data": {"$ref": "#/$defs/Stories"},
        "successful": {"type": "boolean"},
        "error": {"type": "string"},
    },
}
_OPAQUE = {
    "type": "object",
    "properties": {
        "data": {"type": "object"},
        "successful": {"type": "boolean"},
        "error": {"type": "string"},
    },
}


class TestTheDeclaredAnswers:
    """ADR-390 amendment 2026-12-12: what the vendor's catalogue declares of the exposed
    tools' answers is kept with the server, read from the listing each flow already makes."""

    async def test_a_connection_keeps_what_its_tools_declare(self, world: _World) -> None:
        world.vendor.outputs = {
            "HACKERNEWS_0": _DESCRIBED,
            "HACKERNEWS_1": _REFERENCED,
            "HACKERNEWS_2": _OPAQUE,
        }

        await connection.connect_toolkit(OWNER, "hackernews", native=False)

        (row,) = world.rows.values()
        answers = row.managed_state["answers"]
        assert set(answers) == {"HACKERNEWS_0", "HACKERNEWS_1"}
        assert answers["HACKERNEWS_0"] == _DESCRIBED
        assert set(answers["HACKERNEWS_1"]["properties"]) == {"ids"}

    async def test_a_choice_keeps_only_the_chosen_tools_declarations(self, world: _World) -> None:
        world.vendor.outputs = {"HACKERNEWS_0": _DESCRIBED, "HACKERNEWS_2": _DESCRIBED}
        await connection.connect_toolkit(OWNER, "hackernews", native=False)
        (row,) = world.rows.values()

        await connection.choose_tools(OWNER, row.id, ["HACKERNEWS_2"])

        assert row.managed_state["answers"] == {"HACKERNEWS_2": _DESCRIBED}

    async def test_a_repair_reads_them_again(self, world: _World) -> None:
        await connection.connect_toolkit(OWNER, "hackernews", native=False)
        (row,) = world.rows.values()
        world.vendor.outputs = {"HACKERNEWS_1": _DESCRIBED}

        await connection.repair(OWNER, row.id)

        assert row.managed_state["answers"] == {"HACKERNEWS_1": _DESCRIBED}

    def test_the_vendor_s_listing_carries_them(self) -> None:
        tool = ComposioTool.from_api(
            {"slug": "HACKERNEWS_0", "name": "Latest", "output_parameters": _DESCRIBED}
        )

        assert tool.output_schema == _DESCRIBED
