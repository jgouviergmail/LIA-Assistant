"""A run nobody follows is closed from its host's verdict, never from its age (ADR-408, ADR-378).

On real PostgreSQL, with a stand-in host. A follower that stopped waiting
released its run; a follower that died left its claim — freed only once the
server attests that boot is gone. In both cases the host is asked once what
became of the run, and nothing is concluded from a host that does not answer.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import DEVOPS_ABANDONED_CODE
from src.core.orphan_work import OrphanWork
from src.domains.devops import repository as repository_module
from src.domains.devops.models import DevOpsRun, DevOpsRunKind, DevOpsRunStatus
from src.domains.devops.recovery import OperatorClose, close_by_operator, settle_abandoned_runs
from src.domains.devops.repository import DevOpsRunRepository, result_of
from src.domains.devops.servers import DevOpsServer, ServerRegistry
from src.infrastructure.devops.gate import GateRefusal, GateUnreachable
from src.infrastructure.observability.metrics_conversation_lifecycle import (
    lia_orphan_work_recovered_total,
)
from src.infrastructure.observability.metrics_devops import devops_runs_closed_total
from tests.fixtures.factories import UserFactory
from tests.fixtures.worker_liveness import attester as attester
from tests.fixtures.worker_liveness import database_url_of, living, sessions_on
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_SERVERS = ServerRegistry(
    servers=(DevOpsServer(name="prod", transport="local", command=("gate",)),)
)
_VERDICT = {
    "t": "verdict",
    "status": "succeeded",
    "report": "Restarted; everything is back.",
    "commands": [{"command": "docker restart lia-api-prod", "outcome": "ran"}],
    "duration_ms": 42_000,
}


class _Host:
    """A stand-in host answering ``result``."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.asked: list[str] = []

    async def ask(self, *words: str, body: Any = None) -> dict[str, Any]:
        self.asked.append(words[1])
        if isinstance(self.answer, Exception):
            raise self.answer
        return dict(self.answer)


def _sessions(db: AsyncSession) -> Any:
    @asynccontextmanager
    async def sessions() -> AsyncIterator[AsyncSession]:
        yield db

    return sessions


async def _released_run(db: AsyncSession, *, server: str = "prod") -> UUID:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    run_id = uuid4()
    repository = DevOpsRunRepository(db)
    token = await repository.record(
        run_id=run_id,
        user_id=user.id,
        origin=None,
        server=server,
        kind=DevOpsRunKind.ACT,
        task="Restart the API.",
        session_id=None,
    )
    await repository.mark_running(run_id, token)
    await repository.release(run_id, token)
    return run_id


async def _row(db: AsyncSession, run_id: UUID) -> DevOpsRun:
    db.expire_all()
    return (await db.execute(select(DevOpsRun).where(DevOpsRun.id == run_id))).scalar_one()


async def _recover(db: AsyncSession, host: _Host, servers: ServerRegistry = _SERVERS) -> int:
    return await settle_abandoned_runs(
        gate_for=lambda server: host,  # type: ignore[arg-type,return-value]
        sessions=_sessions(db),
        servers=servers,
    )


