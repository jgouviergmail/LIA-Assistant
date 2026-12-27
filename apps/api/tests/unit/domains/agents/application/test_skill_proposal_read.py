"""The assistant reads which skills wait to be installed (ADR-327 amendment 2026-12-24).

Where no card is drawn a person installs a proposed skill by asking for it, and
the assistant must first say what is waiting: each pending proposal by its id,
its name, its dates and its files — names and sizes, never a file's text. The
request's transaction ends before the cache is asked (ADR-304); a cache that
does not answer and an instance where chat skills are switched off are said,
never read as « nothing is waiting ».
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest
from langgraph.store.memory import InMemoryStore
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import AuthorizationError
from src.domains.agents.application import skill_proposal_read
from src.domains.agents.application.availability import application_access_error_code
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.operation_spec import OperationKind
from src.domains.agents.application.registry import APPLICATION_OPERATIONS
from src.domains.agents.application.skill_proposal_read_schemas import (
    SKILL_PROPOSAL_READ_LIMIT_MAX,
    SkillProposalReadInput,
    SkillProposalReadProjection,
)
from src.domains.agents.application.skill_proposal_read_spec import (
    SKILL_PROPOSAL_READ_MANIFEST,
    SKILL_PROPOSAL_READ_OPERATION,
)
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.agents.tools import application_skill_tools
from src.domains.agents.tools.application_skill_tools import get_lia_skill_proposals_tool
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.skills import proposal_service
from tests.helpers.runtime_context import installed_runtime_context, make_tool_runtime
from tests.unit.domains.skills.test_proposal_listing import IndexedRedis, _kept, _proposal

pytestmark = pytest.mark.unit

OWNER = UUID("11111111-1111-1111-1111-111111111111")
MANIFEST = "---\nname: notes\n---\nsecret"


class RecordingRedis(IndexedRedis):
    """The listing's cache, saying when it is asked."""

    def __init__(self, events: list[str]) -> None:
        super().__init__()
        self.events = events

    async def zrange(self, key: str, start: int, end: int) -> list[str]:
        self.events.append("cache")
        return await super().zrange(key, start, end)


def _session(events: list[str]) -> AsyncSession:
    """A session recording when the request's transaction ends."""
    session = MagicMock(spec=AsyncSession)
    session.commit = AsyncMock(side_effect=lambda: events.append("commit"))
    return session


