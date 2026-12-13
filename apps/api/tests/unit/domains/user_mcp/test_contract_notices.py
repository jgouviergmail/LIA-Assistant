"""A server whose contract changed is told to its owner — once, after the write commits.

Both catalogue writers (the conditional publication, the manual test) arm a notice on
the session that writes the new catalogue: it leaves only once that transaction commits,
a rollback drops it. Never for a first discovery, never for the person's own change of
address or credentials (the catalogue was taken under another configuration), never for
a reworded description. Delivery dedupes on the new contract (two writers that saw one
change notify once; Redis lost: notify anyway), and one notification names every server
of one person a transaction changed, with what changed — in the person's language, under
the ``mcp_contract`` event the person switches in Settings › Notifications.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.shared.notification_events import (
    EVENT_SPECS,
    NotificationEvent,
    event_for_task_type,
)
from src.domains.user_mcp import contract_notices
from src.domains.user_mcp.contract_notices import ContractNotice, notice_for
from src.domains.user_mcp.models import UserMCPServer
from src.domains.user_mcp.service import UserMCPServerService
from src.infrastructure.mcp.catalogue_snapshot import ValidSnapshot, build_snapshot
from src.infrastructure.mcp.pool_catalogue import PoolEntry

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)


def _snapshot(tools: list[dict[str, Any]], *, configuration: str = "cfg") -> ValidSnapshot:
    return ValidSnapshot(
        build_snapshot(
            tools=tools, configuration_fingerprint=configuration, discovered_at=NOW, generation=1
        )
    )


def _tool(name: str, **extra: Any) -> dict[str, Any]:
    return {"name": name, "input_schema": {"type": "object"}, **extra}


class TestWhenANoticeIsDue:
    def test_a_changed_contract_under_the_same_configuration_is_noticed(self) -> None:
        previous = _snapshot([_tool("read"), _tool("delete")])
        current = _snapshot([_tool("read"), _tool("archive")]).snapshot
        owner, server = uuid4(), uuid4()

        notice = notice_for(owner, server, "Notes", previous, current)

        assert notice is not None
        assert (notice.user_id, notice.server_id, notice.server_name) == (owner, server, "Notes")
        assert (notice.change.added, notice.change.removed) == (("archive",), ("delete",))

    def test_a_first_discovery_is_never_noticed(self) -> None:
        current = _snapshot([_tool("read")]).snapshot

        assert notice_for(uuid4(), uuid4(), "Notes", None, current) is None

    def test_the_person_s_own_change_of_configuration_is_never_noticed(self) -> None:
        previous = _snapshot([_tool("read")], configuration="old-address")
        current = _snapshot([_tool("read"), _tool("archive")], configuration="new").snapshot

        assert notice_for(uuid4(), uuid4(), "Notes", previous, current) is None

    def test_a_reworded_description_is_never_noticed(self) -> None:
        previous = _snapshot([_tool("read", description="Reads.")])
        current = _snapshot([_tool("read", description="Reads a note.")]).snapshot

        assert notice_for(uuid4(), uuid4(), "Notes", previous, current) is None


class TestTheEvent:
    def test_the_event_has_its_row_in_the_grid_and_its_task_type(self) -> None:
        assert NotificationEvent.MCP_CONTRACT in EVENT_SPECS
        assert event_for_task_type(contract_notices.MCP_CONTRACT_TASK_TYPE) is (
            NotificationEvent.MCP_CONTRACT
        )


def _tested_server(cached: list[dict[str, Any]], *, description: str | None) -> UserMCPServer:
    """The row a manual test probes: its last catalogue, as stored."""
    from src.infrastructure.mcp.catalogue_snapshot import snapshot_to_jsonb

    return UserMCPServer(
        id=uuid4(),
        user_id=uuid4(),
        name="Notes",
        domain_description=description,
        auth_type="none",
        discovered_tools_cache=snapshot_to_jsonb(_snapshot(cached).snapshot),
    )


def _probed(server: UserMCPServer, tools: list[dict[str, Any]]) -> PoolEntry:
    """What the probe discovered on the same configuration."""
    return PoolEntry(
        user_id=server.user_id,
        server_id=server.id,
        last_used=0.0,
        tools=tools,
        configuration_fingerprint="cfg",
    )


def _notice(owner: UUID, name: str = "Notes") -> ContractNotice:
    previous = _snapshot([_tool("read"), _tool("delete")])
    current = _snapshot([_tool("read"), _tool("archive"), _tool("send")]).snapshot
    notice = notice_for(owner, uuid4(), name, previous, current)
    assert notice is not None
    return notice


class TestTheDelivery:
    @pytest.fixture
    def world(self, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
        world = SimpleNamespace(dispatched=[], claimed=set(), redis_down=False, users={})

        async def claim(key: str) -> bool:
            if world.redis_down:
                raise ConnectionError("redis")
            if key in world.claimed:
                return False
            world.claimed.add(key)
            return True

        class _Dispatcher:
            async def dispatch(self, **kwargs: Any) -> None:
                world.dispatched.append(kwargs)

        monkeypatch.setattr(contract_notices, "_claim_notice", claim)
        monkeypatch.setattr(contract_notices, "NotificationDispatcher", _Dispatcher)
        db = MagicMock()
        # The account row as the database holds it: the real filter decides who is told.
        db.get = AsyncMock(side_effect=lambda model, user_id: world.users.get(user_id))
        db.__aenter__ = AsyncMock(return_value=db)
        db.__aexit__ = AsyncMock(return_value=None)
        monkeypatch.setattr(contract_notices, "get_db_context", lambda: db)
        return world

    async def test_one_notification_names_every_server_of_the_person(
        self, world: SimpleNamespace
    ) -> None:
        owner = uuid4()
        world.users[owner] = SimpleNamespace(
            id=owner, language="fr", is_active=True, deleted_at=None
        )
        first, second = _notice(owner, "Notes"), _notice(owner, "Agenda")

        await contract_notices.deliver_notices({first.server_id: first, second.server_id: second})

        assert len(world.dispatched) == 1
        sent = world.dispatched[0]
        assert sent["task_type"] == "mcp_contract"
        assert "Notes" in sent["content"] and "Agenda" in sent["content"]
        assert "section=mcp-servers" in sent["content"]
        assert sent["title"] and sent["title"] != "Notification"

    async def test_one_change_seen_by_two_writers_is_told_once(
        self, world: SimpleNamespace
    ) -> None:
        owner = uuid4()
        world.users[owner] = SimpleNamespace(
            id=owner, language="en", is_active=True, deleted_at=None
        )
        notice = _notice(owner)

        await contract_notices.deliver_notices({notice.server_id: notice})
        await contract_notices.deliver_notices({notice.server_id: notice})

        assert len(world.dispatched) == 1

    async def test_redis_lost_still_tells_the_person(self, world: SimpleNamespace) -> None:
        owner = uuid4()
        world.users[owner] = SimpleNamespace(
            id=owner, language="en", is_active=True, deleted_at=None
        )
        world.redis_down = True
        notice = _notice(owner)

        await contract_notices.deliver_notices({notice.server_id: notice})

        assert len(world.dispatched) == 1

    async def test_an_account_gone_or_inactive_is_told_nothing(
        self, world: SimpleNamespace
    ) -> None:
        inactive, deleted = uuid4(), uuid4()
        world.users[inactive] = SimpleNamespace(
            id=inactive, language="en", is_active=False, deleted_at=None
        )
        world.users[deleted] = SimpleNamespace(
            id=deleted, language="en", is_active=True, deleted_at=NOW
        )

        await contract_notices.deliver_notices(
            {n.server_id: n for n in (_notice(inactive), _notice(deleted), _notice(uuid4()))}
        )

        assert world.dispatched == []

    @pytest.mark.parametrize("language", ["en", "fr", "de", "es", "it", "zh-CN"])
    async def test_the_counts_are_said_in_every_language(
        self, world: SimpleNamespace, language: str
    ) -> None:
        owner = uuid4()
        world.users[owner] = SimpleNamespace(
            id=owner, language=language, is_active=True, deleted_at=None
        )
        notice = _notice(owner)

        await contract_notices.deliver_notices({notice.server_id: notice})

        content = world.dispatched[0]["content"]
        assert "2" in content and "1" in content  # two added, one removed


class TestBothWritersArmIt:
    """The conditional publication and the manual test arm on the session that writes."""

    async def test_the_manual_test_arms_on_its_own_session(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from src.domains.user_mcp import catalogue_publication

        armed: list[tuple[Any, dict[Any, Any]]] = []
        monkeypatch.setattr(
            contract_notices,
            "arm_after_commit",
            lambda db, signal, facts: armed.append((db, facts)),
        )
        monkeypatch.setattr(
            catalogue_publication, "build_connection_embeddings", AsyncMock(return_value={})
        )
        server = _tested_server([_tool("read"), _tool("delete")], description="Notes")
        entry = _probed(server, [_tool("read"), _tool("archive")])
        service = UserMCPServerService(MagicMock(spec=AsyncSession))

        await catalogue_publication.probe_update_data(
            service, server, entry, user_id=server.user_id, generation=2
        )

        assert len(armed) == 1
        db, facts = armed[0]
        assert db is service.db
        assert facts[server.id].change.added == ("archive",)

    async def test_the_conditional_publication_arms_on_its_short_session(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from src.domains.user_mcp import catalogue_publication
        from src.infrastructure.mcp.catalogue_snapshot import snapshot_to_jsonb

        armed: list[tuple[Any, dict[Any, Any]]] = []
        monkeypatch.setattr(
            contract_notices,
            "arm_after_commit",
            lambda db, signal, facts: armed.append((db, facts)),
        )
        stored = _snapshot([_tool("read")])
        row = SimpleNamespace(
            id=uuid4(),
            user_id=uuid4(),
            name="Notes",
            is_enabled=True,
            status="active",
            url="https://mcp.example.test/mcp",
            timeout_seconds=30,
            extra_headers=None,
            discovered_tools_cache=snapshot_to_jsonb(stored.snapshot),
            tool_embeddings_cache=None,
        )
        result = MagicMock()
        result.scalar_one_or_none.return_value = row
        db = MagicMock()
        db.execute = AsyncMock(return_value=result)
        db.__aenter__ = AsyncMock(return_value=db)
        db.__aexit__ = AsyncMock(return_value=None)
        monkeypatch.setattr("src.infrastructure.database.session.get_db_context", lambda: db)
        monkeypatch.setattr(
            "src.infrastructure.mcp.catalogue_fingerprint.connection_fingerprint",
            lambda *args: "cfg",
        )
        monkeypatch.setattr(
            "src.infrastructure.mcp.auth.build_auth_for_server", lambda server: object()
        )
        current = build_snapshot(
            tools=[_tool("read"), _tool("send")],
            configuration_fingerprint="cfg",
            discovered_at=NOW,
            generation=2,
        )

        outcome = await catalogue_publication.publish_catalogue_if_current(
            user_id=row.user_id, server_id=row.id, snapshot=current, tool_embeddings=None
        )

        assert outcome == "published"
        assert len(armed) == 1 and armed[0][0] is db
        assert armed[0][1][row.id].change.added == ("send",)


async def test_a_test_that_fails_after_the_discovery_arms_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The test then writes an error status and commits: a notice armed early would leave."""
    from src.domains.user_mcp import catalogue_publication

    armed: list[Any] = []
    monkeypatch.setattr(
        contract_notices, "arm_after_commit", lambda db, signal, facts: armed.append(facts)
    )
    server = _tested_server([_tool("read")], description=None)
    entry = _probed(server, [_tool("read"), _tool("archive")])
    service = UserMCPServerService(MagicMock(spec=AsyncSession))
    monkeypatch.setattr(
        service, "_llm_generate_description", AsyncMock(side_effect=RuntimeError("model"))
    )

    with pytest.raises(RuntimeError):
        await catalogue_publication.probe_update_data(
            service, server, entry, user_id=server.user_id, generation=2
        )

    assert armed == []
