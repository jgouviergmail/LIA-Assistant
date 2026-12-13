"""The transitions of an operations run, against REAL PostgreSQL (ADR-408).

A run is claimed before the host is asked, followed by one worker boot, and
closed from the host's verdict — by that follower, or by whoever takes the run
over once its follower is gone. Every transition is one conditional statement:
what is proven here is that a stale actor changes nothing (``async_session``:
outer transaction + SAVEPOINT, nothing persists).
"""

from __future__ import annotations

import json
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.conversation_target import ConversationOrigin
from src.core.security.utils import decrypt_data
from src.core.worker_identity import WORKER_BOOT_ID
from src.domains.conversations.models import Conversation
from src.domains.devops.models import DevOpsRun, DevOpsRunKind, DevOpsRunStatus
from src.domains.devops.repository import DevOpsRunRepository, RunSettlement
from src.domains.users.models import User
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration

_SESSION = UUID("6f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01")


async def _user(db: AsyncSession) -> User:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    return user


async def _recorded(db: AsyncSession, **overrides: object) -> tuple[UUID, UUID]:
    """A run just recorded by this boot: its id and its claim token."""
    user = await _user(db)
    run_id = uuid4()
    fields: dict[str, object] = {
        "run_id": run_id,
        "user_id": user.id,
        "origin": None,
        "server": "prod",
        "kind": DevOpsRunKind.INSPECT,
        "task": "Check that every container is healthy.",
        "session_id": _SESSION,
    }
    fields.update(overrides)
    token = await DevOpsRunRepository(db).record(**fields)  # type: ignore[arg-type]
    return run_id, token


async def _row(db: AsyncSession, run_id: UUID) -> DevOpsRun:
    db.expire_all()
    return (await db.execute(select(DevOpsRun).where(DevOpsRun.id == run_id))).scalar_one()


def _succeeded(**changes: object) -> RunSettlement:
    fields: dict[str, object] = {
        "status": DevOpsRunStatus.SUCCEEDED,
        "error_code": None,
        "session_id": _SESSION,
        "result": {"report": "All healthy.", "commands": [{"command": "docker ps"}], "denied": []},
        "commands_count": 1,
        "denied_count": 0,
        "duration_ms": 9000,
        "cli_version": "2.1.287",
        "model": "m",
    }
    fields.update(changes)
    return RunSettlement(**fields)  # type: ignore[arg-type]


class TestRecording:
    async def test_a_run_is_claimed_before_anything_is_asked_of_the_host(
        self, async_session: AsyncSession
    ) -> None:
        run_id, token = await _recorded(async_session)

        row = await _row(async_session, run_id)
        assert row.status == DevOpsRunStatus.STARTING
        assert (row.follower_boot_id, row.claim_token) == (WORKER_BOOT_ID, token)
        assert row.liveness_attested is False, "no liveness holder runs in this suite"
        assert row.ended_at is None and row.delivered_at is None
        assert decrypt_data(row.task_encrypted or "") == "Check that every container is healthy."
        assert "container" not in (row.task_encrypted or "")

    async def test_the_same_run_cannot_be_recorded_twice(self, async_session: AsyncSession) -> None:
        run_id, _ = await _recorded(async_session)

        with pytest.raises(IntegrityError):
            async with async_session.begin_nested():
                await _recorded(async_session, run_id=run_id)

    @pytest.mark.parametrize(("column", "value"), [("status", "paused"), ("kind", "deploy")])
    async def test_a_word_outside_the_vocabulary_is_refused_by_the_database(
        self, async_session: AsyncSession, column: str, value: str
    ) -> None:
        run_id, _ = await _recorded(async_session)

        with pytest.raises(IntegrityError):
            async with async_session.begin_nested():
                await async_session.execute(
                    text(f"UPDATE devops_runs SET {column} = :value WHERE id = :id"),
                    {"value": value, "id": run_id},
                )


