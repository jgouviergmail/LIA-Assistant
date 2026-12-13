"""One operations run, from the ask to its outcome (ADR-408).

What LIA owes the administrator, whatever the host does:

- a run is RECORDED before the host is asked to start it;
- its outcome is always said: closed from the host's verdict, or closed with
  the code of whatever kept it from starting. A verdict of another shape, a
  host that refuses, a credential nobody set are outcomes, never silences;
- a run that outlives its follower is HANDED OVER, never cancelled and never
  guessed: the follower that stops waiting — its wait is over, the person
  stopped the turn — releases its claim, the run goes on, on the host, and
  ``recovery`` closes it and tells the person afterwards.

No session and no transaction is held across a call to the host: every write
is a short transaction of its own (ADR-304).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import aclosing
from dataclasses import dataclass
from functools import partial
from typing import Any, Final, Protocol
from uuid import UUID, uuid4

import structlog
from pydantic import ValidationError

from src.core.config import get_settings
from src.core.constants import (
    DEVOPS_FOLLOW_RETRY_SECONDS,
    DEVOPS_GATE_PROTOCOL,
    DEVOPS_SELFTEST_WAIT_SECONDS,
)
from src.core.conversation_target import ConversationOrigin
from src.domains.devops.credentials import CliCredential, read_credential
from src.domains.devops.models import UNSETTLED_STATUSES, DevOpsRunKind, DevOpsRunStatus
from src.domains.devops.repository import DevOpsRunRepository, RunSettlement
from src.domains.devops.servers import DevOpsServer
from src.domains.devops.verdict import (
    ERROR_PROTOCOL,
    CommandOutcome,
    DeniedCommand,
    GateVerdict,
    SelfTest,
)
from src.infrastructure.async_utils import write_through_cancellation
from src.infrastructure.database.session import get_db_context
from src.infrastructure.database.worker_liveness import SessionFactory
from src.infrastructure.devops.gate import (
    CODE_AUTH,
    CODE_CONFIGURATION,
    CODE_HOST_KEY,
    CODE_PROTOCOL,
    Gate,
    GateRefusal,
    GateUnreachable,
)
from src.infrastructure.observability.metrics_devops import devops_runs_closed_total
from src.infrastructure.observability.series_at_zero import export_at_zero

logger = structlog.get_logger(__name__)

#: No credential was set: there is nothing to start a run with.
NO_CREDENTIAL: Final = "no_credential"
#: The host's self-test did not pass: its rules are not proven, nothing runs.
SELFTEST_FAILED: Final = "selftest_failed"

#: The connection itself was refused: nothing was sent, so nothing started.
_NEVER_SENT: Final = frozenset({CODE_HOST_KEY, CODE_AUTH, CODE_CONFIGURATION})
#: The kit's refusals that mean « the run is on the host ».
_RUN_EXISTS: Final = "run_exists"
_SELFTEST_REQUIRED: Final = "selftest_required"
_UNKNOWN_RUN: Final = "unknown_run"
#: The progress events a person follows; the rest of a stream is its plumbing.
_SHOWN: Final = frozenset({"command", "tool"})
_RELEASE_ATTEMPTS: Final = 3

Progress = Callable[[Mapping[str, Any]], None]


class GatePort(Protocol):
    """What the service asks of a host's gate."""

    async def ask(self, *words: str, body: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Ask a verb that gives one answer."""
        ...

    def follow(self, run_id: UUID, offset: int) -> AsyncGenerator[dict[str, Any]]:
        """A run's progress from an offset, then its verdict."""
        ...


class RunNotStarted(Exception):
    """Nothing was recorded and the host was not asked. ``code`` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class RunAsk:
    """One run an administrator asks for.

    Attributes:
        user_id: The administrator.
        origin: The discussion generation it is asked from; None outside any.
        server: The host.
        kind: Read, or act on approved commands.
        task: The person's own words, kept (encrypted) for the journal.
        prompt: What the CLI is given.
        wait_seconds: How long the caller waits for the outcome before the run
            is handed over.
        approved: The commands the administrator approved, exactly.
        session_id: A CLI session to resume; a new one when None.
    """

    user_id: UUID
    origin: ConversationOrigin | None
    server: DevOpsServer
    kind: DevOpsRunKind
    task: str
    prompt: str
    wait_seconds: float
    approved: tuple[str, ...] = ()
    session_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class RunOutcome:
    """What a run came to, for whoever asked.

    Attributes:
        run_id: The run.
        settled: False when the run goes on after its follower stopped waiting:
            its outcome will be told afterwards.
        status: The closed state; None while the run goes on.
        error_code: Why it failed.
        report: The CLI's final words.
        commands: Every command it tried.
        denied: The refused ones.
        refused_tools: Refused tools that were no command.
        session_id: The CLI session, to resume.
        duration_ms: Wall-clock time on the host.
        selftest: A self-test's measurement.
    """

    run_id: UUID
    settled: bool
    status: DevOpsRunStatus | None = None
    error_code: str | None = None
    report: str = ""
    commands: tuple[CommandOutcome, ...] = ()
    denied: tuple[DeniedCommand, ...] = ()
    refused_tools: tuple[str, ...] = ()
    session_id: UUID | None = None
    duration_ms: int | None = None
    selftest: SelfTest | None = None


def _failed(code: str) -> RunSettlement:
    return RunSettlement(status=DevOpsRunStatus.FAILED, error_code=code)


# Every series a close can write exists before its first close: a dashboard reads
# increases, and a series born with its first close would hide that close.
export_at_zero(
    devops_runs_closed_total,
    kind=sorted(kind.value for kind in DevOpsRunKind),
    status=sorted(
        status.value for status in DevOpsRunStatus if status.value not in UNSETTLED_STATUSES
    ),
)


def note_run_closed(kind: str, status: DevOpsRunStatus) -> None:
    """Count a close its writer made: the one door of the closes' counter.

    Called where the close was written and only when THAT statement closed the
    run — a follower whose run was taken over closes nothing, and counts nothing.

    Args:
        kind: What the run was for (``DevOpsRunKind``).
        status: The closed state.
    """
    devops_runs_closed_total.labels(kind=kind, status=status.value).inc()


def outcome_of(
    run_id: UUID,
    settlement: RunSettlement,
    verdict: GateVerdict | None,
    session_id: UUID | None = None,
) -> RunOutcome:
    """A closed run's outcome: its verdict's content, under the state it was closed with.

    Args:
        run_id: The run.
        settlement: What closed it.
        verdict: The host's verdict; None when the run was closed without one.
        session_id: The CLI session the run was started in — the one to resume
            when the verdict names none (a run cut before its last word).
    """
    if verdict is None:
        return RunOutcome(
            run_id=run_id,
            settled=True,
            status=settlement.status,
            error_code=settlement.error_code,
            session_id=session_id,
        )
    return RunOutcome(
        run_id=run_id,
        settled=True,
        status=settlement.status,
        error_code=settlement.error_code,
        report=verdict.report,
        commands=verdict.commands,
        denied=verdict.denied,
        refused_tools=verdict.refused_tools,
        session_id=verdict.session_id or session_id,
        duration_ms=verdict.duration_ms,
        selftest=verdict.selftest,
    )


def read_verdict(event: Mapping[str, Any]) -> GateVerdict | None:
    """A host's verdict line, or None when it is not one the API can read."""
    try:
        return GateVerdict.model_validate(dict(event))
    except ValidationError:
        return None


def gate_of(server: DevOpsServer, timeout_seconds: float | None = None) -> GatePort:
    """A host's gate.

    Args:
        server: The host.
        timeout_seconds: How long a connection and a one-answer verb may take;
            the deployment's setting by default. Only a verb that is itself long
            on the host (the CLI's update) asks for more.
    """
    allowed = (
        get_settings().devops_gate_timeout_seconds if timeout_seconds is None else timeout_seconds
    )
    return Gate(server.target(), timeout_seconds=allowed)


class DevOpsRunService:
    """Runs of the Claude CLI on a host."""

    def __init__(
        self,
        *,
        gate_for: Callable[[DevOpsServer], GatePort] = gate_of,
        sessions: SessionFactory = get_db_context,
    ) -> None:
        """Bind the service.

        Args:
            gate_for: How a host's gate is reached.
            sessions: A short transaction, committed when it is left.
        """
        self._gate_for = gate_for
        self._sessions = sessions

    async def run(self, ask: RunAsk, on_progress: Progress | None = None) -> RunOutcome:
        """Record a run, start it on its host and follow it for as long as the caller waits.

        Args:
            ask: The run.
            on_progress: Told each command the CLI starts, as it starts.

        Returns:
            The run's outcome — settled, or handed over when the wait ended first.

        Raises:
            RunNotStarted: No credential is set; nothing was recorded.
        """
        async with self._sessions() as db:
            credential = await read_credential(db)
        if credential is None:
            raise RunNotStarted(NO_CREDENTIAL)
        gate = self._gate_for(ask.server)
        run_id = uuid4()
        # Known before the host is asked, and recorded with the run: a run that never
        # reports — cut at its wall clock, or by the restart it ran — is resumed by it.
        session_id = ask.session_id or uuid4()
        held: dict[UUID, UUID] = {}
        try:
            followed = await self._until_it_is_known(
                gate, ask, run_id, session_id, credential, held, on_progress
            )
            if followed is None:
                return RunOutcome(run_id=run_id, settled=False, session_id=session_id)
            verdict: GateVerdict | None
            if isinstance(followed, GateVerdict):
                verdict, settlement = followed, followed.settlement()
            else:
                verdict, settlement = None, followed
            # The claim is given up only once the close is written: cancelled in
            # between, it is released below and recovery reads the verdict again.
            outcome = await self._close(
                run_id, held[run_id], settlement, verdict, session_id, ask.kind
            )
            held.pop(run_id, None)
            return outcome
        except asyncio.CancelledError:
            await write_through_cancellation(
                partial(self._release_all, dict(held), reason="cancelled"),
                attempts=_RELEASE_ATTEMPTS,
                label="devops_run_release",
            )
            raise

    async def _until_it_is_known(
        self,
        gate: GatePort,
        ask: RunAsk,
        run_id: UUID,
        session_id: UUID,
        credential: CliCredential,
        held: dict[UUID, UUID],
        on_progress: Progress | None,
    ) -> GateVerdict | RunSettlement | None:
        """Record, start and follow a run for as long as the caller waits.

        The wait bounds the WAITING alone: what it returns is written down by
        the caller, outside it.

        Returns:
            The host's verdict; the settlement that closes a run that did not
            start; None when the run was handed over — it goes on, on the host,
            or nobody can tell whether it started.
        """
        try:
            async with asyncio.timeout(ask.wait_seconds):
                held[run_id] = await self._record(ask, run_id, ask.kind, ask.task, session_id)
                started = await self._start(gate, ask, run_id, session_id, credential, held)
                if isinstance(started, RunSettlement):
                    return started
                if started:
                    await self._mark_running(run_id, held[run_id])
                    return await self._follow(gate, run_id, on_progress)
                reason = "start_unknown"
        except TimeoutError:
            reason = "wait_over"
        await self._release_all(held, reason=reason)
        return None

    async def _record(
        self, ask: RunAsk, run_id: UUID, kind: DevOpsRunKind, task: str, session_id: UUID | None
    ) -> UUID:
        async with self._sessions() as db:
            token = await DevOpsRunRepository(db).record(
                run_id=run_id,
                user_id=ask.user_id,
                # A self-test is told to nobody: it begins in no discussion.
                origin=ask.origin if kind is not DevOpsRunKind.SELFTEST else None,
                server=ask.server.name,
                kind=kind,
                task=task,
                session_id=session_id,
            )
        logger.info(
            "devops_run_recorded",
            run_id=str(run_id),
            server=ask.server.name,
            kind=kind.value,
            resumed=ask.session_id is not None,
            approved_count=len(ask.approved),
        )
        return token

    async def _mark_running(self, run_id: UUID, token: UUID) -> None:
        async with self._sessions() as db:
            await DevOpsRunRepository(db).mark_running(run_id, token)

    async def _start(
        self,
        gate: GatePort,
        ask: RunAsk,
        run_id: UUID,
        session_id: UUID,
        credential: CliCredential,
        held: dict[UUID, UUID],
    ) -> RunSettlement | bool:
        """Ask the host to start the run.

        Returns:
            True once the run is on the host; the settlement that closes a run
            that did not start; False when nobody can tell whether it did.
        """
        settings = get_settings()
        body = {
            "protocol": DEVOPS_GATE_PROTOCOL,
            "run_id": str(run_id),
            "prompt": ask.prompt,
            "model": settings.devops_claude_model,
            "effort": settings.devops_claude_effort,
            "timeout_seconds": settings.devops_command_timeout,
            "approved": list(ask.approved),
            "session": {"id": str(session_id), "resume": ask.session_id is not None},
            "credential": credential.for_gate(),
        }
        for self_tested in (False, True):
            try:
                await gate.ask("start", body=body)
            except GateRefusal as refusal:
                if refusal.code == _RUN_EXISTS:
                    return True
                if refusal.code != _SELFTEST_REQUIRED or self_tested:
                    return _failed(refusal.code)
                unproven = await self._self_test(gate, ask, credential, held)
                if unproven is not None:
                    return _failed(unproven)
                continue
            except GateUnreachable as failure:
                if failure.code in _NEVER_SENT:
                    return _failed(failure.code)
                return await self._whether_it_started(gate, run_id, failure.code)
            return True
        return _failed(_SELFTEST_REQUIRED)

    async def _whether_it_started(
        self, gate: GatePort, run_id: UUID, code: str
    ) -> RunSettlement | bool:
        """The start's answer was lost: the host says whether the run exists."""
        try:
            await gate.ask("result", str(run_id))
        except GateRefusal as refusal:
            return _failed(code) if refusal.code == _UNKNOWN_RUN else _failed(refusal.code)
        except GateUnreachable:
            return False
        return True

    async def self_test(
        self, *, user_id: UUID, server: DevOpsServer, wait_seconds: float
    ) -> RunOutcome:
        """Run a host's self-test now, for the administration screen.

        The same run of canaries a task waits for, with nothing behind it: kept
        as a run of its own, closed from what the host measured, and handed
        over — never cut — when the wait ends first.

        Args:
            user_id: The administrator who asks.
            server: The host.
            wait_seconds: How long the caller waits for the measurement.

        Returns:
            The self-test's outcome — settled, or handed over when the wait
            ended first: its result is then read in the runs' journal.

        Raises:
            RunNotStarted: No credential is set; nothing was recorded.
        """
        async with self._sessions() as db:
            credential = await read_credential(db)
        if credential is None:
            raise RunNotStarted(NO_CREDENTIAL)
        gate = self._gate_for(server)
        ask = RunAsk(
            user_id=user_id,
            origin=None,
            server=server,
            kind=DevOpsRunKind.SELFTEST,
            task="",
            prompt="",
            wait_seconds=wait_seconds,
        )
        run_id = uuid4()
        held: dict[UUID, UUID] = {}
        try:
            try:
                async with asyncio.timeout(wait_seconds):
                    followed = await self._self_test_until_it_is_known(
                        gate, ask, run_id, credential, held
                    )
            except TimeoutError:
                await self._release_all(held, reason="wait_over")
                return RunOutcome(run_id=run_id, settled=False)
            return await self._close_self_test(run_id, followed, held, server)
        except asyncio.CancelledError:
            await write_through_cancellation(
                partial(self._release_all, dict(held), reason="cancelled"),
                attempts=_RELEASE_ATTEMPTS,
                label="devops_run_release",
            )
            raise

    async def _self_test(
        self, gate: GatePort, ask: RunAsk, credential: CliCredential, held: dict[UUID, UUID]
    ) -> str | None:
        """Run the host's self-test before a task, kept as a run of its own.

        Returns:
            None once the host's rules are proven to hold. Else why nothing may
            run, said for what it is: the code that kept the test from starting
            (another task is running, the host is away), the failure of the
            test's own run (a refused credential fails the canaries too), or
            ``selftest_failed`` when it ran and a rule did not hold.
        """
        run_id = uuid4()
        async with asyncio.timeout(DEVOPS_SELFTEST_WAIT_SECONDS):
            followed = await self._self_test_until_it_is_known(gate, ask, run_id, credential, held)
        outcome = await self._close_self_test(run_id, followed, held, ask.server)
        passed = bool(outcome.selftest and outcome.selftest.passed)
        return None if passed else outcome.error_code or SELFTEST_FAILED

    async def _self_test_until_it_is_known(
        self,
        gate: GatePort,
        ask: RunAsk,
        run_id: UUID,
        credential: CliCredential,
        held: dict[UUID, UUID],
    ) -> GateVerdict | RunSettlement:
        """Record a self-test, ask the host for it and follow it to its verdict.

        Returns:
            The host's verdict, or the settlement that closes a self-test the
            host did not start.
        """
        held[run_id] = await self._record(ask, run_id, DevOpsRunKind.SELFTEST, "", None)
        body = {
            "protocol": DEVOPS_GATE_PROTOCOL,
            "run_id": str(run_id),
            "model": get_settings().devops_selftest_model,
            "credential": credential.for_gate(),
        }
        try:
            await gate.ask("selftest", body=body)
        except (GateRefusal, GateUnreachable) as failure:
            return _failed(failure.code)
        await self._mark_running(run_id, held[run_id])
        return await self._follow(gate, run_id, None)

    async def _close_self_test(
        self,
        run_id: UUID,
        followed: GateVerdict | RunSettlement,
        held: dict[UUID, UUID],
        server: DevOpsServer,
    ) -> RunOutcome:
        """Write a self-test's outcome down, then give its claim up."""
        verdict: GateVerdict | None
        if isinstance(followed, GateVerdict):
            verdict, settlement = followed, followed.settlement()
        else:
            verdict, settlement = None, followed
        outcome = await self._close(
            run_id, held[run_id], settlement, verdict, None, DevOpsRunKind.SELFTEST
        )
        held.pop(run_id, None)
        passed = bool(verdict and verdict.selftest and verdict.selftest.passed)
        logger.info("devops_selftest_done", run_id=str(run_id), server=server.name, passed=passed)
        return outcome

    async def _follow(
        self, gate: GatePort, run_id: UUID, on_progress: Progress | None
    ) -> GateVerdict | RunSettlement:
        """Follow a run to its verdict. Bounded by the caller's own wait, never here.

        A host that stops answering is asked again from where it was: the run
        may be restarting the very host it runs on.
        """
        offset = 0
        while True:
            try:
                async with aclosing(gate.follow(run_id, offset)) as events:
                    async for event in events:
                        kind = event.get("t")
                        if kind == "verdict":
                            return read_verdict(event) or _failed(ERROR_PROTOCOL)
                        if kind == "more":
                            break
                        if kind == "alive":
                            continue
                        offset += 1
                        if kind in _SHOWN and on_progress is not None:
                            _tell(on_progress, event)
                    else:
                        # The stream ended with neither a verdict nor a place to resume from.
                        raise GateUnreachable(CODE_PROTOCOL)
            except GateRefusal as refusal:
                if refusal.code == _UNKNOWN_RUN:
                    return RunSettlement(status=DevOpsRunStatus.LOST, error_code=_UNKNOWN_RUN)
                return _failed(refusal.code)
            except GateUnreachable as failure:
                logger.debug("devops_follow_retry", run_id=str(run_id), code=failure.code)
                await asyncio.sleep(DEVOPS_FOLLOW_RETRY_SECONDS)

    async def _close(
        self,
        run_id: UUID,
        token: UUID,
        settlement: RunSettlement,
        verdict: GateVerdict | None,
        session_id: UUID | None,
        kind: DevOpsRunKind,
    ) -> RunOutcome:
        """Close a run and record that its outcome is being handed to whoever asked.

        One transaction: a run closed here is never seen « closed and untold »
        by the pass that tells late outcomes.
        """
        async with self._sessions() as db:
            repository = DevOpsRunRepository(db)
            closed = await repository.settle(run_id, token, settlement)
            await repository.mark_delivered(run_id)
        if closed:
            note_run_closed(kind.value, settlement.status)
        logger.info(
            "devops_run_settled",
            run_id=str(run_id),
            status=settlement.status.value,
            error_code=settlement.error_code,
            commands_count=settlement.commands_count,
            denied_count=settlement.denied_count,
            duration_ms=settlement.duration_ms,
            closed_here=closed,
        )
        return outcome_of(run_id, settlement, verdict, session_id)

    async def _release_all(self, held: dict[UUID, UUID], *, reason: str) -> None:
        """Stop following every run this call still holds: they go on, on the host."""
        for run_id, token in list(held.items()):
            async with self._sessions() as db:
                await DevOpsRunRepository(db).release(run_id, token)
            held.pop(run_id, None)
            logger.info("devops_run_handed_over", run_id=str(run_id), reason=reason)


def _tell(on_progress: Progress, event: Mapping[str, Any]) -> None:
    """Tell a progress event; what shows progress never decides a run."""
    try:
        on_progress(event)
    except Exception as exc:
        logger.debug("devops_progress_not_told", error_type=type(exc).__name__)


__all__ = [
    "NO_CREDENTIAL",
    "SELFTEST_FAILED",
    "DevOpsRunService",
    "GatePort",
    "gate_of",
    "Progress",
    "RunAsk",
    "RunNotStarted",
    "RunOutcome",
    "note_run_closed",
    "outcome_of",
    "read_verdict",
]