class TestAReleasedRun:
    async def test_the_hosts_verdict_closes_it_and_it_waits_to_be_told(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session)
        host = _Host(_VERDICT)

        assert await _recover(async_session, host) == 1

        row = await _row(async_session, run_id)
        assert row.status == DevOpsRunStatus.SUCCEEDED and host.asked == [str(run_id)]
        assert result_of(row)["report"] == "Restarted; everything is back."
        assert row.delivered_at is None, "telling the person is the next step's"

    async def test_a_run_still_going_is_left_to_the_next_pass(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session)

        assert await _recover(async_session, _Host({"t": "pending"})) == 0

        row = await _row(async_session, run_id)
        assert row.status == DevOpsRunStatus.RUNNING
        assert (row.follower_boot_id, row.claim_token) == (None, None)

    async def test_a_run_the_host_never_saw_is_closed_as_lost(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session)

        assert await _recover(async_session, _Host(GateRefusal("unknown_run"))) == 1

        row = await _row(async_session, run_id)
        assert (row.status, row.error_code) == (DevOpsRunStatus.LOST, "unknown_run")

    @pytest.mark.parametrize(
        "silence", [GateUnreachable("host_unreachable"), GateRefusal("gate_failed")]
    )
    async def test_nothing_is_concluded_from_a_host_that_does_not_say(
        self, async_session: AsyncSession, silence: Exception
    ) -> None:
        """It may be rebooting — by the very run that is being asked about."""
        run_id = await _released_run(async_session)

        assert await _recover(async_session, _Host(silence)) == 0

        row = await _row(async_session, run_id)
        assert row.status == DevOpsRunStatus.RUNNING and row.follower_boot_id is None

    async def test_a_pass_that_breaks_on_one_run_holds_none_and_goes_on_to_the_next(
        self, async_session: AsyncSession
    ) -> None:
        """This pass runs on a worker that stays alive: a run it left claimed after an
        unforeseen failure would be followed by nobody, and taken over by nobody either."""
        broken = await _released_run(async_session)
        sound = await _released_run(async_session)

        class _HostThatBreaksOnce(_Host):
            async def ask(self, *words: str, body: Any = None) -> dict[str, Any]:
                if words[1] == str(broken):
                    self.asked.append(words[1])
                    raise RuntimeError("an answer nobody foresaw")
                return await super().ask(*words, body=body)

        host = _HostThatBreaksOnce(_VERDICT)

        assert await _recover(async_session, host) == 1

        assert host.asked == [str(broken), str(sound)]
        left = await _row(async_session, broken)
        assert left.status == DevOpsRunStatus.RUNNING
        assert (left.follower_boot_id, left.claim_token) == (None, None)
        assert (await _row(async_session, sound)).status == DevOpsRunStatus.SUCCEEDED

    async def test_a_verdict_of_another_shape_closes_it_as_unreadable(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session)

        await _recover(async_session, _Host({"t": "verdict", "status": "perhaps"}))

        row = await _row(async_session, run_id)
        assert (row.status, row.error_code) == (DevOpsRunStatus.FAILED, "verdict_unreadable")

    async def test_a_run_whose_host_is_no_longer_declared_is_left_as_it_is(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session, server="gone")
        host = _Host(_VERDICT)

        assert await _recover(async_session, host) == 0

        assert host.asked == [] and (await _row(async_session, run_id)).claim_token is None


class TestARunSomeoneFollows:
    async def test_a_living_followers_run_is_not_asked_about(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session)
        other_boot = uuid4()
        await async_session.execute(
            text("UPDATE devops_runs SET follower_boot_id = :boot WHERE id = :id"),
            {"boot": other_boot, "id": run_id},
        )
        host = _Host(_VERDICT)

        assert await _recover(async_session, host) == 0

        assert host.asked == []
        assert (await _row(async_session, run_id)).follower_boot_id == other_boot


class TestARunWhoseFollowerDied:
    """Committed rows and real liveness locks: the server attests the death."""

    async def test_it_is_taken_over_once_the_server_attests_the_boot_is_gone(
        self,
        async_engine: AsyncEngine,
        attester: object,
        committed_user_ids: list[UUID],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)
        sessions = sessions_on(async_engine)
        owner = await commit_owner(async_engine, committed_user_ids)
        boot, run_id = uuid4(), uuid4()
        counter = lia_orphan_work_recovered_total.labels(work=OrphanWork.DEVOPS_RUN)
        before = counter._value.get()
        host = _Host(_VERDICT)

        async with living(database_url_of(async_engine), boot):
            # The run is recorded by that boot while PostgreSQL sees it alive.
            monkeypatch.setattr(repository_module, "WORKER_BOOT_ID", boot)
            async with sessions() as db:
                token = await DevOpsRunRepository(db).record(
                    run_id=run_id,
                    user_id=owner,
                    origin=None,
                    server="prod",
                    kind=DevOpsRunKind.ACT,
                    task="Restart the API.",
                    session_id=None,
                )
                await DevOpsRunRepository(db).mark_running(run_id, token)
            monkeypatch.undo()
            monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)
            alive = await settle_abandoned_runs(
                gate_for=lambda server: host,  # type: ignore[arg-type,return-value]
                sessions=sessions,
                servers=_SERVERS,
            )
            assert alive == 0 and host.asked == [], "its follower lives: the run is its own"

        closed = await settle_abandoned_runs(
            gate_for=lambda server: host,  # type: ignore[arg-type,return-value]
            sessions=sessions,
            servers=_SERVERS,
        )

        assert closed == 1 and host.asked == [str(run_id)]
        async with sessions() as db:
            row = await _row(db, run_id)
            assert row.status == DevOpsRunStatus.SUCCEEDED
        assert counter._value.get() == before + 1


async def _close(db: AsyncSession, run_id: UUID, host: _Host) -> OperatorClose:
    return await close_by_operator(
        run_id,
        gate_for=lambda server: host,  # type: ignore[arg-type,return-value]
        sessions=_sessions(db),
        servers=_SERVERS,
    )


