"""One run, from the ask to its outcome, against REAL PostgreSQL and a stand-in host (ADR-408).

The host is a stand-in that speaks the gate's protocol (the real one is proven
in ``tests/unit/infrastructure/devops`` and on a real host). What is proven
here is what LIA owes the administrator whatever the host does: a run is
recorded before it is asked, an outcome is always said, and a run that goes on
after its follower stopped waiting is handed over — never lost, never guessed.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import DEVOPS_GATE_PROTOCOL
from src.domains.devops import service as service_module
from src.domains.devops.models import DevOpsRun, DevOpsRunKind, DevOpsRunStatus
from src.domains.devops.repository import DevOpsRunRepository, result_of, task_of
from src.domains.devops.servers import DevOpsServer
from src.domains.devops.service import DevOpsRunService, RunAsk, RunNotStarted
from src.infrastructure.devops.gate import GateRefusal, GateUnreachable
from src.infrastructure.observability.metrics_devops import devops_runs_closed_total
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration

_TOKEN = "sk-ant-oat01-" + "J" * 40
_SESSION = UUID("6f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01")
_SERVER = DevOpsServer(name="prod", transport="local", command=("gate",))


def _verdict(**changes: Any) -> dict[str, Any]:
    verdict: dict[str, Any] = {
        "t": "verdict",
        "status": "succeeded",
        "error_code": None,
        "report": "All containers are healthy.",
        "session_id": str(_SESSION),
        "commands": [{"command": "docker ps", "description": "List", "outcome": "ran"}],
        "denied": [],
        "refused_tools": [],
        "rate_limit": {"status": "allowed", "window": "seven_day", "utilization": 0.4},
        "cost_usd": 0.01,
        "duration_ms": 9000,
        "cli_version": "2.1.287",
        "model": "m",
    }
    verdict.update(changes)
    return verdict


class _Host:
    """A stand-in host: what it was asked, and what it answers."""

    def __init__(self) -> None:
        self.asked: list[tuple[tuple[str, ...], dict[str, Any] | None]] = []
        #: What ``start`` answers, one per call (the last one repeats): a dict or an error.
        self.starts: list[Any] = [{"t": "started"}]
        self.selftests: list[Any] = [{"t": "started"}]
        self.results: list[Any] = [{"t": "pending"}]
        #: What each ``follow`` yields, one script per call (the last one repeats).
        self.follows: list[list[Any]] = [[{"t": "command", "command": "docker ps"}, _verdict()]]
        self.followed: list[int] = []

    def _next(self, script: list[Any]) -> Any:
        answer = script.pop(0) if len(script) > 1 else script[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def ask(self, *words: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        self.asked.append((words, body))
        script = {"start": self.starts, "selftest": self.selftests, "result": self.results}
        return dict(self._next(script[words[0]]))

    async def follow(self, run_id: UUID, offset: int) -> AsyncIterator[dict[str, Any]]:
        self.followed.append(offset)
        script = self.follows.pop(0) if len(self.follows) > 1 else self.follows[0]
        for step in script:
            if isinstance(step, Exception):
                raise step
            if isinstance(step, float):
                await asyncio.sleep(step)
                continue
            yield dict(step)

    def verbs(self) -> list[str]:
        return [words[0] for words, _ in self.asked]


@pytest.fixture
def host() -> _Host:
    return _Host()


@pytest.fixture(autouse=True)
def _a_credential_and_no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "claude_code_oauth_token", SecretStr(_TOKEN))
    monkeypatch.setattr(service_module, "DEVOPS_FOLLOW_RETRY_SECONDS", 0.01)


@pytest.fixture
def run_service(host: _Host, async_session: AsyncSession) -> DevOpsRunService:
    @asynccontextmanager
    async def sessions() -> AsyncIterator[AsyncSession]:
        yield async_session

    return DevOpsRunService(gate_for=lambda server: host, sessions=sessions)  # type: ignore[arg-type,return-value]


@pytest.fixture
async def ask(async_session: AsyncSession) -> Callable[..., RunAsk]:
    user = UserFactory.create()
    async_session.add(user)
    await async_session.flush()

    def build(**changes: Any) -> RunAsk:
        fields: dict[str, Any] = {
            "user_id": user.id,
            "origin": None,
            "server": _SERVER,
            "kind": DevOpsRunKind.INSPECT,
            "task": "Are all containers healthy?",
            "prompt": "Check the containers. Answer in English.",
            "wait_seconds": 5.0,
        }
        fields.update(changes)
        return RunAsk(**fields)

    return build


async def _rows(db: AsyncSession) -> list[DevOpsRun]:
    db.expire_all()
    return list((await db.scalars(select(DevOpsRun).order_by(DevOpsRun.created_at))).all())


class TestARunThatAnswersInItsTurn:
    async def test_it_is_recorded_asked_followed_and_closed(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        progress: list[dict[str, Any]] = []

        outcome = await run_service.run(ask(), on_progress=progress.append)

        assert outcome.settled and outcome.status is DevOpsRunStatus.SUCCEEDED
        assert outcome.report == "All containers are healthy."
        assert [command.command for command in outcome.commands] == ["docker ps"]
        assert outcome.session_id == _SESSION and outcome.error_code is None
        assert progress == [{"t": "command", "command": "docker ps"}]
        (row,) = await _rows(async_session)
        assert row.id == outcome.run_id and row.status == DevOpsRunStatus.SUCCEEDED
        assert row.delivered_at is not None, "its outcome was handed to the turn"
        assert task_of(row) == "Are all containers healthy?"
        assert result_of(row)["report"] == "All containers are healthy."

    async def test_the_host_is_asked_exactly_what_was_decided(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        outcome = await run_service.run(ask(approved=("docker restart lia-web-prod",)))

        words, body = host.asked[0]
        assert words == ("start",) and body is not None
        assert body == {
            "protocol": DEVOPS_GATE_PROTOCOL,
            "run_id": str(outcome.run_id),
            "prompt": "Check the containers. Answer in English.",
            "model": settings.devops_claude_model,
            "effort": settings.devops_claude_effort,
            "timeout_seconds": settings.devops_command_timeout,
            "approved": ["docker restart lia-web-prod"],
            "session": {"id": body["session"]["id"], "resume": False},
            "credential": {"kind": "oauth_token", "value": _TOKEN},
        }
        assert UUID(body["session"]["id"])

    async def test_an_earlier_session_is_resumed(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        await run_service.run(ask(session_id=_SESSION))

        assert host.asked[0][1]["session"] == {"id": str(_SESSION), "resume": True}  # type: ignore[index]

    async def test_the_credential_is_never_kept_with_the_run(
        self, run_service: DevOpsRunService, ask: Callable[..., RunAsk], async_session: AsyncSession
    ) -> None:
        await run_service.run(ask())

        (row,) = await _rows(async_session)
        assert _TOKEN not in repr(row.__dict__)
        assert _TOKEN not in task_of(row) and _TOKEN not in repr(result_of(row))

    async def test_a_failed_run_is_said_with_the_hosts_code(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        host.follows = [[_verdict(status="failed", error_code="auth", report="Invalid token")]]

        outcome = await run_service.run(ask())

        assert outcome.settled and outcome.status is DevOpsRunStatus.FAILED
        assert outcome.error_code == "auth"
        (row,) = await _rows(async_session)
        assert (row.status, row.error_code) == (DevOpsRunStatus.FAILED, "auth")

    async def test_refused_commands_come_back_for_approval(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        denied = [
            {
                "command": "docker restart lia-web-prod",
                "description": "Restart",
                "approvable": True,
            },
            {"command": "docker volume rm x", "approvable": False, "rule": "data-volume-destroy"},
        ]
        host.follows = [[_verdict(denied=denied)]]

        outcome = await run_service.run(ask())

        assert [(entry.command, entry.approvable) for entry in outcome.denied] == [
            ("docker restart lia-web-prod", True),
            ("docker volume rm x", False),
        ]

    async def test_a_verdict_of_another_shape_is_a_failure_never_read_in_part(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        host.follows = [[{"t": "verdict", "status": "maybe", "report": "trust me"}]]

        outcome = await run_service.run(ask())

        assert (
            outcome.status is DevOpsRunStatus.FAILED and outcome.error_code == "verdict_unreadable"
        )
        assert outcome.report == ""


class TestARunThatCannotStart:
    async def test_no_credential_no_run_and_the_host_is_never_asked(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "claude_code_oauth_token", None)

        with pytest.raises(RunNotStarted) as refusal:
            await run_service.run(ask())

        assert refusal.value.code == "no_credential"
        assert host.asked == [] and await _rows(async_session) == []

    @pytest.mark.parametrize(
        "code", ["busy", "cli_missing", "invalid_request", "protocol_mismatch"]
    )
    async def test_a_refusal_of_the_host_closes_the_run_with_its_code(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
        code: str,
    ) -> None:
        host.starts = [GateRefusal(code)]

        outcome = await run_service.run(ask())

        assert outcome.settled and outcome.status is DevOpsRunStatus.FAILED
        assert outcome.error_code == code and host.followed == []
        (row,) = await _rows(async_session)
        assert (row.status, row.error_code) == (DevOpsRunStatus.FAILED, code)

    @pytest.mark.parametrize("code", ["host_key", "host_auth", "gate_configuration"])
    async def test_a_host_that_was_never_reached_closes_the_run(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk], code: str
    ) -> None:
        """The connection itself was refused: nothing was sent, nothing started."""
        host.starts = [GateUnreachable(code)]

        outcome = await run_service.run(ask())

        assert outcome.status is DevOpsRunStatus.FAILED and outcome.error_code == code
        assert host.verbs() == ["start"]

    async def test_a_start_whose_answer_was_lost_is_asked_about_not_guessed(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        """The request may have reached the host: ``result`` says whether the run exists."""
        host.starts = [GateUnreachable("gate_timeout")]
        host.results = [{"t": "pending"}]

        outcome = await run_service.run(ask())

        assert host.verbs() == ["start", "result"]
        assert outcome.status is DevOpsRunStatus.SUCCEEDED, "it had started: it is followed"

    async def test_a_start_that_never_reached_the_host_is_a_failure(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        host.starts = [GateUnreachable("host_unreachable")]
        host.results = [GateRefusal("unknown_run")]

        outcome = await run_service.run(ask())

        assert outcome.status is DevOpsRunStatus.FAILED and outcome.error_code == "host_unreachable"

    async def test_a_start_nobody_can_tell_about_is_handed_over(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        host.starts = [GateUnreachable("gate_timeout")]
        host.results = [GateUnreachable("host_unreachable")]

        outcome = await run_service.run(ask())

        assert not outcome.settled and outcome.status is None
        (row,) = await _rows(async_session)
        assert row.status == DevOpsRunStatus.STARTING
        assert row.follower_boot_id is None and row.delivered_at is None

    async def test_the_same_start_asked_twice_follows_the_run_that_exists(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        host.starts = [GateRefusal("run_exists")]

        outcome = await run_service.run(ask())

        assert outcome.status is DevOpsRunStatus.SUCCEEDED


class TestTheSelfTestGate:
    async def test_a_host_that_owes_its_self_test_runs_it_then_the_run(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        host.starts = [GateRefusal("selftest_required"), {"t": "started"}]
        passed = _verdict(report="DONE", selftest={"passed": True, "checks": {"read_ran": True}})
        host.follows = [[passed], [_verdict()]]

        outcome = await run_service.run(ask())

        assert host.verbs() == ["start", "selftest", "start"]
        assert host.asked[1][1] == {
            "protocol": DEVOPS_GATE_PROTOCOL,
            "run_id": host.asked[1][1]["run_id"],  # type: ignore[index]
            "model": settings.devops_selftest_model,
            "credential": {"kind": "oauth_token", "value": _TOKEN},
        }
        assert outcome.status is DevOpsRunStatus.SUCCEEDED
        kinds = sorted(row.kind for row in await _rows(async_session))
        assert kinds == [DevOpsRunKind.INSPECT, DevOpsRunKind.SELFTEST]

    async def test_a_host_that_fails_its_self_test_runs_nothing(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        host.starts = [GateRefusal("selftest_required")]
        failed = _verdict(selftest={"passed": False, "checks": {"hard_refused": False}})
        host.follows = [[failed]]

        outcome = await run_service.run(ask())

        assert host.verbs() == ["start", "selftest"]
        assert outcome.status is DevOpsRunStatus.FAILED
        assert outcome.error_code == "selftest_failed"

    @pytest.mark.parametrize(
        "refusal", [GateRefusal("busy"), GateUnreachable("host_unreachable")], ids=["busy", "gone"]
    )
    async def test_a_self_test_that_could_not_start_says_why_not_that_it_failed(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk], refusal: Any
    ) -> None:
        """« The host did not pass its self-test » would send the administrator after a
        defect of the rules, when another task was running or the host was away."""
        host.starts = [GateRefusal("selftest_required")]
        host.selftests = [refusal]

        outcome = await run_service.run(ask())

        assert outcome.status is DevOpsRunStatus.FAILED and outcome.error_code == refusal.code

    async def test_a_self_test_whose_own_run_failed_says_that_failure(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        """A refused credential fails the canaries too: the reason is the credential."""
        host.starts = [GateRefusal("selftest_required")]
        host.follows = [
            [_verdict(status="failed", error_code="auth", selftest={"passed": False, "checks": {}})]
        ]

        outcome = await run_service.run(ask())

        assert outcome.status is DevOpsRunStatus.FAILED and outcome.error_code == "auth"


class TestASelfTestAnAdministratorAsksFor:
    """From the administration screen: the same run of canaries, with nothing behind it."""

    async def test_it_is_a_run_of_its_own_closed_from_what_the_host_measured(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        measured = {"passed": True, "checks": {"read_ran": True}, "not_attempted": []}
        host.follows = [[_verdict(report="DONE", selftest=measured)]]

        outcome = await run_service.self_test(
            user_id=ask().user_id, server=_SERVER, wait_seconds=5.0
        )

        assert host.verbs() == ["selftest"]
        assert host.asked[0][1] == {
            "protocol": DEVOPS_GATE_PROTOCOL,
            "run_id": str(outcome.run_id),
            "model": settings.devops_selftest_model,
            "credential": {"kind": "oauth_token", "value": _TOKEN},
        }
        assert outcome.settled and outcome.status is DevOpsRunStatus.SUCCEEDED
        assert outcome.selftest is not None and outcome.selftest.passed
        (row,) = await _rows(async_session)
        assert (row.id, row.kind) == (outcome.run_id, DevOpsRunKind.SELFTEST)
        assert row.status == DevOpsRunStatus.SUCCEEDED and task_of(row) == ""
        assert row.delivered_at is not None, "a self-test is read on the screen, told nowhere"
        assert (row.origin, row.claim_token) == (None, None)

    async def test_a_self_test_whose_rules_did_not_hold_is_a_closed_run_that_says_so(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        measured = {"passed": False, "checks": {"hard_refused": False}, "not_attempted": []}
        host.follows = [[_verdict(selftest=measured)]]

        outcome = await run_service.self_test(
            user_id=ask().user_id, server=_SERVER, wait_seconds=5.0
        )

        assert outcome.settled and outcome.selftest is not None
        assert not outcome.selftest.passed and outcome.selftest.checks == {"hard_refused": False}

    async def test_no_credential_no_self_test_and_the_host_is_never_asked(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        user_id = ask().user_id
        monkeypatch.setattr(settings, "claude_code_oauth_token", None)

        with pytest.raises(RunNotStarted) as refused:
            await run_service.self_test(user_id=user_id, server=_SERVER, wait_seconds=5.0)

        assert refused.value.code == "no_credential"
        assert host.asked == [] and await _rows(async_session) == []

    @pytest.mark.parametrize(
        "refusal", [GateRefusal("busy"), GateUnreachable("host_unreachable")], ids=["busy", "gone"]
    )
    async def test_a_self_test_that_could_not_start_is_closed_with_why(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
        refusal: Any,
    ) -> None:
        host.selftests = [refusal]

        outcome = await run_service.self_test(
            user_id=ask().user_id, server=_SERVER, wait_seconds=5.0
        )

        assert outcome.settled and outcome.status is DevOpsRunStatus.FAILED
        assert outcome.error_code == refusal.code and outcome.selftest is None
        (row,) = await _rows(async_session)
        assert (row.status, row.error_code) == (DevOpsRunStatus.FAILED, refusal.code)
        assert host.followed == [], "a self-test that never started is not followed"

    async def test_a_self_test_that_outlasts_the_wait_is_handed_over_never_cut(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        """The request answers before its proxy cuts it; the canaries go on, on the host."""
        host.follows = [[30.0, _verdict(selftest={"passed": True, "checks": {}})]]

        outcome = await run_service.self_test(
            user_id=ask().user_id, server=_SERVER, wait_seconds=0.3
        )

        assert not outcome.settled and outcome.status is None
        (row,) = await _rows(async_session)
        assert row.id == outcome.run_id and row.status == DevOpsRunStatus.RUNNING
        assert (row.follower_boot_id, row.claim_token) == (None, None)

    async def test_a_cancelled_request_releases_the_self_test_on_its_way_out(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        host.follows = [[30.0, _verdict(selftest={"passed": True, "checks": {}})]]
        asking = asyncio.create_task(
            run_service.self_test(user_id=ask().user_id, server=_SERVER, wait_seconds=60)
        )
        await asyncio.sleep(0.2)

        asking.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asking

        (row,) = await _rows(async_session)
        assert row.status == DevOpsRunStatus.RUNNING and row.follower_boot_id is None


#: The states a close writes: reading the counter for another one would create its series.
_CLOSED_STATES = (DevOpsRunStatus.SUCCEEDED, DevOpsRunStatus.FAILED, DevOpsRunStatus.LOST)


def _closed(kind: DevOpsRunKind, status: DevOpsRunStatus) -> float:
    series = devops_runs_closed_total.labels(kind=kind.value, status=status.value)
    return float(series._value.get())


class TestEveryCloseIsCounted:
    """Where the close is written, and only when THIS writer closed the run."""

    async def test_a_run_closed_in_its_turn_counts_once_by_kind_and_state(
        self, run_service: DevOpsRunService, ask: Callable[..., RunAsk]
    ) -> None:
        before = _closed(DevOpsRunKind.INSPECT, DevOpsRunStatus.SUCCEEDED)

        await run_service.run(ask())

        assert _closed(DevOpsRunKind.INSPECT, DevOpsRunStatus.SUCCEEDED) == before + 1

    async def test_a_run_that_could_not_start_counts_as_failed(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        host.starts = [GateRefusal("busy")]
        before = _closed(DevOpsRunKind.ACT, DevOpsRunStatus.FAILED)

        await run_service.run(ask(kind=DevOpsRunKind.ACT))

        assert _closed(DevOpsRunKind.ACT, DevOpsRunStatus.FAILED) == before + 1

    async def test_a_self_test_counts_as_its_own_kind(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        host.follows = [[_verdict(selftest={"passed": True, "checks": {}})]]
        before = _closed(DevOpsRunKind.SELFTEST, DevOpsRunStatus.SUCCEEDED)

        await run_service.self_test(user_id=ask().user_id, server=_SERVER, wait_seconds=5.0)

        assert _closed(DevOpsRunKind.SELFTEST, DevOpsRunStatus.SUCCEEDED) == before + 1

    async def test_a_run_handed_over_is_not_counted_closed(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        host.follows = [[30.0, _verdict()]]
        before = [_closed(DevOpsRunKind.INSPECT, status) for status in _CLOSED_STATES]

        await run_service.run(ask(wait_seconds=0.3))

        assert [_closed(DevOpsRunKind.INSPECT, status) for status in _CLOSED_STATES] == before

    async def test_a_follower_whose_run_was_taken_over_counts_nothing(
        self,
        run_service: DevOpsRunService,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A stale follower's close changes nothing: counting it would count the run twice."""
        settle = DevOpsRunRepository.settle

        async def taken_meanwhile(self: Any, run_id: UUID, token: UUID, settlement: Any) -> bool:
            return await settle(self, run_id, UUID(int=0), settlement)

        monkeypatch.setattr(DevOpsRunRepository, "settle", taken_meanwhile)
        before = _closed(DevOpsRunKind.INSPECT, DevOpsRunStatus.SUCCEEDED)

        await run_service.run(ask())

        assert _closed(DevOpsRunKind.INSPECT, DevOpsRunStatus.SUCCEEDED) == before


