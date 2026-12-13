"""Closing the runs nobody follows any more, from the host's own verdict (ADR-408).

A run goes on, on its host, whatever happens to the worker that was following
it: the person stopped the turn, the tool's wait ended, or the action restarted
LIA itself. Such a run is taken over here in two cases only, never on an age
(ADR-378): its follower RELEASED it, or its follower's boot is attested gone by
PostgreSQL (``worker_liveness.dead_boots``) for a claim the server attested.

The host is then asked once what became of the run:

- a verdict closes it;
- « still running » releases it again — the next pass asks again;
- « unknown here » closes it as lost: it never started, and that is said;
- a host that does not answer releases it too. Nothing is inferred from its
  silence: the run stays open until the host says, or an operator does.

A run whose host is no longer declared is left exactly as it is: nobody here
can ask about it.

What no pass will ever close — a host gone for good or no longer declared, a
follower gone while the server could not attest it — is closed by an
administrator's decision (``close_by_operator``), which never goes against what
can still be known.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Literal
from uuid import UUID

import structlog

from src.core.constants import DEVOPS_ABANDONED_CODE
from src.core.orphan_work import OrphanWork
from src.domains.devops.models import UNSETTLED_STATUSES, DevOpsRunStatus
from src.domains.devops.repository import DevOpsRunRepository, RunSettlement
from src.domains.devops.servers import DevOpsServer, ServerRegistry, configured_servers
from src.domains.devops.service import GatePort, gate_of, note_run_closed, read_verdict
from src.domains.devops.verdict import ERROR_PROTOCOL
from src.infrastructure.database.session import get_db_context
from src.infrastructure.database.worker_liveness import (
    SessionFactory,
    dead_boots,
    note_orphan_work_recovered,
)
from src.infrastructure.devops.gate import GateRefusal, GateUnreachable

logger = structlog.get_logger(__name__)

_UNKNOWN_RUN = "unknown_run"
#: The host says the run is still going: its verdict will come.
_STILL_RUNNING: Final = "running"

#: What a host says became of a run: what closes it, that it is still going, or
#: nothing (it did not answer, or refused to say).
HostSays = RunSettlement | Literal["running"] | None


class OperatorClose(StrEnum):
    """What an administrator's decision to close an open run came to."""

    #: Closed from what its host said: a verdict, or « unknown here ».
    CLOSED = "closed"
    #: Closed with no result: its host could not be asked.
    ABANDONED = "abandoned"
    #: Left open: its host says it is still running.
    RUNNING = "running"
    #: Left open: a worker follows it and nothing attests that worker is gone — it
    #: lives, or its death cannot be attested from here yet.
    FOLLOWED = "followed"
    #: Nothing to close: no open run of this id.
    NOT_OPEN = "not_open"


async def _ask_the_host(gate: GatePort, run_id: UUID) -> HostSays:
    """What the host says became of a run; None while it does not say."""
    try:
        answer = await gate.ask("result", str(run_id))
    except GateRefusal as refusal:
        if refusal.code == _UNKNOWN_RUN:
            return RunSettlement(status=DevOpsRunStatus.LOST, error_code=_UNKNOWN_RUN)
        logger.warning("devops_recovery_refused", run_id=str(run_id), code=refusal.code)
        return None
    except GateUnreachable as failure:
        logger.info("devops_recovery_host_silent", run_id=str(run_id), code=failure.code)
        return None
    if answer.get("t") == "pending":
        return _STILL_RUNNING
    if answer.get("t") != "verdict":
        return None
    verdict = read_verdict(answer)
    if verdict is None:
        return RunSettlement(status=DevOpsRunStatus.FAILED, error_code=ERROR_PROTOCOL)
    return verdict.settlement()


async def _asked(gate: GatePort, run_id: UUID, token: UUID, sessions: SessionFactory) -> HostSays:
    """Ask the host about a run this worker just took; a broken ask gives the claim back.

    Whoever asks stays alive: a claim it kept after a failure nobody foresaw
    would be followed by nobody and taken over by nobody.
    """
    try:
        return await _ask_the_host(gate, run_id)
    except Exception:
        async with sessions() as db:
            await DevOpsRunRepository(db).release(run_id, token)
        raise


async def _take_and_close(
    run_id: UUID,
    *,
    dead: frozenset[UUID],
    orphaned: bool,
    registry: ServerRegistry,
    gate_for: Callable[[DevOpsServer], GatePort],
    sessions: SessionFactory,
) -> bool:
    """Take one run over, ask its host, close or release it. No session spans the ask."""
    async with sessions() as db:
        repository = DevOpsRunRepository(db)
        run = await repository.get_by_id(run_id)
        server = registry.named(run.server) if run is not None else None
        if run is None or server is None:
            return False
        kind = run.kind
        token = await repository.take_over(run_id, dead=dead)
    if token is None:
        return False
    if orphaned:
        note_orphan_work_recovered(OrphanWork.DEVOPS_RUN, count=1, run_id=str(run_id))
    settlement = await _asked(gate_for(server), run_id, token, sessions)
    async with sessions() as db:
        repository = DevOpsRunRepository(db)
        if not isinstance(settlement, RunSettlement):
            await repository.release(run_id, token)
            return False
        closed = await repository.settle(run_id, token, settlement)
    if closed:
        note_run_closed(kind, settlement.status)
    logger.info(
        "devops_run_recovered",
        run_id=str(run_id),
        status=settlement.status.value,
        error_code=settlement.error_code,
        orphaned=orphaned,
    )
    return closed