def _counted(status: DevOpsRunStatus) -> float:
    series = devops_runs_closed_total.labels(kind=DevOpsRunKind.ACT.value, status=status.value)
    return float(series._value.get())


class TestEveryCloseAfterTheTurnIsCounted:
    async def test_a_run_the_pass_closes_counts_by_its_kind_and_state(
        self, async_session: AsyncSession
    ) -> None:
        await _released_run(async_session)
        before = _counted(DevOpsRunStatus.SUCCEEDED)

        await _recover(async_session, _Host(_VERDICT))

        assert _counted(DevOpsRunStatus.SUCCEEDED) == before + 1

    async def test_a_run_left_open_counts_nothing(self, async_session: AsyncSession) -> None:
        await _released_run(async_session)
        closed = (DevOpsRunStatus.SUCCEEDED, DevOpsRunStatus.FAILED, DevOpsRunStatus.LOST)
        before = [_counted(status) for status in closed]

        await _recover(async_session, _Host({"t": "pending"}))

        assert [_counted(status) for status in closed] == before

    async def test_a_run_an_administrator_closes_without_a_result_counts_as_lost(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session)
        before = _counted(DevOpsRunStatus.LOST)

        await _close(async_session, run_id, _Host(GateUnreachable("host_unreachable")))

        assert _counted(DevOpsRunStatus.LOST) == before + 1


