"""The assistant's Composio acts (ADR-413): prepared from the port, confirmed, then run.

Preparation commits the request's session before the vendor is asked and seals what the
card shows; a choice of tools the app does not offer is refused before any card.
Execution refuses a draft that is not the person's or no longer says what it was built
from, releases the session before the vendor, and files what it observed; a refusal of
the vendor ends the act as a finite command refusal.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.application import composio_actions
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.composio_action_schemas import (
    ComposioConnectInput,
    ComposioDisconnectInput,
    ComposioToolsInput,
)
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.users.preference_cas import PreferenceWriteReceipt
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

OWNER = UUID(int=41)
SERVER = UUID(int=42)


def _session(events: list[str]) -> AsyncSession:
    """A session recording when the request's transaction ends."""
    session = MagicMock(spec=AsyncSession)
    session.commit = AsyncMock(side_effect=lambda: events.append("commit"))
    return session


def _receipt() -> PreferenceWriteReceipt:
    """The command's receipt: handed through to the filing, which the cases replace."""
    return MagicMock(spec=PreferenceWriteReceipt)


class _Port:
    """The person's Composio as the acts reach it; ``refuse`` makes it refuse."""

    def __init__(self, events: list[str]) -> None:
        self.events = events
        self.refuse: str | None = None

    def _asked(self, what: str) -> None:
        self.events.append(what)
        if self.refuse:
            raise ComposioPortRefusal(self.refuse)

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
        raise AssertionError("an act reads no catalogue")

    async def toolkit(self, actor_id: UUID, slug: str) -> ComposioToolkitView:
        self._asked("toolkit")
        return ComposioToolkitView(slug, "Gmail", "", 61, "managed", "available", None)

    async def server(self, actor_id: UUID, server_id: UUID) -> ComposioServerView:
        self._asked("server")
        return ComposioServerView(server_id, "Gmail", "gmail", "active", True)

    async def tools(self, actor_id: UUID, server_id: UUID) -> tuple[ComposioToolView, ...]:
        self._asked("tools")
        return (
            ComposioToolView("GMAIL_SEND", "Send", "", False, True),
            ComposioToolView("GMAIL_LIST", "List", "", True, False),
        )

    async def connect(self, actor_id: UUID, slug: str) -> ComposioConnectView:
        self._asked("connect")
        return ComposioConnectView(SERVER, "authorize", "https://connect.composio.dev/l")

    async def disconnect(self, actor_id: UUID, server_id: UUID) -> bool:
        self._asked("disconnect")
        return False

    async def choose_tools(self, actor_id: UUID, server_id: UUID, chosen: list[str]) -> None:
        self._asked(f"choose:{','.join(chosen)}")


class _World:
    def __init__(self, events: list[str], port: _Port) -> None:
        self.events = events
        self.port = port
        self.filed: list[dict[str, Any]] = []


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Iterator[_World]:
    events: list[str] = []
    port = _Port(events)
    state = _World(events, port)

    async def access(db: Any, actor_id: UUID) -> None:
        events.append("access")

    async def check(db: Any, actor_id: UUID, draft: Any) -> None:
        events.append("check")

    async def commit_change(
        db: Any, actor_id: UUID, draft: Any, receipt: Any, apply: Any, *, committed_values: Any
    ) -> None:
        events.append("receipt")
        state.filed.append(committed_values)

    monkeypatch.setattr(composio_actions, "require_personal_mcp_access", access)
    monkeypatch.setattr(composio_actions, "check_personal_mcp_write", check)
    monkeypatch.setattr(composio_actions, "commit_personal_mcp_change", commit_change)
    previous = composio_contract.configure_composio_port(port)
    yield state
    composio_contract.configure_composio_port(previous)


def _sealed_tools(snapshot: Mapping[str, object]) -> object:
    """The tools a card's snapshot names."""
    section = snapshot["composio_tools"]
    assert isinstance(section, dict)
    return section["tools"]


async def _connect_draft(world: _World) -> ApplicationActionDraftContent:
    return await composio_actions.prepare_composio_connect(
        _session(world.events), OWNER, ComposioConnectInput(slug="gmail")
    )


class TestPreparation:
    async def test_the_session_is_released_before_the_vendor_and_the_card_sealed(
        self, world: _World
    ) -> None:
        draft = await _connect_draft(world)

        assert world.events == ["access", "commit", "toolkit"]
        assert (
            draft.before
            == draft.after
            == {
                "composio_connect": {
                    "name": "Gmail",
                    "slug": "gmail",
                    "connection": "managed",
                    "tools_count": 61,
                }
            }
        )

    async def test_a_vendor_refusal_is_a_finite_command_refusal(self, world: _World) -> None:
        world.port.refuse = "COMPOSIO_NOT_FOUND"

        with pytest.raises(CommandRejected) as refused:
            await _connect_draft(world)

        assert refused.value.code == "NOT_FOUND"

    @pytest.mark.parametrize(
        "tools", [("GMAIL_SEND", "GMAIL_RETIRED"), ("GMAIL_SEND", "GMAIL_SEND")]
    )
    async def test_a_choice_the_app_does_not_offer_is_refused_before_any_card(
        self, world: _World, tools: tuple[str, ...]
    ) -> None:
        with pytest.raises(CommandRejected) as refused:
            await composio_actions.prepare_composio_tools(
                _session(world.events),
                OWNER,
                ComposioToolsInput(server_id=SERVER, tools=tools),
            )

        assert refused.value.code == "INVALID_PARAM_VALUE"

    async def test_a_choice_seals_what_is_exposed_and_what_would_be(self, world: _World) -> None:
        draft = await composio_actions.prepare_composio_tools(
            _session(world.events),
            OWNER,
            ComposioToolsInput(server_id=SERVER, tools=("GMAIL_LIST",)),
        )

        assert _sealed_tools(draft.before) == ["GMAIL_SEND"]
        assert _sealed_tools(draft.after) == ["GMAIL_LIST"]


