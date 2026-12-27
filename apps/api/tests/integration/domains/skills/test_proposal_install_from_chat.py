"""A skill proposed in the chat, listed then installed on a confirmation (ADR-327, 2026-12-24).

Where no card is drawn the person asks the assistant to install what it
proposed. This is the whole journey on the real things: the proposal kept in
Redis by the real script, the two tools the assistant calls, the confirmed
command through the effect gate, the real import pipeline on PostgreSQL and on
disk — and the effect register read back, where one executed install is one
row.

The unit tests (``tests/unit/domains/agents/application/test_skill_proposal_*``)
pin each rule on doubles; only this file lets the real collaborators answer.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from langgraph.store.memory import InMemoryStore
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.conversation_target import ConversationRef
from src.domains.agents.application import skill_proposal_install
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.draft_execution import execute_application_action_draft
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.effects import out_of_turn_effects
from src.domains.agents.effects.models import AgentEffect
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.agents.services import draft_executor
from src.domains.agents.tools import application_skill_tools
from src.domains.shared import action_sink
from src.domains.skills import proposal_service
from src.domains.skills.import_commit import SkillImportCompletionUnknown, commit_skill_import
from src.domains.skills.import_service import SkillImportService
from src.domains.skills.models import Skill
from src.domains.skills.proposal_errors import ProposalRefusal
from src.domains.skills.proposals import package_fingerprint, proposal_key
from src.domains.users.models import User
from src.infrastructure.streaming import run_admission, runtime_redis
from tests.fixtures.conversation_executions import redis_client as redis_client
from tests.helpers.runtime_context import make_tool_runtime
from tests.integration.application_runtime_context import installed_runtime_context
from tests.integration.domains.skills.test_proposal_install_db import (
    _manifest,
    _propose,
    _sibling_discussion,
)
from tests.integration.domains.skills.test_proposal_install_db import (
    skill_dirs as skill_dirs,
)
from tests.integration.domains.skills.test_proposal_install_db import (
    target as target,
)

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("agent_registry")]

THREAD = "skill-proposal-flow"
APPLICATION_EXECUTOR = "draft:application_action"
BUTTON_ACT = "skill_proposal_install"


@pytest.fixture()
async def db(
    async_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
    redis_client: Redis,
    skill_dirs: Path,
    committed_user_ids: list[uuid.UUID],
) -> AsyncIterator[AsyncSession]:
    """Every collaborator opens a real session of its own, as in production.

    The test reads the outcome on another session: only what was committed is seen.
    """

    @asynccontextmanager
    async def context() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as session:
            yield session
            await session.commit()

    monkeypatch.setattr(proposal_service, "get_db_context", context)
    monkeypatch.setattr(run_admission, "get_db_context", context)
    monkeypatch.setattr(runtime_redis, "get_db_context", context)
    monkeypatch.setattr(application_skill_tools, "get_db_context", context)
    for module in ("command_service", "draft_execution"):
        monkeypatch.setattr(f"src.domains.agents.application.{module}.get_db_context", context)
    monkeypatch.setattr("src.infrastructure.database.session.get_db_context", context)
    monkeypatch.setattr(proposal_service, "get_redis_cache", AsyncMock(return_value=redis_client))
    # The register's own recorder, whatever an earlier test left in the seam: a
    # row the door filed for itself must be seen here.
    monkeypatch.setattr(action_sink, "_recorder", out_of_turn_effects.USER_ACTION_RECORDER)
    monkeypatch.setattr(settings, "application_tools_enabled", True)
    monkeypatch.setattr(settings, "skills_enabled", True)
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        yield session


def _runtime(actor: uuid.UUID, queue: asyncio.Queue[Any]) -> Any:
    return make_tool_runtime(user_id=actor, store=InMemoryStore(), side_channel_queue=queue)


async def _listed(actor: uuid.UUID, queue: asyncio.Queue[Any]) -> dict[str, Any]:
    """What the assistant reads when asked what is waiting."""
    with treatment_collector(run_id=THREAD) as consulted:
        output = await application_skill_tools.get_lia_skill_proposals_tool.coroutine(
            query={}, runtime=_runtime(actor, queue)
        )
    assert output.success, output.model_dump()
    assert [(row.tool_name, row.outcome) for row in consulted] == [
        ("get_lia_skill_proposals_tool", "ok")
    ]
    return dict(output.structured_data)


async def _asked(
    actor: uuid.UUID, proposal_id: str, queue: asyncio.Queue[Any]
) -> tuple[str, ApplicationActionDraftContent]:
    """The confirmation the assistant prepares: its draft id and what it seals."""
    output = await application_skill_tools.install_lia_skill_proposal_tool.coroutine(
        request={"proposal_id": proposal_id}, runtime=_runtime(actor, queue)
    )
    assert output.success and output.metadata["requires_confirmation"], output.model_dump()
    item = next(iter(output.registry_updates.values()))
    return item.id, ApplicationActionDraftContent.model_validate(item.payload["content"])


async def _confirmed(draft_id: str, draft: ApplicationActionDraftContent) -> Any:
    """The person's « yes »: the confirmed draft through the gated executor."""
    with patch.dict(draft_executor.EXECUTOR_REGISTRY):
        draft_executor.register_executor("application_action", execute_application_action_draft)
        return await draft_executor._execute_confirmed_draft(
            {
                "draft_id": draft_id,
                "draft_type": "application_action",
                "draft_content": draft.model_dump(mode="json"),
            },
            {"configurable": {"thread_id": THREAD}},
            THREAD,
            "fr",
        )