class TestTheFollowersTransitions:
    async def test_the_host_confirmed_the_start(self, async_session: AsyncSession) -> None:
        run_id, token = await _recorded(async_session)

        assert await DevOpsRunRepository(async_session).mark_running(run_id, token) is True

        assert (await _row(async_session, run_id)).status == DevOpsRunStatus.RUNNING

    async def test_a_verdict_closes_the_run_and_its_content_is_encrypted(
        self, async_session: AsyncSession
    ) -> None:
        run_id, token = await _recorded(async_session)
        repository = DevOpsRunRepository(async_session)
        await repository.mark_running(run_id, token)

        assert await repository.settle(run_id, token, _succeeded()) is True

        row = await _row(async_session, run_id)
        assert (row.status, row.error_code) == (DevOpsRunStatus.SUCCEEDED, None)
        assert (row.commands_count, row.denied_count, row.duration_ms) == (1, 0, 9000)
        assert (row.cli_version, row.model) == ("2.1.287", "m")
        assert row.ended_at is not None
        assert (row.follower_boot_id, row.claim_token) == (None, None), "nothing left to follow"
        assert "healthy" not in (row.result_encrypted or "")
        assert json.loads(decrypt_data(row.result_encrypted or ""))["report"] == "All healthy."

    async def test_a_verdict_that_names_no_session_leaves_the_one_the_run_was_started_in(
        self, async_session: AsyncSession
    ) -> None:
        """A run cut at its wall clock wrote no last line: what it had found is still there
        to be resumed, under the session the run was recorded with."""
        other = UUID("7f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a02")
        repository = DevOpsRunRepository(async_session)
        cut, cut_token = await _recorded(async_session)
        named, named_token = await _recorded(async_session)

        await repository.settle(
            cut,
            cut_token,
            _succeeded(status=DevOpsRunStatus.FAILED, error_code="timeout", session_id=None),
        )
        await repository.settle(named, named_token, _succeeded(session_id=other))

        assert (await _row(async_session, cut)).session_id == _SESSION
        assert (await _row(async_session, named)).session_id == other

    async def test_a_run_is_closed_once(self, async_session: AsyncSession) -> None:
        run_id, token = await _recorded(async_session)
        repository = DevOpsRunRepository(async_session)
        await repository.settle(run_id, token, _succeeded())

        failed = _succeeded(status=DevOpsRunStatus.FAILED, error_code="timeout")
        assert await repository.settle(run_id, token, failed) is False

        assert (await _row(async_session, run_id)).status == DevOpsRunStatus.SUCCEEDED

    async def test_a_stale_follower_changes_nothing(self, async_session: AsyncSession) -> None:
        """Its token was replaced by whoever took the run over."""
        run_id, _ = await _recorded(async_session)
        repository = DevOpsRunRepository(async_session)
        stale = uuid4()

        assert await repository.mark_running(run_id, stale) is False
        assert await repository.settle(run_id, stale, _succeeded()) is False
        assert await repository.release(run_id, stale) is False

        row = await _row(async_session, run_id)
        assert row.status == DevOpsRunStatus.STARTING and row.follower_boot_id == WORKER_BOOT_ID


