"""One session of a lived-in account, from its claim to its end (spec 2026-12-22, « The session »).

Everything is production code on a real server — the claim, the wake packet, the loop (the
native graph), the gestures, the notebook, the mark of what was read, the ledger, the
decision and the release —, but for two doubles: the model, which plays a script, and the
door's turns, proven where the door is (``test_door_flow.py``).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from langchain_core.messages import AIMessage
from prometheus_client import REGISTRY
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from src.core.config import settings
from src.core.constants import RESIDENT_MIND_LLM_TYPE
from src.core.conversation_selection import ConversationSelection
from src.core.security.utils import decrypt_data
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.agents.api.resident_mind import think
from src.domains.agents.api.resident_reading import arrivals, read_discussion
from src.domains.agents.effects.models import AgentDecision, DecisionOutcome
from src.domains.agents.tools import react_runner
from src.domains.chat.models import MessageTokenSummary, TokenUsageLog, UserStatistics
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.resident import session as module
from src.domains.resident.models import Resident, ResidentSession
from src.domains.resident.notebook import Notebook
from src.domains.resident.repository import Claimed, ResidentRepository
from src.domains.resident.session import run_session
from src.domains.resident.vocabulary import SessionEnd, WakeTrigger
from src.domains.usage_limits.schemas import UsageLimitStatus
from src.domains.usage_limits.service import UsageLimitCheckResult, UsageLimitService
from src.domains.users.models import User
from src.infrastructure.database import session as database
from src.infrastructure.resident.assistant_gateway import (
    ResidentTurn,
    TurnOutcome,
    TurnReading,
    WaitingCard,
)
from tests.helpers.committed_users import commit_owner
from tests.helpers.resident_door import door_installed
from tests.helpers.resident_mind import call, calls, script, words
from tests.helpers.scripted_model import ScriptedChatModel

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


class _Door:
    """LIA's turns, scripted; what the resident reads of its discussions is the real reading."""

    arrivals = staticmethod(arrivals)
    read = staticmethod(read_discussion)
    think = staticmethod(think)

    def __init__(self) -> None:
        self.spoken: list[ResidentTurn] = []
        self.outcome = TurnReading(TurnOutcome.ANSWERED, text="D'accord.", run_id="r", ran=True)
        self.during: Callable[[], Awaitable[None]] | None = None
        self.waiting_fails_with: Exception | None = None

    async def speak(self, turn: ResidentTurn) -> TurnReading:
        self.spoken.append(turn)
        if self.during is not None:
            await self.during()
        return self.outcome

    async def waiting(self, _: UUID) -> tuple[WaitingCard, ...]:
        if self.waiting_fails_with is not None:
            raise self.waiting_fails_with
        return ()


@dataclass
class _Life:
    """One lived-in account, and what surrounds its sessions."""

    engine: AsyncEngine
    user_id: UUID
    door: _Door
    patch: pytest.MonkeyPatch
    #: How many model calls the ceilings allow; None: any number.
    calls_allowed: int | None = None
    model: ScriptedChatModel = field(default_factory=lambda: script())

    async def verdict(self, _: object) -> UsageLimitCheckResult:
        if self.calls_allowed is not None and len(self.model.sent) >= self.calls_allowed:
            return UsageLimitCheckResult(False, UsageLimitStatus.BLOCKED_LIMIT, "limit", "cost")
        return UsageLimitCheckResult(True, UsageLimitStatus.OK, None, None)

    async def claim(self) -> Claimed:
        async with AsyncSession(self.engine, expire_on_commit=False) as db:
            await db.execute(
                update(Resident)
                .where(Resident.user_id == self.user_id)
                .values(next_wake_at=datetime.now(UTC) - timedelta(seconds=1))
            )
            (claim,) = await ResidentRepository(db).claim_due(datetime.now(UTC), WORKER_BOOT_ID, 1)
            await db.commit()
            return claim

    def plays(self, *replies: AIMessage | Exception) -> None:
        self.model = script(*replies, llm_type=RESIDENT_MIND_LLM_TYPE)
        self.patch.setattr(react_runner, "get_llm", lambda _: self.model)

    async def live(self, *replies: AIMessage | Exception) -> SessionEnd:
        self.plays(*replies)
        return await run_session(await self.claim())

    async def row(self) -> Resident:
        async with AsyncSession(self.engine, expire_on_commit=False) as db:
            row = await ResidentRepository(db).get(self.user_id)
            assert row is not None
            return row

    async def last_session(self) -> ResidentSession:
        async with AsyncSession(self.engine, expire_on_commit=False) as db:
            found = await db.scalar(
                select(ResidentSession)
                .where(ResidentSession.user_id == self.user_id)
                .order_by(ResidentSession.started_at.desc())
                .limit(1)
            )
            assert found is not None
            return found

    async def notes(self) -> list[str]:
        async with AsyncSession(self.engine) as db:
            return await Notebook(db, self.user_id).notes()

    async def arrives(self, text: str, *, ago: timedelta = timedelta(minutes=1)) -> datetime:
        written = datetime.now(UTC) - ago
        async with AsyncSession(self.engine, expire_on_commit=False) as db:
            main = await ConversationCatalogueService(db).resolve_target(
                self.user_id, ConversationSelection(), create_primary=True
            )
            assert main is not None
            db.add(
                ConversationMessage(
                    conversation_id=main.id, role="assistant", content=text, created_at=written
                )
            )
            await db.commit()
        return written

    async def writes(self, **fields: Any) -> None:
        async with AsyncSession(self.engine) as db:
            await db.execute(
                update(Resident).where(Resident.user_id == self.user_id).values(**fields)
            )
            await db.commit()

    @property
    def opening(self) -> str:
        """What the last session read first."""
        return self.model.sent[0][1].text