class TestAnOperatorClosesARun:
    """The door for what no pass will ever close: a host gone for good, a host no longer
    declared, a follower gone while the server could not attest it (ADR-378)."""

    async def test_the_host_is_asked_first_and_its_verdict_is_what_closes_the_run(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session)
        host = _Host(_VERDICT)

        assert await _close(async_session, run_id, host) is OperatorClose.CLOSED

        row = await _row(async_session, run_id)
        assert row.status == DevOpsRunStatus.SUCCEEDED and host.asked == [str(run_id)]
        assert result_of(row)["report"] == "Restarted; everything is back."
        assert row.delivered_at is None, "its outcome is still owed to whoever asked"

    async def test_a_run_the_host_never_saw_is_closed_as_lost(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session)

        closing = await _close(async_session, run_id, _Host(GateRefusal("unknown_run")))

        row = await _row(async_session, run_id)
        assert closing is OperatorClose.CLOSED
        assert (row.status, row.error_code) == (DevOpsRunStatus.LOST, "unknown_run")

    @pytest.mark.parametrize(
        "silence", [GateUnreachable("host_unreachable"), GateRefusal("gate_failed")]
    )
    async def test_a_host_that_cannot_say_leaves_it_closed_without_a_result(
        self, async_session: AsyncSession, silence: Exception
    ) -> None:
        run_id = await _released_run(async_session)

        closing = await _close(async_session, run_id, _Host(silence))

        row = await _row(async_session, run_id)
        assert closing is OperatorClose.ABANDONED
        assert (row.status, row.error_code) == (DevOpsRunStatus.LOST, DEVOPS_ABANDONED_CODE)
        assert (row.follower_boot_id, row.claim_token) == (None, None)
        assert row.ended_at is not None and row.result_encrypted is None
        assert row.delivered_at is None, "the person who asked is told it was closed"

    async def test_a_run_whose_host_is_no_longer_declared_is_closed_without_asking(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session, server="gone")
        host = _Host(_VERDICT)

        assert await _close(async_session, run_id, host) is OperatorClose.ABANDONED

        row = await _row(async_session, run_id)
        assert host.asked == []
        assert (row.status, row.error_code) == (DevOpsRunStatus.LOST, DEVOPS_ABANDONED_CODE)

    async def test_a_run_still_going_on_its_host_is_never_closed(
        self, async_session: AsyncSession
    ) -> None:
        """Nobody closes over a host that says the run is alive: its verdict will come."""
        run_id = await _released_run(async_session)

        closing = await _close(async_session, run_id, _Host({"t": "pending"}))

        row = await _row(async_session, run_id)
        assert closing is OperatorClose.RUNNING
        assert row.status == DevOpsRunStatus.RUNNING and row.ended_at is None
        assert (row.follower_boot_id, row.claim_token) == (None, None)

    async def test_a_claim_the_server_never_attested_is_taken_on_the_operators_decision(
        self,
        async_session: AsyncSession,
        attester: object,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The case no pass ever takes: the claim was never attested, its boot is gone —
        which the one door says — and the operator's decision is the missing attestation."""
        monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)
        run_id = await _released_run(async_session)
        gone_boot = uuid4()
        await async_session.execute(
            text(
                "UPDATE devops_runs SET follower_boot_id = :boot, claim_token = :token, "
                "liveness_attested = false WHERE id = :id"
            ),
            {"boot": gone_boot, "token": uuid4(), "id": run_id},
        )
        host = _Host(_VERDICT)
        assert await _recover(async_session, host) == 0 and host.asked == []

        assert await _close(async_session, run_id, host) is OperatorClose.CLOSED

        assert (await _row(async_session, run_id)).status == DevOpsRunStatus.SUCCEEDED

    async def _left_to_its_follower(self, db: AsyncSession) -> None:
        """A followed run an operator decides on is neither taken nor asked about."""
        run_id = await _released_run(db)
        boot, token = uuid4(), uuid4()
        await db.execute(
            text(
                "UPDATE devops_runs SET follower_boot_id = :boot, claim_token = :token "
                "WHERE id = :id"
            ),
            {"boot": boot, "token": token, "id": run_id},
        )
        host = _Host(_VERDICT)

        assert await _close(db, run_id, host) is OperatorClose.FOLLOWED

        row = await _row(db, run_id)
        assert host.asked == [] and row.status == DevOpsRunStatus.RUNNING
        assert (row.follower_boot_id, row.claim_token) == (boot, token)

    async def test_a_death_this_worker_cannot_attest_leaves_the_run_to_its_follower(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A death is judged at one door (ADR-378), an operator's decision included: a
        worker whose own life is not attested says nothing of another's — though that
        boot holds no lock."""
        monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)

        await self._left_to_its_follower(async_session)

    async def test_with_the_recovery_switched_off_no_death_is_attested_for_an_operator_either(
        self, async_session: AsyncSession, attester: object, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The switch removes the attestation for everyone: a worker that could attest
        says nothing, and the run stays its follower's until the switch is back on."""
        monkeypatch.setattr(settings, "orphan_work_recovery_enabled", False)

        await self._left_to_its_follower(async_session)

    async def test_a_run_that_is_not_open_is_said_so_and_left_alone(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session)
        host = _Host(_VERDICT)
        await _recover(async_session, host)

        assert await _close(async_session, run_id, host) is OperatorClose.NOT_OPEN
        assert await _close(async_session, uuid4(), host) is OperatorClose.NOT_OPEN

        assert host.asked == [str(run_id)], "a closed run is not asked about again"
        assert (await _row(async_session, run_id)).status == DevOpsRunStatus.SUCCEEDED

    async def test_a_host_that_breaks_gives_the_claim_back(
        self, async_session: AsyncSession
    ) -> None:
        run_id = await _released_run(async_session)

        with pytest.raises(RuntimeError):
            await _close(async_session, run_id, _Host(RuntimeError("an answer nobody foresaw")))

        row = await _row(async_session, run_id)
        assert row.status == DevOpsRunStatus.RUNNING
        assert (row.follower_boot_id, row.claim_token) == (None, None)

    async def test_a_run_a_living_worker_follows_is_left_to_it(
        self,
        async_engine: AsyncEngine,
        attester: object,
        committed_user_ids: list[UUID],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A held liveness lock is proof of life — read by a worker that could attest a
        death: that worker closes or releases its run."""
        monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)
        sessions = sessions_on(async_engine)
        owner = await commit_owner(async_engine, committed_user_ids)
        boot, run_id = uuid4(), uuid4()
        host = _Host(_VERDICT)

        async with living(database_url_of(async_engine), boot):
            monkeypatch.setattr(repository_module, "WORKER_BOOT_ID", boot)
            async with sessions() as db:
                token = await DevOpsRunRepository(db).record(
                    run_id=run_id,
                    user_id=owner,
                    origin=None,
                    server="prod",
                    kind=DevOpsRunKind.ACT,
                    task="Restart the API.",
                    session_id=None,
                )
            monkeypatch.undo()
            monkeypatch.setattr(settings, "orphan_work_recovery_enabled", True)

            closing = await close_by_operator(
                run_id,
                gate_for=lambda server: host,  # type: ignore[arg-type,return-value]
                sessions=sessions,
                servers=_SERVERS,
            )

            assert closing is OperatorClose.FOLLOWED and host.asked == []
            async with sessions() as db:
                row = await _row(db, run_id)
                assert row.status == DevOpsRunStatus.STARTING
                assert (row.follower_boot_id, row.claim_token) == (boot, token)
