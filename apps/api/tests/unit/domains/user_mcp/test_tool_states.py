"""A tool the person switches off: what the synthesis says, and the route that records it.

The synthesis lists every tool of the last catalogue — a switched-off one too, so the page
can switch it back on — but a switched-off tool counts for nothing a run decides: it is
never asked about, never refused to a routine, never what makes a dedicated agent's task
ask. The route switches one tool at a time: off only for a tool the last catalogue lists,
on for any name (a tool the server stopped listing can always be cleared).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, call, patch
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import StructuredValidationError
from src.domains.user_mcp.behavior import BehaviorInputs, describe_server_behavior, server_preview
from src.domains.user_mcp.behavior_router import set_tool_state, set_tool_states
from src.domains.user_mcp.behavior_schemas import (
    BehaviorPreviewRequest,
    ToolStateRequest,
    ToolStatesRequest,
)
from src.domains.user_mcp.models import UserMCPServer
from src.domains.user_mcp.tool_choice_repository import UserMCPToolChoiceRepository
from src.domains.user_mcp.tool_disable_repository import UserMCPToolDisableRepository
from src.domains.users.models import User
from src.infrastructure.mcp.catalogue_snapshot import build_snapshot, snapshot_to_jsonb

pytestmark = pytest.mark.unit

_TOOLS: list[dict[str, Any]] = [
    {"name": "delete_note", "input_schema": {}, "annotations": {"destructive_hint": True}},
    {"name": "read_note", "input_schema": {}, "annotations": {"read_only_hint": True}},
]


@pytest.fixture(autouse=True)
def _instance(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "mcp_hitl_required", False)


def _inputs(*, disabled: frozenset[str], iterative: bool = False) -> BehaviorInputs:
    return BehaviorInputs(
        server_id=uuid4(),
        server_name="Notes",
        hitl_required=None,
        iterative_mode=iterative,
        react_expand_iterative=False,
        tools=tuple(_TOOLS),
        disabled_tools=disabled,
    )


class TestTheSynthesis:
    def test_a_switched_off_tool_is_listed_off_and_never_refused_to_a_routine(self) -> None:
        behavior = describe_server_behavior(_inputs(disabled=frozenset({"delete_note"})), False)

        by_name = {tool.tool_name: tool for tool in behavior.tools}
        assert by_name["delete_note"].enabled is False
        assert by_name["read_note"].enabled is True
        assert "delete_note" not in behavior.unattended_refused

    def test_a_dedicated_agent_task_asks_only_for_the_tools_left_on(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "src.domains.user_mcp.behavior.dedicated_agents_available", lambda: True
        )
        asking = describe_server_behavior(_inputs(disabled=frozenset(), iterative=True), False)
        quiet = describe_server_behavior(
            _inputs(disabled=frozenset({"delete_note"}), iterative=True), False
        )

        assert asking.pipeline.before_task is True
        assert quiet.pipeline.before_task is False


def _row() -> UserMCPServer:
    """A server as a read hands it back: transient, no session needed."""
    return UserMCPServer(
        id=uuid4(),
        user_id=UUID(int=1),
        name="Notes",
        hitl_required=None,
        iterative_mode=False,
        managed_by=None,
        react_expand_iterative=None,
        discovered_tools_cache=snapshot_to_jsonb(
            build_snapshot(
                tools=_TOOLS,
                configuration_fingerprint="cfg",
                discovered_at=datetime(2026, 12, 9, tzinfo=UTC),
                generation=1,
            )
        ),
    )


def _user() -> User:
    return User(id=UUID(int=1), mcp_hitl_required=None)


class TestTheRoute:
    async def _call(self, request: ToolStateRequest, disabled_after: frozenset[str]) -> Any:
        row = _row()
        db = MagicMock(spec=AsyncSession)
        db.commit = AsyncMock()
        self.row, self.db = row, db
        self.disable, self.enable = AsyncMock(), AsyncMock()
        with (
            patch(
                "src.domains.user_mcp.router.UserMCPServerService.get_with_ownership_check",
                AsyncMock(return_value=row),
            ),
            patch.object(UserMCPToolChoiceRepository, "choices_for", AsyncMock(return_value={})),
            patch.object(
                UserMCPToolDisableRepository,
                "disabled_for",
                AsyncMock(return_value={row.id: disabled_after} if disabled_after else {}),
            ),
            patch.object(UserMCPToolDisableRepository, "disable", self.disable),
            patch.object(UserMCPToolDisableRepository, "enable", self.enable),
        ):
            return await set_tool_state(row.id, request, _user(), db)

    async def test_a_listed_tool_is_switched_off_and_the_synthesis_answers(self) -> None:
        behavior = await self._call(
            ToolStateRequest(tool_name="delete_note", enabled=False), frozenset({"delete_note"})
        )

        self.disable.assert_awaited_once_with(self.row.id, "delete_note")
        self.db.commit.assert_awaited_once()
        (tool,) = [t for t in behavior.tools if t.tool_name == "delete_note"]
        assert tool.enabled is False

    async def test_a_tool_the_catalogue_does_not_list_cannot_be_switched_off(self) -> None:
        with pytest.raises(StructuredValidationError):
            await self._call(ToolStateRequest(tool_name="unknown", enabled=False), frozenset())

        self.disable.assert_not_awaited()
        self.db.commit.assert_not_awaited()

    async def test_any_name_can_be_switched_back_on(self) -> None:
        await self._call(ToolStateRequest(tool_name="vanished_tool", enabled=True), frozenset())

        self.enable.assert_awaited_once_with(self.row.id, "vanished_tool")
        self.db.commit.assert_awaited_once()


class TestSeveralToolsAtOnce:
    """« Use them all / use none » (owner request 2026-12-18): one request, one commit."""

    async def _call(self, states: dict[str, bool], disabled_after: frozenset[str]) -> Any:
        row = _row()
        db = MagicMock(spec=AsyncSession)
        db.commit = AsyncMock()
        self.row, self.db = row, db
        self.disable, self.enable = AsyncMock(), AsyncMock()
        with (
            patch(
                "src.domains.user_mcp.router.UserMCPServerService.get_with_ownership_check",
                AsyncMock(return_value=row),
            ),
            patch.object(UserMCPToolChoiceRepository, "choices_for", AsyncMock(return_value={})),
            patch.object(
                UserMCPToolDisableRepository,
                "disabled_for",
                AsyncMock(return_value={row.id: disabled_after} if disabled_after else {}),
            ),
            patch.object(UserMCPToolDisableRepository, "disable", self.disable),
            patch.object(UserMCPToolDisableRepository, "enable", self.enable),
        ):
            return await set_tool_states(row.id, ToolStatesRequest(states=states), _user(), db)

    async def test_every_listed_tool_is_switched_off_in_one_commit(self) -> None:
        behavior = await self._call(
            {"delete_note": False, "read_note": False}, frozenset({"delete_note", "read_note"})
        )

        assert self.disable.await_args_list == [
            call(self.row.id, "delete_note"),
            call(self.row.id, "read_note"),
        ]
        self.db.commit.assert_awaited_once()
        assert all(tool.enabled is False for tool in behavior.tools)

    async def test_one_name_the_catalogue_does_not_list_refuses_the_whole_batch(self) -> None:
        with pytest.raises(StructuredValidationError):
            await self._call({"delete_note": False, "renamed_tool": False}, frozenset())

        self.disable.assert_not_awaited()
        self.db.commit.assert_not_awaited()

    async def test_any_name_can_be_switched_back_on_with_the_others(self) -> None:
        await self._call({"vanished_tool": True, "read_note": True}, frozenset())

        assert self.enable.await_args_list == [
            call(self.row.id, "vanished_tool"),
            call(self.row.id, "read_note"),
        ]
        self.db.commit.assert_awaited_once()

    def test_the_batch_is_bounded_by_what_a_catalogue_may_hold(self) -> None:
        ceiling = settings.mcp_max_tools_per_server
        with pytest.raises(ValidationError):
            ToolStatesRequest(states={f"tool_{i}": True for i in range(ceiling + 1)})
        with pytest.raises(ValidationError):
            ToolStatesRequest(states={})
        with pytest.raises(ValidationError):
            ToolStatesRequest(states={"": True})
        assert len(ToolStatesRequest(states={f"t{i}": True for i in range(ceiling)}).states) == (
            ceiling
        )


class TestACandidateState:
    """The form switches tools before saving: the preview judges them as a run would."""

    def test_a_candidate_state_is_previewed_and_nothing_else_moves(self) -> None:
        preview = server_preview(
            _inputs(disabled=frozenset({"read_note"})),
            False,
            BehaviorPreviewRequest(tool_states={"delete_note": False, "read_note": True}),
        )

        by_name = {tool.tool_name: tool for tool in preview.behavior.tools}
        assert by_name["delete_note"].enabled is False
        assert by_name["read_note"].enabled is True
        # A tool switched off runs no more: never a question lost.
        assert preview.questions_lost == []


class TestTheSynthesisAgreesWithTheRun:
    """What the synthesis says is on is exactly what a run registers (both shapes)."""

    @pytest.mark.parametrize("iterative", [False, True])
    def test_the_tools_left_on_are_the_tools_registered(
        self, monkeypatch: pytest.MonkeyPatch, iterative: bool
    ) -> None:
        from src.core.context import UserMCPToolsContext
        from src.infrastructure.mcp.catalogue_snapshot import catalogue_fingerprint
        from src.infrastructure.mcp.pool_catalogue import PoolEntry
        from src.infrastructure.mcp.user_context import (
            _register_user_iterative_server,
            _register_user_standard_server,
        )
        from src.infrastructure.mcp.user_tool_adapter import UserMCPToolAdapter

        monkeypatch.setattr(settings, "mcp_react_enabled", True)
        disabled = frozenset({"delete_note"})
        # A run registers only a described tool: both tools carry their description.
        tools = [{**tool, "description": f"{tool['name']} description"} for tool in _TOOLS]
        server = UserMCPServer(
            id=UUID("abcd1234-0000-4000-8000-000000000000"),
            name="Notes",
            url="https://notes.example/mcp",
            timeout_seconds=30,
            hitl_required=None,
            iterative_mode=iterative,
            managed_by=None,
            react_expand_iterative=True,
            domain_description="Personal notes",
            auth_type="none",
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
        register = _register_user_iterative_server if iterative else _register_user_standard_server
        register(
            server, entry, UUID(int=7), ctx, False, {}, "notes", "abcd1234", disabled_tools=disabled
        )
        registered = {
            instance.mcp_tool_name
            for instance in ctx.tool_instances.values()
            if isinstance(instance, UserMCPToolAdapter) and instance.mcp_tool_name
        }

        behavior = describe_server_behavior(
            BehaviorInputs(
                server_id=server.id,
                server_name="Notes",
                hitl_required=None,
                iterative_mode=iterative,
                react_expand_iterative=True,
                tools=tuple(tools),
                disabled_tools=disabled,
            ),
            False,
        )

        assert registered == {t.tool_name for t in behavior.tools if t.enabled} == {"read_note"}