@pytest_asyncio.fixture
async def life(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[_Life]:
    monkeypatch.setattr(
        database, "AsyncSessionLocal", async_sessionmaker(async_engine, expire_on_commit=False)
    )
    monkeypatch.setattr(settings, "resident_enabled", True)
    monkeypatch.setattr(settings, "resident_min_rest_seconds", 60)
    monkeypatch.setattr(settings, "resident_max_rest_seconds", 3600)
    monkeypatch.setattr(settings, "resident_max_steps_per_session", 4)
    user_id = await commit_owner(async_engine, committed_user_ids, full_name="Camille Martin")
    async with AsyncSession(async_engine) as db:
        await db.execute(update(User).where(User.id == user_id).values(language="de"))
        row = await ResidentRepository(db).ensure(
            user_id, now=datetime.now(UTC) - timedelta(hours=1)
        )
        row.enabled = True
        await db.commit()
    around = _Life(async_engine, user_id, _Door(), monkeypatch)
    monkeypatch.setattr(UsageLimitService, "check_user_allowed", staticmethod(around.verdict))
    try:
        with door_installed(around.door):
            yield around
    finally:
        # The ledger outlives an account by design: a test takes its own rows back.
        async with AsyncSession(async_engine) as db:
            for table in (TokenUsageLog, MessageTokenSummary):
                await db.execute(delete(table).where(table.user_id == user_id))
            await db.commit()


class TestHowASessionEnds:
    async def test_a_session_that_rests_ends_rested_and_keeps_the_line(self, life: _Life) -> None:
        before = datetime.now(UTC)

        ending = await life.live(call("rest", seconds=120, line="voir la suite"))

        row, session = await life.row(), await life.last_session()
        assert ending is SessionEnd.RESTED
        assert (row.last_ending, row.rest_asked_seconds) == (SessionEnd.RESTED, 120)
        assert decrypt_data(row.rest_line_encrypted or "") == "voir la suite"
        assert row.last_ended_at is not None and row.last_ended_at >= before
        assert row.next_wake_at == row.last_ended_at + timedelta(seconds=120)
        assert (row.claim_token, row.worker_boot_id) == (None, None)
        assert (session.ending, session.ended_at) == (SessionEnd.RESTED, row.last_ended_at)
        assert (session.steps, session.turns, session.cards) == (1, 0, 0)
        # It ended on its rest: no further reply was asked for.
        assert len(life.model.sent) == 1

    async def test_its_line_is_what_it_reads_at_the_next_wake(self, life: _Life) -> None:
        await life.live(call("rest", seconds=120, line="voir la suite"))

        await life.live(call("rest", seconds=60))

        assert "What you left yourself for this wake: voir la suite" in life.opening
        assert "you rested" in life.opening

    async def test_the_step_cap_ends_the_session_and_says_so_next_time(self, life: _Life) -> None:
        ending = await life.live(*(call("write_note", text=f"note {n}") for n in range(4)))

        row, session = await life.row(), await life.last_session()
        assert ending is SessionEnd.STEP_CAP and row.last_ending is SessionEnd.STEP_CAP
        assert await life.notes() == ["note 0", "note 1", "note 2", "note 3"]
        assert row.last_ended_at is not None and session.steps == 4
        assert row.next_wake_at == row.last_ended_at + timedelta(seconds=60)
        await life.live(call("rest", seconds=60))
        assert "it reached its bound" in life.opening

    async def test_a_ceiling_between_two_steps_stops_without_another_call(
        self, life: _Life
    ) -> None:
        life.calls_allowed = 1

        ending = await life.live(call("say", text="a"), call("say", text="b"))

        assert ending is SessionEnd.QUOTA_BLOCKED
        assert len(life.model.sent) == 1 and len(life.door.spoken) == 1
        # Nothing of the model's: a ceiling lengthens no rest.
        assert (await life.row()).failures_in_a_row == 0

    @pytest.mark.parametrize(
        ("reply", "ending"),
        [
            (words("Je réfléchis."), SessionEnd.NO_GESTURE),
            (calls(("say", {"text": "a"}), stop_reason="refusal"), SessionEnd.REFUSED),
            (calls(("say", {"text": "a"}), finish_reason="length"), SessionEnd.TRUNCATED),
            (TimeoutError("the provider's words"), SessionEnd.FAILED),
        ],
        ids=["no gesture", "declined", "cut", "failed"],
    )
    async def test_what_its_model_did_not_carry_through_lengthens_the_next_rest(
        self, life: _Life, reply: AIMessage | Exception, ending: SessionEnd
    ) -> None:
        assert await life.live(reply) is ending

        row = await life.row()
        assert row.last_ending is ending and row.last_ended_at is not None
        assert (row.failures_in_a_row, life.door.spoken) == (1, [])
        assert row.next_wake_at == row.last_ended_at + timedelta(seconds=120)

    async def test_a_session_that_could_not_read_its_wake_is_closed_failed(
        self, life: _Life
    ) -> None:
        life.door.waiting_fails_with = RuntimeError("a defect of the door")

        assert await life.live() is SessionEnd.FAILED

        row = await life.row()
        assert (row.claim_token, row.last_ending) == (None, SessionEnd.FAILED)
        assert life.model.sent == []

    async def test_a_cancelled_session_closes_its_claim_abandoned(self, life: _Life) -> None:
        hangs = asyncio.Event()

        async def forever() -> None:
            hangs.set()
            await asyncio.Event().wait()

        life.door.during = forever
        life.plays(call("say", text="a"))
        task = asyncio.create_task(run_session(await life.claim()))
        await asyncio.wait_for(hangs.wait(), timeout=20)
        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task

        row, session = await life.row(), await life.last_session()
        assert session.ending is SessionEnd.ABANDONED and session.steps == 1
        assert (row.claim_token, row.last_ending) == (None, SessionEnd.ABANDONED)
        # The worker went away: that says nothing of the model.
        assert row.failures_in_a_row == 0

    async def test_a_cancellation_during_its_close_does_not_cut_the_release(
        self, life: _Life, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        release = ResidentRepository.release
        closing, may_end = asyncio.Event(), asyncio.Event()

        async def slow(repository: ResidentRepository, *given: Any, **named: Any) -> bool:
            closing.set()
            await may_end.wait()
            return await release(repository, *given, **named)

        monkeypatch.setattr(ResidentRepository, "release", slow)
        life.plays(call("rest", seconds=120))
        task = asyncio.create_task(run_session(await life.claim()))
        await asyncio.wait_for(closing.wait(), timeout=20)
        task.cancel()
        # The cancellation reaches the session before the release may end.
        await asyncio.sleep(0.05)
        may_end.set()

        with pytest.raises(asyncio.CancelledError):
            await task

        row = await life.row()
        assert (row.claim_token, row.last_ending) == (None, SessionEnd.RESTED)


class TestItMayNoLongerGoOn:
    @pytest.mark.parametrize(
        "change",
        [{"paused_at": datetime(2026, 1, 1, tzinfo=UTC)}, {"enabled": False}],
        ids=["paused", "switched off"],
    )
    async def test_an_account_stopped_mid_session_is_asked_nothing_more(
        self, life: _Life, change: dict[str, Any]
    ) -> None:
        async def stop() -> None:
            await life.writes(**change)

        life.door.during = stop

        assert await life.live(call("say", text="a")) is SessionEnd.STOPPED

        row = await life.row()
        assert (row.claim_token, row.last_ending) == (None, SessionEnd.STOPPED)
        assert row.failures_in_a_row == 0

    async def test_an_account_made_an_administrators_mid_session_is_asked_nothing_more(
        self, life: _Life
    ) -> None:
        async def promote() -> None:
            async with AsyncSession(life.engine) as db:
                await db.execute(
                    update(User).where(User.id == life.user_id).values(is_superuser=True)
                )
                await db.commit()

        life.door.during = promote

        assert await life.live(call("say", text="a")) is SessionEnd.STOPPED

    async def test_a_capability_closed_mid_session_ends_it(
        self, life: _Life, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        opened = iter([True, False])

        async def switch(_: object) -> bool:
            return next(opened)

        monkeypatch.setattr(module, "is_capability_enabled", switch)

        assert await life.live(call("say", text="a")) is SessionEnd.STOPPED

    async def test_a_session_whose_claim_was_taken_away_writes_nothing_more(
        self, life: _Life
    ) -> None:
        """Freed by whoever read this worker dead: the account may already be another's."""
        taken = uuid4()

        async def take_over() -> None:
            await life.writes(claim_token=taken)

        life.door.during = take_over

        assert await life.live(call("say", text="a")) is SessionEnd.STOPPED

        row = await life.row()
        assert (row.claim_token, row.last_ending) == (taken, None)

    async def test_an_account_removed_mid_claim_ends_quietly(self, life: _Life) -> None:
        life.plays()
        claim = await life.claim()
        async with AsyncSession(life.engine) as db:
            await db.execute(delete(Resident).where(Resident.user_id == life.user_id))
            await db.commit()

        assert await run_session(claim) is SessionEnd.STOPPED


class TestWhatItSays:
    async def test_a_busy_account_is_told_and_nothing_is_replayed(self, life: _Life) -> None:
        """Review Focus 2: somebody types in its chat during the session."""
        life.door.outcome = TurnReading(TurnOutcome.BUSY)

        ending = await life.live(call("say", text="a"), call("rest", seconds=60))

        assert ending is SessionEnd.RESTED and len(life.door.spoken) == 1
        assert "running something else" in life.model.sent[1][-1].text
        assert (await life.last_session()).turns == 0

    async def test_its_turns_carry_the_session_and_are_counted(self, life: _Life) -> None:
        await life.live(call("say", text="a"), call("say", text="b"), call("rest", seconds=60))

        session = await life.last_session()
        assert {turn.session_id for turn in life.door.spoken} == {session.id}
        assert (session.steps, session.turns) == (3, 2)

    async def test_what_the_application_names_for_it_is_in_the_accounts_language(
        self, life: _Life
    ) -> None:
        await life.live(call("say", text="Hallo", discussion="new:"), call("rest", seconds=60))

        opened = life.door.spoken[0].discussion
        assert opened is not None
        async with AsyncSession(life.engine) as db:
            title = await db.scalar(
                select(Conversation.title).where(Conversation.id == opened.conversation_id)
            )
        assert title == "Neue Unterhaltung"


class TestWhatItRead:
    async def test_what_it_read_is_not_told_again(self, life: _Life) -> None:
        written = await life.arrives("Rappel : arroser")

        await life.live(call("rest", seconds=60))

        assert "Rappel : arroser" in life.opening
        assert (await life.row()).last_read_at == written
        await life.live(call("rest", seconds=60))
        assert "Nothing arrived since your last reading." in life.opening

    async def test_what_a_failed_first_call_never_read_is_told_again(self, life: _Life) -> None:
        await life.arrives("Rappel : arroser")
        before = (await life.row()).last_read_at

        await life.live(TimeoutError("x"))

        assert (await life.row()).last_read_at == before
        await life.live(call("rest", seconds=60))
        assert "Rappel : arroser" in life.opening

    async def test_what_its_provider_declined_to_answer_is_not_told_for_ever(
        self, life: _Life
    ) -> None:
        """Told again, what made the provider decline would make every wake end the same way."""
        written = await life.arrives("un message que le fournisseur refuse")

        await life.live(words("", stop_reason="refusal"))

        assert (await life.row()).last_read_at == written

    async def test_what_it_read_is_marked_as_soon_as_a_first_reply_came_back(
        self, life: _Life
    ) -> None:
        """A worker that stops mid-session must not tell the same arrivals twice."""
        written = await life.arrives("Rappel : arroser")
        seen: list[datetime] = []

        async def look() -> None:
            seen.append((await life.row()).last_read_at)

        life.door.during = look

        await life.live(call("say", text="a"), call("say", text="b"), call("rest", seconds=60))

        assert seen[1] == written

    async def test_what_arrives_during_a_session_is_read_at_the_next_wake(
        self, life: _Life
    ) -> None:
        """Review Focus 1: the reminder that rang mid-session."""

        async def rings() -> None:
            await life.arrives("Rappel : sortir", ago=timedelta(0))

        life.door.during = rings
        await life.live(call("say", text="a"), call("rest", seconds=60))
        life.door.during = None

        await life.live(call("rest", seconds=60))

        assert "Rappel : sortir" in life.opening


class TestItsAccount:
    async def test_its_own_calls_are_the_accounts_under_their_slot_and_count_no_message(
        self, life: _Life
    ) -> None:
        await life.live(call("say", text="a"), call("rest", seconds=60))

        session = await life.last_session()
        async with AsyncSession(life.engine) as db:
            logged = (
                await db.execute(
                    select(TokenUsageLog.llm_type, TokenUsageLog.prompt_tokens).where(
                        TokenUsageLog.user_id == life.user_id,
                        TokenUsageLog.run_id == session.run_id,
                    )
                )
            ).all()
            statistics = await db.scalar(
                select(UserStatistics).where(UserStatistics.user_id == life.user_id)
            )
        assert [llm_type for llm_type, _ in logged] == [RESIDENT_MIND_LLM_TYPE] * 2
        assert sum(tokens for _, tokens in logged) == 200
        assert statistics is not None and statistics.total_prompt_tokens == 200
        assert statistics.total_messages == 0

    async def test_what_a_call_cost_is_written_before_the_next_one(self, life: _Life) -> None:
        """The ceilings read the session's own spend, and a worker that dies loses no bill."""
        seen: list[int] = []

        async def look() -> None:
            async with AsyncSession(life.engine) as db:
                seen.append(
                    await db.scalar(
                        select(func.count())
                        .select_from(TokenUsageLog)
                        .where(TokenUsageLog.user_id == life.user_id)
                    )
                    or 0
                )

        life.door.during = look

        await life.live(call("say", text="a"), call("say", text="b"), call("rest", seconds=60))

        assert seen == [0, 1]

    async def test_a_session_files_one_decision_of_the_account(self, life: _Life) -> None:
        await life.live(call("say", text="a"), call("rest", seconds=60))

        session = await life.last_session()
        async with AsyncSession(life.engine, expire_on_commit=False) as db:
            (decision,) = (
                await db.scalars(select(AgentDecision).where(AgentDecision.user_id == life.user_id))
            ).all()
        assert (decision.run_id, decision.source) == (session.run_id, "user")
        assert (decision.route, decision.outcome) == ("resident_session", DecisionOutcome.ANSWERED)

    async def test_the_reason_of_the_wake_is_said(self, life: _Life) -> None:
        await life.writes(wake_trigger=WakeTrigger.MANUAL)

        await life.live(call("rest", seconds=60))

        assert "An administrator woke you." in life.opening
        assert (await life.last_session()).trigger is WakeTrigger.MANUAL


def _ended(trigger: str, end: str) -> float:
    labels = {"trigger": trigger, "end": end}
    return REGISTRY.get_sample_value("resident_sessions_total", labels) or 0.0


def _lasted() -> float:
    return REGISTRY.get_sample_value("resident_session_duration_seconds_count") or 0.0


class TestItIsMeasured:
    async def test_a_session_is_counted_once_by_its_wake_and_its_end(self, life: _Life) -> None:
        before = _ended("clock", "rested"), _lasted()

        await life.live(call("say", text="a"), call("rest", seconds=60))

        assert (_ended("clock", "rested"), _lasted()) == (before[0] + 1, before[1] + 1)

    async def test_a_session_whose_end_could_not_be_written_is_counted_all_the_same(
        self, life: _Life, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """It ended, whatever the database could be told: its claim is freed by the sweep."""

        async def gone(*_: Any, **__: Any) -> bool:
            raise ConnectionError("the database is gone")

        monkeypatch.setattr(ResidentRepository, "release", gone)
        await life.writes(wake_trigger=WakeTrigger.ARRIVAL)
        before = _ended("arrival", "failed")

        assert await life.live(TimeoutError("the provider's words")) is SessionEnd.FAILED

        assert _ended("arrival", "failed") == before + 1