async def _skills(db: AsyncSession, owner: uuid.UUID) -> list[tuple[str, str | None]]:
    await db.rollback()
    rows = await db.execute(select(Skill.name, Skill.provenance).where(Skill.owner_id == owner))
    return [(name, provenance) for name, provenance in rows]


async def _effects(db: AsyncSession, owner: uuid.UUID) -> list[tuple[str, str]]:
    """Every row of the effect register for the account: what acted, and how it ended."""
    await db.rollback()
    rows = await db.execute(
        select(AgentEffect.tool_name, AgentEffect.status)
        .where(AgentEffect.user_id == owner)
        .order_by(AgentEffect.claimed_at, AgentEffect.id)
    )
    return [(tool, getattr(status, "value", status)) for tool, status in rows]


def _changes(queue: asyncio.Queue[Any]) -> list[dict[str, Any]]:
    seen = []
    while not queue.empty():
        event = queue.get_nowait()
        if event.type == "application_state_changed":
            seen.append(event.metadata["change"])
    return seen


async def test_a_proposal_listed_then_confirmed_in_the_chat_is_installed_with_one_effect_row(
    db: AsyncSession, skill_dirs: Path, redis_client: Redis, target: ConversationRef
) -> None:
    me = target.owner_id
    files = {"SKILL.md": _manifest("Do the thing."), "references/notes.md": "# notes\n"}
    proposal, _ = await _propose(target, files, redis=redis_client)
    queue: asyncio.Queue[Any] = asyncio.Queue()

    with installed_runtime_context(user_id=me, deps=object(), side_channel_queue=queue):
        reading = await _listed(me, queue)
        (item,) = reading["items"]
        assert item["proposal_id"] == proposal.id and item["name"] == "chat-made"
        assert [file["path"] for file in item["files"]] == ["SKILL.md", "references/notes.md"]
        assert "Do the thing." not in str(reading), "no file's text is read"

        draft_id, draft = await _asked(me, item["proposal_id"], queue)
        assert await _skills(db, me) == [], "a confirmation asked installs nothing"
        assert await _effects(db, me) == [], "nothing acted before the person said yes"

        result = await _confirmed(draft_id, draft)

    assert result.success and result.result_data["committed"], result.result_data
    assert not result.result_data.get("no_op")
    assert await _skills(db, me) == [("chat-made", "authored")]
    folder = skill_dirs / "users" / str(me) / "chat-made"
    assert (folder / "references" / "notes.md").read_text(encoding="utf-8") == "# notes\n"
    # ONE executed install, ONE row: the confirmed command's own claim, closed
    # from the install's explicit result — and no act filed beside it by the door.
    assert await _effects(db, me) == [(APPLICATION_EXECUTOR, "succeeded")]
    (change,) = _changes(queue)
    assert change["resources"] == ["skills"]
    assert change["changed_fields"] == ["skill_proposal_install"]
    with installed_runtime_context(user_id=me, deps=object(), side_channel_queue=queue):
        assert (await _listed(me, queue))["total"] == 0, "installed, it no longer waits"