class TestExecution:
    async def test_a_connection_runs_after_the_release_and_files_its_status(
        self, world: _World
    ) -> None:
        draft = await _connect_draft(world)
        world.events.clear()

        await composio_actions.execute_composio_connect(
            _session(world.events), OWNER, draft, _receipt()
        )

        assert world.events == ["check", "commit", "connect", "receipt"]
        (filed,) = world.filed
        assert filed["composio_connect"]["connect_status"] == "authorize"
        # A vendor link never reaches the thread: the person opens it from the settings.
        assert "redirect_url" not in filed["composio_connect"]

    async def test_another_account_s_draft_is_refused(self, world: _World) -> None:
        draft = await _connect_draft(world)

        with pytest.raises(CommandRejected) as refused:
            await composio_actions.execute_composio_connect(
                _session(world.events), UUID(int=99), draft, _receipt()
            )

        assert refused.value.code == "FORBIDDEN"

    async def test_a_draft_that_no_longer_says_what_it_was_built_from_is_refused(
        self, world: _World
    ) -> None:
        draft = await _connect_draft(world)
        forged = draft.model_copy(update={"before": {"composio_connect": {"name": "Other"}}})

        with pytest.raises(CommandRejected) as refused:
            await composio_actions.execute_composio_connect(
                _session(world.events), OWNER, forged, _receipt()
            )

        assert refused.value.code == "INVALID_INPUT"
        assert "connect" not in world.events

    async def test_a_disconnection_files_whether_composio_was_told(self, world: _World) -> None:
        draft = await composio_actions.prepare_composio_disconnect(
            _session(world.events), OWNER, ComposioDisconnectInput(server_id=SERVER)
        )

        await composio_actions.execute_composio_disconnect(
            _session(world.events), OWNER, draft, _receipt()
        )

        assert world.filed[-1]["composio_disconnect"]["vendor_cleared"] is False

    async def test_a_choice_of_tools_reaches_the_vendor_as_asked(self, world: _World) -> None:
        draft = await composio_actions.prepare_composio_tools(
            _session(world.events),
            OWNER,
            ComposioToolsInput(server_id=SERVER, tools=("GMAIL_LIST",)),
        )

        await composio_actions.execute_composio_tools(
            _session(world.events), OWNER, draft, _receipt()
        )

        assert "choose:GMAIL_LIST" in world.events
        assert world.filed[-1] == draft.after

    async def test_a_vendor_refusal_at_execution_ends_the_act(self, world: _World) -> None:
        draft = await _connect_draft(world)
        world.port.refuse = "COMPOSIO_SETUP_REQUIRED"

        with pytest.raises(CommandRejected) as refused:
            await composio_actions.execute_composio_connect(
                _session(world.events), OWNER, draft, _receipt()
            )

        assert refused.value.code == "CONFIGURATION_ERROR"
        assert world.filed == []


@pytest.mark.parametrize(
    "slug", ["../admin", "gmail/../x", "GMAIL", "a b", "", "x" * 101, "gmail?x=1"]
)
def test_a_slug_that_names_no_app_is_refused_before_anything(slug: str) -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ComposioConnectInput(slug=slug)


def test_an_app_s_slug_is_kept_as_given() -> None:
    assert ComposioConnectInput(slug="google_calendar-2").slug == "google_calendar-2"


def test_each_act_names_its_progress_wording_after_its_tool() -> None:
    """The key is a literal (the wording guard reads it) and it is the tool's own name."""
    from src.domains.agents.application.composio_action_specs import (
        COMPOSIO_CONNECT_MANIFEST,
        COMPOSIO_DISCONNECT_MANIFEST,
        COMPOSIO_TOOLS_MANIFEST,
    )
    from src.domains.agents.application.composio_read_spec import COMPOSIO_READ_MANIFEST

    for manifest in (
        COMPOSIO_READ_MANIFEST,
        COMPOSIO_CONNECT_MANIFEST,
        COMPOSIO_DISCONNECT_MANIFEST,
        COMPOSIO_TOOLS_MANIFEST,
    ):
        assert manifest.display is not None
        assert manifest.display.i18n_key == manifest.name.removesuffix("_tool")