@pytest.fixture
def events(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The order of what the read does; the account's authority is granted."""
    seen: list[str] = []

    async def access(db: Any, actor_id: UUID) -> None:
        seen.append("access")

    monkeypatch.setattr(skill_proposal_read, "require_skill_access", access)
    monkeypatch.setattr(settings, "skills_chat_import_enabled", True)
    return seen


@pytest.fixture
def redis(events: list[str], monkeypatch: pytest.MonkeyPatch) -> RecordingRedis:
    cache = RecordingRedis(events)
    monkeypatch.setattr(proposal_service, "get_redis_cache", AsyncMock(return_value=cache))
    return cache


async def _read(events: list[str], **query: int) -> SkillProposalReadProjection:
    return await skill_proposal_read.read_skill_proposals(
        _session(events), OWNER, SkillProposalReadInput(**query)
    )


class TestTheReading:
    async def test_the_reading_names_each_proposal_and_its_files_without_their_text(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        _kept(
            redis,
            _proposal(
                OWNER,
                "notes",
                "a" * 32,
                files={"references/r.md": "é", "SKILL.md": MANIFEST},
                replaces="f" * 64,
            ),
        )

        reading = await _read(events)

        (item,) = reading.items
        assert item.proposal_id == "a" * 32
        assert (item.name, item.description) == ("notes", "What notes does.")
        assert item.created_at == datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
        assert item.expires_at == datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
        assert item.replaces_installed is True
        # The manifest first, then by path; sizes in UTF-8 bytes (« é » is two).
        assert [(file.path, file.size_bytes) for file in item.files] == [
            ("SKILL.md", 26),
            ("references/r.md", 2),
        ]
        assert "secret" not in reading.model_dump_json()
        assert (reading.total, reading.next_offset) == (1, None)

    async def test_a_new_skill_replaces_nothing(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        _kept(redis, _proposal(OWNER, "notes", "a" * 32))

        assert (await _read(events)).items[0].replaces_installed is False

    async def test_two_proposals_of_one_name_are_both_listed_with_their_dates(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        _kept(redis, _proposal(OWNER, "notes", "a" * 32, created_at="2026-12-24T09:00:00+00:00"))
        _kept(redis, _proposal(OWNER, "notes", "b" * 32, created_at="2026-12-24T11:00:00+00:00"))

        reading = await _read(events)

        assert reading.total == 2
        assert [(item.proposal_id, item.name, item.created_at.hour) for item in reading.items] == [
            ("b" * 32, "notes", 11),
            ("a" * 32, "notes", 9),
        ]

    async def test_a_page_states_the_exact_total_and_where_the_next_one_starts(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        for hour, proposal_id in ((8, "a" * 32), (9, "b" * 32), (10, "c" * 32)):
            _kept(
                redis,
                _proposal(
                    OWNER,
                    f"skill-{hour}",
                    proposal_id,
                    created_at=f"2026-12-24T{hour:02d}:00:00+00:00",
                ),
            )

        first = await _read(events, limit=2)
        last = await _read(events, limit=2, offset=2)
        beyond = await _read(events, offset=3)

        assert [item.name for item in first.items] == ["skill-10", "skill-9"]
        assert (first.total, first.next_offset) == (3, 2)
        assert [item.name for item in last.items] == ["skill-8"]
        assert (last.total, last.next_offset) == (3, None)
        assert (beyond.items, beyond.total, beyond.next_offset) == ((), 3, None)

    async def test_nothing_waiting_is_an_empty_page_not_a_failure(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        reading = await _read(events)

        assert (reading.items, reading.total, reading.next_offset) == ((), 0, None)

    async def test_the_transaction_ends_before_the_cache_is_asked(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        """No session across a wait (ADR-304), and the authority is read again after it."""
        _kept(redis, _proposal(OWNER, "notes", "a" * 32))

        await _read(events)

        assert events == ["access", "commit", "cache", "access"]

    async def test_switched_off_chat_skills_are_said_and_the_cache_is_never_asked(
        self, events: list[str], redis: RecordingRedis, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _kept(redis, _proposal(OWNER, "notes", "a" * 32))
        monkeypatch.setattr(settings, "skills_chat_import_enabled", False)

        with pytest.raises(AuthorizationError) as refused:
            await _read(events)

        assert application_access_error_code(refused.value) == "CAPABILITY_DISABLED"
        assert "cache" not in events

    async def test_a_cache_that_does_not_answer_is_said_never_read_as_nothing_waiting(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        _kept(redis, _proposal(OWNER, "notes", "a" * 32))
        redis.fail = True

        with pytest.raises(CommandRejected) as refused:
            await _read(events)

        assert refused.value.code == "DEPENDENCY_ERROR"

    async def test_a_page_too_large_for_one_answer_asks_for_a_smaller_one(
        self, events: list[str], redis: RecordingRedis
    ) -> None:
        """Two proposals of 400 long-named files exceed one answer; each alone fits."""
        files = {f"references/{'x' * 60}-{index:03d}.md": "text" for index in range(400)}
        files["SKILL.md"] = MANIFEST
        _kept(redis, _proposal(OWNER, "large", "a" * 32, files=files))
        _kept(redis, _proposal(OWNER, "large", "b" * 32, files=files))

        with pytest.raises(ValueError, match="smaller page"):
            await _read(events)

        alone = await _read(events, limit=1)
        assert len(alone.items[0].files) == 401 and alone.next_offset == 1


class TestTheContract:
    @pytest.mark.parametrize(
        "query",
        [
            {"user_id": str(OWNER)},
            {"owner_id": str(OWNER)},
            {"proposal_id": "a" * 32},
            {"limit": True},
            {"limit": 0},
            {"limit": SKILL_PROPOSAL_READ_LIMIT_MAX + 1},
            {"offset": -1},
            {"offset": False},
        ],
    )
    def test_the_query_is_a_bounded_page_of_the_account_and_nothing_else(
        self, query: dict[str, object]
    ) -> None:
        with pytest.raises(ValidationError):
            SkillProposalReadInput.model_validate(query)

    def test_the_operation_is_a_read_of_the_skills_section_under_the_skills_capability(
        self,
    ) -> None:
        spec = APPLICATION_OPERATIONS.get("skill_proposal.read")

        assert spec is SKILL_PROPOSAL_READ_OPERATION
        assert spec.tool_name == "get_lia_skill_proposals_tool"
        assert spec.kind is OperationKind.READ and spec.sections == ("skills",)
        assert spec.required_capabilities == (PlatformCapability.SKILLS,)
        assert spec.input_model is SkillProposalReadInput
        assert spec.output_model is SkillProposalReadProjection

    def test_the_model_reads_the_schema_the_tool_is_held_to(self) -> None:
        assert (
            SKILL_PROPOSAL_READ_MANIFEST.parameters[0].schema
            == SkillProposalReadInput.model_json_schema()
        )
        bound = get_lia_skill_proposals_tool.tool_call_schema.model_json_schema()
        assert set(bound["properties"]) == {"query"}
        assert SKILL_PROPOSAL_READ_MANIFEST.mutation_policy == "read"
        assert not SKILL_PROPOSAL_READ_MANIFEST.initiative_eligible

    def test_the_manifest_publishes_the_projection_s_own_fields(self) -> None:
        assert {output.path for output in SKILL_PROPOSAL_READ_MANIFEST.outputs} == set(
            SkillProposalReadProjection.model_fields
        )


class TestTheTool:
    @staticmethod
    @asynccontextmanager
    async def _database() -> AsyncIterator[MagicMock]:
        yield MagicMock(spec=AsyncSession)

    async def _call(self, monkeypatch: pytest.MonkeyPatch, read: AsyncMock) -> Any:
        monkeypatch.setattr(application_skill_tools, "get_db_context", self._database)
        monkeypatch.setattr(application_skill_tools, "read_skill_proposals", read)
        # A real turn publishes its consultation register; a gated read files into it.
        with installed_runtime_context(user_id=OWNER), treatment_collector(run_id="proposals"):
            return await get_lia_skill_proposals_tool.coroutine(
                query=SkillProposalReadInput(),
                runtime=make_tool_runtime(user_id=OWNER, store=InMemoryStore()),
            )

    async def test_the_reading_reaches_the_run_as_data_for_the_account_of_the_turn(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reading = SkillProposalReadProjection(
            observed_at=datetime(2026, 12, 24, 12, 0, tzinfo=UTC),
            items=(),
            total=0,
            next_offset=None,
        )
        read = AsyncMock(return_value=reading)

        output = await self._call(monkeypatch, read)

        assert output.success is True
        assert output.structured_data == reading.model_dump(mode="json")
        assert read.await_args.args[1] == OWNER, "the account is the turn's, never an argument"

    @pytest.mark.parametrize(
        ("failure", "code"),
        [
            (CommandRejected("DEPENDENCY_ERROR"), "DEPENDENCY_ERROR"),
            (
                AuthorizationError(detail={"error_code": "CAPABILITY_DISABLED"}),
                "CAPABILITY_DISABLED",
            ),
            (AuthorizationError(detail={"error_code": "FORBIDDEN"}), "FORBIDDEN"),
            (OperationalError("SELECT 1", {}, Exception("down")), "DEPENDENCY_ERROR"),
            (
                ValueError("Skill proposals projection too large; request a smaller page"),
                "INVALID_INPUT",
            ),
        ],
        ids=["cache-down", "switched-off", "account", "database", "too-large"],
    )
    async def test_a_refusal_reaches_the_run_under_its_code(
        self, monkeypatch: pytest.MonkeyPatch, failure: Exception, code: str
    ) -> None:
        output = await self._call(monkeypatch, AsyncMock(side_effect=failure))

        assert output.success is False
        assert output.error_code == code