async def test_the_button_then_the_chat_install_once(
    db: AsyncSession, skill_dirs: Path, redis_client: Redis, target: ConversationRef
) -> None:
    """The card's click in the application, then the confirmation given elsewhere."""
    me = target.owner_id
    proposal, _ = await _propose(target, {"SKILL.md": _manifest("v1")}, redis=redis_client)
    queue: asyncio.Queue[Any] = asyncio.Queue()

    with installed_runtime_context(user_id=me, deps=object(), side_channel_queue=queue):
        draft_id, draft = await _asked(me, proposal.id, queue)
        async with AsyncSession(db.bind, expire_on_commit=False) as click:
            await proposal_service.install(click, me, proposal.id)

        result = await _confirmed(draft_id, draft)

    assert result.success and result.result_data["committed"], result.result_data
    assert result.result_data["no_op"] is True, "already installed is said, nothing replayed"
    assert await _skills(db, me) == [("chat-made", "authored")]
    # The click's own act, then the confirmed command that found the work done.
    assert await _effects(db, me) == [
        (BUTTON_ACT, "succeeded"),
        (APPLICATION_EXECUTOR, "succeeded"),
    ]
    assert _changes(queue) == [], "nothing changed by this confirmation"


async def test_a_proposal_gone_before_the_confirmation_installs_nothing(
    db: AsyncSession, skill_dirs: Path, redis_client: Redis, target: ConversationRef
) -> None:
    me = target.owner_id
    proposal, _ = await _propose(target, {"SKILL.md": _manifest("v1")}, redis=redis_client)
    queue: asyncio.Queue[Any] = asyncio.Queue()

    with installed_runtime_context(user_id=me, deps=object(), side_channel_queue=queue):
        draft_id, draft = await _asked(me, proposal.id, queue)
        # Its lifetime ends between the card and the answer.
        await redis_client.delete(proposal_key(str(me), proposal.id))

        result = await _confirmed(draft_id, draft)

    assert not result.success
    assert result.result_data["error_code"] == "NOT_FOUND_OR_UNAUTHORIZED"
    assert not result.result_data["committed"]
    assert await _skills(db, me) == []
    assert not (skill_dirs / "users" / str(me) / "chat-made").exists()


async def test_a_newer_version_closes_the_confirmation_of_the_one_it_replaces(
    db: AsyncSession, skill_dirs: Path, redis_client: Redis, target: ConversationRef
) -> None:
    """Asked for another version while the first one's confirmation waits (2026-12-25).

    One version of a skill waits per discussion: the approval given to the first
    installs nothing — neither what it described nor what took its place.
    """
    me = target.owner_id
    first, _ = await _propose(target, {"SKILL.md": _manifest("v1")}, redis=redis_client)
    queue: asyncio.Queue[Any] = asyncio.Queue()
    with installed_runtime_context(user_id=me, deps=object(), side_channel_queue=queue):
        first_id, first_draft = await _asked(me, first.id, queue)
        second, _ = await _propose(target, {"SKILL.md": _manifest("v2")}, redis=redis_client)

        reading = await _listed(me, queue)
        assert [item["proposal_id"] for item in reading["items"]] == [second.id]
        assert reading["total"] == 1
        gone = await _confirmed(first_id, first_draft)
        assert not gone.success
        assert gone.result_data["error_code"] == "NOT_FOUND_OR_UNAUTHORIZED"
        assert await _skills(db, me) == []

        second_id, second_draft = await _asked(me, second.id, queue)
        assert (await _confirmed(second_id, second_draft)).success

    live = (skill_dirs / "users" / str(me) / "chat-made" / "SKILL.md").read_text(encoding="utf-8")
    assert "v2" in live
    assert await _skills(db, me) == [("chat-made", "authored")]