class TestHandingOver:
    async def test_a_follower_that_stops_waiting_releases_the_run(
        self, async_session: AsyncSession
    ) -> None:
        run_id, token = await _recorded(async_session)
        repository = DevOpsRunRepository(async_session)
        await repository.mark_running(run_id, token)

        assert await repository.release(run_id, token) is True

        row = await _row(async_session, run_id)
        assert row.status == DevOpsRunStatus.RUNNING, "the run itself goes on"
        assert (row.follower_boot_id, row.claim_token) == (None, None)

    async def test_a_released_run_is_taken_over_by_one_actor_only(
        self, async_session: AsyncSession
    ) -> None:
        run_id, token = await _recorded(async_session)
        repository = DevOpsRunRepository(async_session)
        await repository.release(run_id, token)

        first = await repository.take_over(run_id, dead=frozenset())
        second = await repository.take_over(run_id, dead=frozenset())

        assert first is not None and second is None
        row = await _row(async_session, run_id)
        assert (row.follower_boot_id, row.claim_token) == (WORKER_BOOT_ID, first)

    async def test_a_run_whose_follower_is_attested_dead_is_taken_over(
        self, async_session: AsyncSession
    ) -> None:
        run_id, _ = await _recorded(async_session)
        dead = uuid4()
        await async_session.execute(
            text(
                "UPDATE devops_runs SET follower_boot_id = :boot, liveness_attested = true "
                "WHERE id = :id"
            ),
            {"boot": dead, "id": run_id},
        )

        token = await DevOpsRunRepository(async_session).take_over(run_id, dead=frozenset({dead}))

        assert token is not None
        assert (await _row(async_session, run_id)).follower_boot_id == WORKER_BOOT_ID

    async def test_a_living_followers_run_is_left_alone(self, async_session: AsyncSession) -> None:
        run_id, token = await _recorded(async_session)

        taken = await DevOpsRunRepository(async_session).take_over(run_id, dead=frozenset())

        assert taken is None
        assert (await _row(async_session, run_id)).claim_token == token

    async def test_a_claim_the_server_never_attested_waits_for_an_operator(
        self, async_session: AsyncSession
    ) -> None:
        """A dead boot's run is freed only when PostgreSQL saw that boot alive at the claim."""
        run_id, token = await _recorded(async_session)
        boot = uuid4()
        await async_session.execute(
            text("UPDATE devops_runs SET follower_boot_id = :boot WHERE id = :id"),
            {"boot": boot, "id": run_id},
        )

        taken = await DevOpsRunRepository(async_session).take_over(run_id, dead=frozenset({boot}))

        assert taken is None
        assert (await _row(async_session, run_id)).claim_token == token

    async def test_an_operators_decision_takes_the_claim_the_server_never_attested(
        self, async_session: AsyncSession
    ) -> None:
        """…and only from the boot the operator decided about: a claim that changed
        hands since is somebody else's."""
        run_id, token = await _recorded(async_session)
        boot = uuid4()
        await async_session.execute(
            text("UPDATE devops_runs SET follower_boot_id = :boot WHERE id = :id"),
            {"boot": boot, "id": run_id},
        )
        repository = DevOpsRunRepository(async_session)

        of_another = await repository.take_over(run_id, dead=frozenset({uuid4()}), by_operator=True)
        assert of_another is None
        assert (await _row(async_session, run_id)).claim_token == token

        taken = await repository.take_over(run_id, dead=frozenset({boot}), by_operator=True)

        row = await _row(async_session, run_id)
        assert taken is not None and (row.follower_boot_id, row.claim_token) == (
            WORKER_BOOT_ID,
            taken,
        )

    async def test_a_settled_run_is_never_taken_over(self, async_session: AsyncSession) -> None:
        run_id, token = await _recorded(async_session)
        repository = DevOpsRunRepository(async_session)
        await repository.settle(run_id, token, _succeeded())

        assert await repository.take_over(run_id, dead=frozenset()) is None

    async def test_the_runs_that_wait_for_a_follower_are_listed_with_their_boot(
        self, async_session: AsyncSession
    ) -> None:
        released, token = await _recorded(async_session)
        repository = DevOpsRunRepository(async_session)
        await repository.release(released, token)
        mine, _ = await _recorded(async_session)
        other, _ = await _recorded(async_session)
        other_boot = uuid4()
        await async_session.execute(
            text("UPDATE devops_runs SET follower_boot_id = :boot WHERE id = :id"),
            {"boot": other_boot, "id": other},
        )
        settled, token = await _recorded(async_session)
        await repository.settle(settled, token, _succeeded())

        waiting = dict(await repository.without_a_living_follower_here())

        assert waiting == {released: None, other: other_boot}
        assert mine not in waiting, "this boot follows it"


class TestDelivery:
    async def test_an_outcome_is_marked_delivered_once(self, async_session: AsyncSession) -> None:
        run_id, token = await _recorded(async_session)
        repository = DevOpsRunRepository(async_session)
        await repository.settle(run_id, token, _succeeded())

        assert await repository.mark_delivered(run_id) is True
        assert await repository.mark_delivered(run_id) is False

    async def test_settled_runs_nobody_was_told_about_are_listed(
        self, async_session: AsyncSession
    ) -> None:
        told, token = await _recorded(async_session)
        repository = DevOpsRunRepository(async_session)
        await repository.settle(told, token, _succeeded())
        await repository.mark_delivered(told)
        untold, token = await _recorded(async_session)
        await repository.settle(untold, token, _succeeded())
        running, _ = await _recorded(async_session)

        assert await repository.settled_and_undelivered() == [untold]


class TestWhatGoesWithWhat:
    async def test_a_deleted_account_takes_its_runs_with_it(
        self, async_session: AsyncSession
    ) -> None:
        user = await _user(async_session)
        run_id, _ = await _recorded(async_session, user_id=user.id)

        await async_session.execute(delete(User).where(User.id == user.id))

        assert await DevOpsRunRepository(async_session).get_by_id(run_id) is None

    async def test_a_deleted_discussion_leaves_the_run(self, async_session: AsyncSession) -> None:
        user = await _user(async_session)
        conversation = Conversation(user_id=user.id)
        async_session.add(conversation)
        await async_session.flush()
        origin = ConversationOrigin(conversation.id, 1)
        run_id, _ = await _recorded(async_session, user_id=user.id, origin=origin)

        await async_session.execute(delete(Conversation).where(Conversation.id == conversation.id))

        row = await _row(async_session, run_id)
        assert row.origin_conversation_id is None and row.origin is None