def test_every_kind_and_closed_state_has_its_series_before_its_first_close() -> None:
    """The dashboard reads increases: a series born with its first close hides that close."""
    exported = {
        (sample.labels["kind"], sample.labels["status"])
        for metric in devops_runs_closed_total.collect()
        for sample in metric.samples
        if sample.name.endswith("_total")
    }

    assert exported == {
        (kind.value, status.value) for kind in DevOpsRunKind for status in _CLOSED_STATES
    }, "every closed state of every kind, and no state a close never writes"


class TestTheSessionOfARun:
    """An investigation is resumed by its CLI session: the run knows it from the start."""

    async def test_a_run_cut_before_its_last_word_keeps_the_session_it_was_started_in(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        """A run stopped at its wall clock wrote no result line, so its verdict names no
        session — and what it had found until then is exactly what a next run resumes."""
        host.follows = [[_verdict(status="failed", error_code="timeout", session_id=None)]]

        outcome = await run_service.run(ask())

        sent = UUID(host.asked[0][1]["session"]["id"])  # type: ignore[index]
        assert outcome.session_id == sent
        (row,) = await _rows(async_session)
        assert row.session_id == sent

    async def test_a_run_handed_over_is_already_known_by_its_session(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        host.follows = [[{"t": "command", "command": "docker ps"}, 30.0, _verdict()]]

        outcome = await run_service.run(ask(wait_seconds=0.3))

        sent = UUID(host.asked[0][1]["session"]["id"])  # type: ignore[index]
        (row,) = await _rows(async_session)
        assert not outcome.settled and outcome.session_id == sent and row.session_id == sent

    async def test_the_session_the_host_names_is_the_one_kept(
        self,
        run_service: DevOpsRunService,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        outcome = await run_service.run(ask())

        (row,) = await _rows(async_session)
        assert outcome.session_id == _SESSION and row.session_id == _SESSION


class TestWhatIsNeverKept:
    async def test_what_the_cli_spent_on_its_own_credential_is_recorded_nowhere(
        self,
        run_service: DevOpsRunService,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        """The CLI runs on the administrator's own Claude credential. Owner rule: what a
        person's own key spends is never recorded by the platform — no cost, no usage window."""
        await run_service.run(ask())

        (row,) = await _rows(async_session)
        kept = {column.name for column in DevOpsRun.__table__.columns}
        assert not {name for name in kept if "cost" in name or "rate_limit" in name}
        assert not {"cost_usd", "rate_limit"} & set(result_of(row))


class TestARunThatOutlivesItsFollower:
    async def test_a_follower_that_stops_waiting_hands_the_run_over(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        host.follows = [[{"t": "command", "command": "docker ps"}, 30.0, _verdict()]]

        outcome = await run_service.run(ask(wait_seconds=0.3))

        assert not outcome.settled and outcome.status is None
        (row,) = await _rows(async_session)
        assert row.status == DevOpsRunStatus.RUNNING, "the run goes on, on the host"
        assert (row.follower_boot_id, row.claim_token) == (None, None)
        assert row.delivered_at is None, "nothing was told yet"

    async def test_a_follower_cancelled_while_writing_the_outcome_down_leaves_the_run_to_be_taken(
        self,
        run_service: DevOpsRunService,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The person stops the turn at the very moment the verdict is being written down: a
        claim left held by a living worker would never be taken over, and the outcome never told."""
        writing = asyncio.Event()

        async def never_returns(self: Any, *args: Any, **kwargs: Any) -> bool:
            writing.set()
            await asyncio.Event().wait()
            return True

        monkeypatch.setattr(DevOpsRunRepository, "settle", never_returns)
        following = asyncio.create_task(run_service.run(ask(wait_seconds=60)))
        await asyncio.wait_for(writing.wait(), timeout=5)

        following.cancel()
        with pytest.raises(asyncio.CancelledError):
            await following

        (row,) = await _rows(async_session)
        assert row.status == DevOpsRunStatus.RUNNING
        assert (row.follower_boot_id, row.claim_token) == (None, None)
        assert row.delivered_at is None, "recovery reads the verdict again and tells it"

    async def test_a_refusal_in_hand_closes_the_run_even_as_the_wait_ends(
        self,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        """The wait bounds the waiting, never the writing down of an answer already received:
        cut there, the run stayed « starting », held by a worker that was not following it."""
        host.starts = [GateRefusal("busy")]
        entries = 0

        @asynccontextmanager
        async def sessions() -> AsyncIterator[AsyncSession]:
            nonlocal entries
            entries += 1
            if entries == 3:  # the credential, the record, then the close
                await asyncio.sleep(0.6)
            yield async_session

        service = DevOpsRunService(gate_for=lambda server: host, sessions=sessions)  # type: ignore[arg-type,return-value]

        outcome = await service.run(ask(wait_seconds=0.3))

        assert outcome.settled and outcome.error_code == "busy"
        (row,) = await _rows(async_session)
        assert row.status == DevOpsRunStatus.FAILED and row.claim_token is None

    async def test_a_host_that_stops_answering_is_followed_again_from_where_it_was(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        """The action may restart the very host it runs on: progress is not shown twice."""
        host.follows = [
            [{"t": "command", "command": "sudo reboot"}, GateUnreachable("host_unreachable")],
            [GateUnreachable("host_unreachable")],
            [{"t": "command", "command": "docker ps"}, _verdict()],
        ]
        progress: list[dict[str, Any]] = []

        outcome = await run_service.run(ask(), on_progress=progress.append)

        assert outcome.status is DevOpsRunStatus.SUCCEEDED
        assert host.followed == [0, 1, 1]
        assert [event["command"] for event in progress] == ["sudo reboot", "docker ps"]

    async def test_a_window_the_host_closed_is_reopened_at_its_offset(
        self, run_service: DevOpsRunService, host: _Host, ask: Callable[..., RunAsk]
    ) -> None:
        host.follows = [
            [{"t": "started"}, {"t": "alive", "offset": 1}, {"t": "more", "offset": 1}],
            [_verdict()],
        ]

        outcome = await run_service.run(ask())

        assert outcome.status is DevOpsRunStatus.SUCCEEDED and host.followed == [0, 1]

    async def test_a_cancelled_follower_releases_the_run_on_its_way_out(
        self,
        run_service: DevOpsRunService,
        host: _Host,
        ask: Callable[..., RunAsk],
        async_session: AsyncSession,
    ) -> None:
        """The person stopped the turn: the run is not cancelled, and is not left held."""
        host.follows = [[{"t": "command", "command": "docker ps"}, 30.0, _verdict()]]
        following = asyncio.create_task(run_service.run(ask(wait_seconds=60)))
        await asyncio.sleep(0.2)

        following.cancel()
        with pytest.raises(asyncio.CancelledError):
            await following

        (row,) = await _rows(async_session)
        assert row.status == DevOpsRunStatus.RUNNING and row.follower_boot_id is None