async def test_the_skill_it_replaces_changed_since_the_proposal(
    db: AsyncSession,
    async_engine: AsyncEngine,
    skill_dirs: Path,
    redis_client: Redis,
    target: ConversationRef,
) -> None:
    """Two discussions each hold a version; the second to be confirmed describes a past."""
    me = target.owner_id
    elsewhere = await _sibling_discussion(async_engine, target)
    first, _ = await _propose(target, {"SKILL.md": _manifest("v1")}, redis=redis_client)
    queue: asyncio.Queue[Any] = asyncio.Queue()
    with installed_runtime_context(user_id=me, deps=object(), side_channel_queue=queue):
        draft_id, draft = await _asked(me, first.id, queue)
        assert (await _confirmed(draft_id, draft)).success

        second, _ = await _propose(target, {"SKILL.md": _manifest("v2")}, redis=redis_client)
        third, _ = await _propose(elsewhere, {"SKILL.md": _manifest("v3")}, redis=redis_client)
        reading = await _listed(me, queue)
        assert [item["proposal_id"] for item in reading["items"]] == [third.id, second.id]
        assert all(item["replaces_installed"] for item in reading["items"])

        second_id, second_draft = await _asked(me, second.id, queue)
        third_id, third_draft = await _asked(me, third.id, queue)
        assert (await _confirmed(second_id, second_draft)).success
        stale = await _confirmed(third_id, third_draft)

    assert not stale.success and stale.result_data["error_code"] == "STALE_STATE"
    live = (skill_dirs / "users" / str(me) / "chat-made" / "SKILL.md").read_text(encoding="utf-8")
    assert "v2" in live, "the version the stale card never described stands"
    assert await _skills(db, me) == [("chat-made", "authored")]


class _ApprovalClock:
    """The command's clock: true for its first readings, a day later from then on."""

    def __init__(self, true_readings: int) -> None:
        self.left = true_readings

    def now(self, tz: Any = None) -> datetime:
        if self.left > 0:
            self.left -= 1
            return datetime.now(tz)
        return datetime.now(tz) + timedelta(days=1)