async def settle_abandoned_runs(
    *,
    gate_for: Callable[[DevOpsServer], GatePort] = gate_of,
    sessions: SessionFactory = get_db_context,
    servers: ServerRegistry | None = None,
) -> int:
    """Close every run nobody follows whose host can say what became of it.

    Args:
        gate_for: How a host's gate is reached.
        sessions: A short transaction, committed when it is left.
        servers: The declared hosts; the deployment's by default.

    Returns:
        How many runs this pass closed.
    """
    registry = servers if servers is not None else configured_servers()
    async with sessions() as db:
        waiting = await DevOpsRunRepository(db).without_a_living_follower_here()
        dead = await dead_boots(db, {boot for _, boot in waiting if boot is not None})
    closed = 0
    for run_id, boot in waiting:
        if boot is not None and boot not in dead:
            continue
        try:
            closed += await _take_and_close(
                run_id,
                dead=dead,
                orphaned=boot is not None,
                registry=registry,
                gate_for=gate_for,
                sessions=sessions,
            )
        except Exception as failure:
            # One run's broken pass must not starve the others: it is asked again.
            logger.error(
                "devops_recovery_failed", run_id=str(run_id), error_type=type(failure).__name__
            )
    return closed


#: What closes a run nobody can speak for: no result, and the record says who decided.
_ABANDONED: Final = RunSettlement(status=DevOpsRunStatus.LOST, error_code=DEVOPS_ABANDONED_CODE)


@dataclass(frozen=True, slots=True)
class _Taken:
    """An open run an operator's decision took.

    Attributes:
        token: The claim the decision holds.
        server: Where it ran; None when that host is no longer declared.
        kind: What it was for (``DevOpsRunKind``).
    """

    token: UUID
    server: DevOpsServer | None
    kind: str


async def _take_for_operator(
    run_id: UUID, registry: ServerRegistry, sessions: SessionFactory
) -> _Taken | OperatorClose:
    """Take an open run nobody alive follows — or say why the decision leaves it alone."""
    async with sessions() as db:
        repository = DevOpsRunRepository(db)
        run = await repository.get_by_id(run_id)
        if run is None or run.status not in UNSETTLED_STATUSES:
            return OperatorClose.NOT_OPEN
        boot = run.follower_boot_id
        # A follower is gone when the one door attests it (ADR-378), for an operator as
        # for a pass. The taking is ONE conditional statement: a follower that lives, or
        # whose death cannot be attested from this worker right now, keeps its run.
        gone = await dead_boots(db, {boot}) if boot is not None else frozenset()
        token = await repository.take_over(run_id, dead=gone, by_operator=True)
        if token is None:
            # Followed by a worker nothing attests gone — or closed, or taken, meanwhile.
            await db.refresh(run)
            still_open = run.status in UNSETTLED_STATUSES
            return OperatorClose.FOLLOWED if still_open else OperatorClose.NOT_OPEN
        return _Taken(token, registry.named(run.server), run.kind)


async def close_by_operator(
    run_id: UUID,
    *,
    gate_for: Callable[[DevOpsServer], GatePort] = gate_of,
    sessions: SessionFactory = get_db_context,
    servers: ServerRegistry | None = None,
) -> OperatorClose:
    """Close, by an administrator's decision, a run no pass will ever close.

    The regular pass leaves three kinds of run open for good: one whose host no
    longer answers, one whose host is no longer declared, and one whose follower
    is gone but had taken its claim while the server could not attest it
    (ADR-378: what is unattested waits for an operator). The decision never
    goes against what can still be known. A follower's death is judged at the
    one door, like every other (``dead_boots``): alive, or not attestable from
    this worker right now, it keeps its run — the decision stands in for the
    claim's missing attestation, never for the death's. A host that can be
    asked is asked, and its answer closes the run — or leaves it open while it
    says the run is still going. Only a run nobody can speak for is closed
    without a result, and the record says so.

    Args:
        run_id: The run.
        gate_for: How a host's gate is reached.
        sessions: A short transaction, committed when it is left.
        servers: The declared hosts; the deployment's by default.

    Returns:
        What the decision came to.
    """
    registry = servers if servers is not None else configured_servers()
    taken = await _take_for_operator(run_id, registry, sessions)
    if isinstance(taken, OperatorClose):
        return taken
    said: HostSays = None
    if taken.server is not None:
        said = await _asked(gate_for(taken.server), run_id, taken.token, sessions)
    if said == _STILL_RUNNING:
        async with sessions() as db:
            await DevOpsRunRepository(db).release(run_id, taken.token)
        return OperatorClose.RUNNING
    answered = isinstance(said, RunSettlement)
    settlement = said if isinstance(said, RunSettlement) else _ABANDONED
    async with sessions() as db:
        closed = await DevOpsRunRepository(db).settle(run_id, taken.token, settlement)
    if not closed:
        return OperatorClose.FOLLOWED
    note_run_closed(taken.kind, settlement.status)
    logger.warning(
        "devops_run_closed_by_operator",
        run_id=str(run_id),
        status=settlement.status.value,
        error_code=settlement.error_code,
        host_answered=answered,
    )
    return OperatorClose.CLOSED if answered else OperatorClose.ABANDONED


__all__ = ["OperatorClose", "close_by_operator", "settle_abandoned_runs"]