async def test_an_approval_that_runs_out_at_the_commit_gives_back_the_skill_it_was_replacing(
    db: AsyncSession,
    skill_dirs: Path,
    redis_client: Redis,
    target: ConversationRef,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The new files were swapped in, then the approval ran out before the commit.

    The version the person had is back byte for byte, nothing was registered, and the
    proposal waits again: asked and confirmed once more, it installs.
    """
    me = target.owner_id
    queue: asyncio.Queue[Any] = asyncio.Queue()
    folder = skill_dirs / "users" / str(me) / "chat-made"
    with installed_runtime_context(user_id=me, deps=object(), side_channel_queue=queue):
        first, _ = await _propose(
            target,
            {"SKILL.md": _manifest("v1"), "references/keep.md": "kept\n"},
            redis=redis_client,
        )
        first_id, first_draft = await _asked(me, first.id, queue)
        assert (await _confirmed(first_id, first_draft)).success
        before = {
            path.relative_to(folder).as_posix(): path.read_bytes()
            for path in sorted(folder.rglob("*"))
            if path.is_file()
        }

        second, _ = await _propose(target, {"SKILL.md": _manifest("v2")}, redis=redis_client)
        draft_id, draft = await _asked(me, second.id, queue)
        swapped: list[str] = []
        real_swap = SkillImportService._swap_in

        def swap(staged: Path, live: Path, parked: Path) -> None:
            real_swap(staged, live, parked)
            swapped.append((live / "SKILL.md").read_text(encoding="utf-8"))

        monkeypatch.setattr(SkillImportService, "_swap_in", staticmethod(swap))
        # Read when the confirmation arrives and before the swap; run out by the commit.
        monkeypatch.setattr(skill_proposal_install, "datetime", _ApprovalClock(true_readings=2))
        expired = await _confirmed(draft_id, draft)

        assert not expired.success and expired.result_data["error_code"] == "EXPIRED"
        assert not expired.result_data["committed"]
        assert len(swapped) == 1 and "v2" in swapped[0], "refused AFTER the new files were live"
        after = {
            path.relative_to(folder).as_posix(): path.read_bytes()
            for path in sorted(folder.rglob("*"))
            if path.is_file()
        }
        assert after == before, "the replaced version is back, byte for byte"
        assert await _skills(db, me) == [("chat-made", "authored")]
        waiting = [item["proposal_id"] for item in (await _listed(me, queue))["items"]]
        assert waiting == [second.id], "the proposal waits again"

        monkeypatch.setattr(skill_proposal_install, "datetime", datetime)
        again_id, again_draft = await _asked(me, second.id, queue)
        assert (await _confirmed(again_id, again_draft)).success

    assert "v2" in (folder / "SKILL.md").read_text(encoding="utf-8")
    assert not (folder / "references" / "keep.md").exists(), "the replacement drops it"
    assert await _effects(db, me) == [
        (APPLICATION_EXECUTOR, "succeeded"),
        (APPLICATION_EXECUTOR, "failed"),
        (APPLICATION_EXECUTOR, "succeeded"),
    ]


async def test_an_unknown_completion_is_said_and_never_replayed(
    db: AsyncSession,
    skill_dirs: Path,
    redis_client: Redis,
    target: ConversationRef,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    me = target.owner_id
    proposal, _ = await _propose(target, {"SKILL.md": _manifest("v1")}, redis=redis_client)
    queue: asyncio.Queue[Any] = asyncio.Queue()
    commits = 0

    async def lost_acknowledgement(session: AsyncSession) -> None:
        nonlocal commits
        commits += 1
        await commit_skill_import(session)
        raise SkillImportCompletionUnknown()

    monkeypatch.setattr(
        "src.domains.skills.import_service.commit_skill_import", lost_acknowledgement
    )
    with installed_runtime_context(user_id=me, deps=object(), side_channel_queue=queue):
        draft_id, draft = await _asked(me, proposal.id, queue)
        result = await _confirmed(draft_id, draft)

        assert not result.success
        assert result.result_data["error_code"] == "COMPLETION_UNKNOWN"
        # Asked again, the proposal is no longer one a confirmation may describe.
        again = await application_skill_tools.install_lia_skill_proposal_tool.coroutine(
            request={"proposal_id": proposal.id}, runtime=_runtime(me, queue)
        )

    assert not again.success and again.error_code == "COMPLETION_UNKNOWN"
    assert commits == 1, "the import was attempted once"
    assert await _effects(db, me) == [(APPLICATION_EXECUTOR, "failed")]


async def test_switched_off_between_the_card_and_the_confirmation_installs_nothing(
    db: AsyncSession,
    skill_dirs: Path,
    redis_client: Redis,
    target: ConversationRef,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    me = target.owner_id
    proposal, _ = await _propose(target, {"SKILL.md": _manifest("v1")}, redis=redis_client)
    queue: asyncio.Queue[Any] = asyncio.Queue()

    with installed_runtime_context(user_id=me, deps=object(), side_channel_queue=queue):
        draft_id, draft = await _asked(me, proposal.id, queue)
        monkeypatch.setattr(settings, "skills_chat_import_enabled", False)

        result = await _confirmed(draft_id, draft)
        refused = await application_skill_tools.get_lia_skill_proposals_tool.coroutine(
            query={}, runtime=_runtime(me, queue)
        )

    assert not result.success and result.result_data["error_code"] == "CAPABILITY_DISABLED"
    assert not refused.success and refused.error_code == "CAPABILITY_DISABLED"
    assert await _skills(db, me) == []


async def _account_row_is_free(engine: AsyncEngine, owner: uuid.UUID) -> bool:
    """Whether another connection locks the account's row at once: no open transaction holds it."""
    async with AsyncSession(engine) as probe:
        try:
            await probe.execute(
                select(User.id).where(User.id == owner).with_for_update(nowait=True)
            )
        except DBAPIError as blocked:
            if getattr(blocked.orig, "sqlstate", None) != "55P03":
                raise
            return False
        finally:
            await probe.rollback()
    return True


class _WatchedCache:
    """The cache as the door calls it, noting what the install's session still held at each call."""

    def __init__(
        self, cache: Redis, session: AsyncSession, engine: AsyncEngine, owner: uuid.UUID
    ) -> None:
        self._cache, self._session, self._engine, self._owner = cache, session, engine, owner
        self.commands: list[str] = []
        #: The calls made while the session had a transaction open.
        self.in_transaction: list[str] = []
        #: The calls made while a transaction held the account's row (read on the server).
        self.account_locked: list[str] = []

    def __getattr__(self, command: str) -> Any:
        send = getattr(self._cache, command)

        async def watched(*args: Any, **kwargs: Any) -> Any:
            self.commands.append(command)
            if self._session.in_transaction():
                self.in_transaction.append(command)
            if not await _account_row_is_free(self._engine, self._owner):
                self.account_locked.append(command)
            return await send(*args, **kwargs)

        return watched


@pytest.mark.parametrize(
    ("way_out", "ended", "left"),
    [
        ("installed", "installed", "installed"),
        ("refused before the swap", "EXPIRED", "pending"),
        ("refused before the commit", "EXPIRED", "pending"),
        ("refused by the import's checks", "skill_proposal_quota_reached", "pending"),
        ("commit never acknowledged", "skill_proposal_completion_unknown", "unknown"),
    ],
)
async def test_the_door_never_calls_the_cache_with_a_transaction_open(
    db: AsyncSession,
    async_engine: AsyncEngine,
    skill_dirs: Path,
    redis_client: Redis,
    target: ConversationRef,
    monkeypatch: pytest.MonkeyPatch,
    way_out: str,
    ended: str,
    left: str,
) -> None:
    """No transaction across a network call (ADR-304), on every way out of the door.

    The import reads the account's quota, then locks the account's row before it
    swaps the files in. Whatever happens next — the install, a last check that
    refuses, the import's own refusal, a commit nobody acknowledged — the door
    still owes the cache its calls (the attempt settled, the claim released): by
    then that transaction is over, or the account's row waits on Redis.
    """
    me = target.owner_id
    proposal, _ = await _propose(target, {"SKILL.md": _manifest("v1")}, redis=redis_client)
    # The approval is read twice: before the swap, then before the commit.
    refused_at = {"refused before the swap": 1, "refused before the commit": 2}.get(way_out)
    checks = 0

    async def approval_holds(session: AsyncSession) -> None:
        nonlocal checks
        checks += 1
        if checks == refused_at:
            raise CommandRejected("EXPIRED")

    if way_out == "refused by the import's checks":
        # The account may hold no skill at all by the time it installs: the
        # import's own checks refuse, whatever the instance's quota is.
        monkeypatch.setattr(settings, "skills_max_per_user", 0)
    if way_out == "commit never acknowledged":
        # The COMMIT never left: the transaction is as open as it was.
        monkeypatch.setattr(
            "src.domains.skills.import_service.commit_skill_import",
            AsyncMock(side_effect=SkillImportCompletionUnknown()),
        )

    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        cache = _WatchedCache(redis_client, session, async_engine, me)
        try:
            await proposal_service.install(
                session,
                me,
                proposal.id,
                redis=cache,
                approval=proposal_service.CommandApproval(
                    package=package_fingerprint(proposal.files),
                    still_holds=approval_holds,
                    after_commit=lambda skill: None,
                ),
            )
            outcome = "installed"
        except (CommandRejected, ProposalRefusal) as refused:
            outcome = refused.code

    assert outcome == ended
    # The door's last word to the cache is the release of its claim, on every way out.
    assert cache.commands[-1] == "eval" and len(cache.commands) >= 4
    assert cache.in_transaction == [], "the cache was called inside the import's transaction"
    assert cache.account_locked == [], "the account's row was locked while the cache was called"
    kept = await proposal_service.read(me, proposal.id, redis=redis_client)
    assert kept.status == left
    assert await _skills(db, me) == ([("chat-made", "authored")] if left == "installed" else [])
