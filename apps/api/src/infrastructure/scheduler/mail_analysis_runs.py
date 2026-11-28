"""The inbox analysis' runs: one person served under ONE run, and the sweep that serves them.

A run is ONE act under its own id, inside its own accounting (``out_of_turn_spend``: every model
call of the run is recorded there — the executor hands each call this run's
``TokenTrackingCallback`` — billed to the person and committed after each mail) and its own
consultation collector: the read of the mailbox when it is due (``mail_analysis.sync``), then the
analysis of the mails due (``mail_analysis.executor``). What the run opened — the person's mail,
and what a brief read around it — is recorded in the consultation register, and the act is filed
ONCE in the decision register: answered when it read new mail or analysed one, interrupted when
a ceiling or the mailbox stopped it first, failed when it opened something and nothing came of
it. A run that opened nothing records and files nothing. A run that changed what the person's
panel shows says so on their channel (ADR-320): an open panel reads itself again, no tab polls.

The sweep serves every person with something to do (``due_people``), a page at a time, one
person at a time; the people whose run ended on its bound, or whose read left mails for the next,
are served again in further passes while the sweep's share of its interval lasts — every person
once per pass, so a whole inbox asked for never starves the others. A switched-off capability
(the deployment's ceiling or the operator's switch, read at every tick and before every person)
serves no one; one person's failure never stops the others.

Lives here, not in the domain: it reaches the agents' registers, and the assistant's own read
of the analysis makes ``agents`` import ``mail_analysis`` — the domain importing ``agents`` back
would close a cycle (the weather alerts' runs live here for the same reason).
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import UUID

import structlog

from src.core.config import settings
from src.core.constants import (
    MAIL_ANALYSIS_CLAIM_STALE_MINUTES,
    MAIL_ANALYSIS_SWEEP_BATCH_SIZE,
    MAIL_ANALYSIS_SWEEP_BUDGET_FRACTION,
)
from src.domains.mail_analysis.availability import analysis_available
from src.domains.mail_analysis.context import MAIL
from src.domains.mail_analysis.executor import Analysed, analyse_due
from src.domains.mail_analysis.preferences_repository import (
    DuePerson,
    MailAnalysisPreferencesRepository,
)
from src.domains.mail_analysis.sync import SyncOutcome, SyncRefused, sync_inbox
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.infrastructure.cache.user_channel import publish_to_user
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from src.infrastructure.observability.metrics_mail_analysis import (
    STEP_BRIEF,
    STEP_FAILED,
    STEP_SORT,
    STEP_SUCCEEDED,
    mail_analysis_reads_total,
    mail_analysis_runs_total,
    mail_analysis_steps_total,
)
from src.infrastructure.proactive.tracking import out_of_turn_spend

logger = structlog.get_logger(__name__)

#: The runs' label, decision route and consultation surface.
RUN_ROUTE: Final = "mail_analysis"
RUN_SURFACE: Final = "mail_analysis"
#: The person's channel event saying what their analysis panel shows changed (ADR-320).
MAIL_ANALYSIS_SIGNAL: Final = "mail_analysis"


def _now() -> datetime:
    """The runs' clock (one seam, so a test pins the hour without patching ``datetime``)."""
    return datetime.now(UTC)


def _monotonic() -> float:
    """The sweep's stopwatch (one seam: the event loop's own clock is never patched)."""
    return time.monotonic()


async def _available() -> bool:
    """Read both the deployment's ceiling and the operator's switch, at the act."""
    return await analysis_available()


@dataclass(frozen=True, slots=True)
class RunOutcome:
    """What one person's run did.

    Attributes:
        synced: The read of the mailbox: what it did, why it could not, or None when it was
            not due, the analysis is off, or another run holds it.
        analysed: What the analysis of the mails due did.
    """

    synced: SyncOutcome | SyncRefused | None
    analysed: Analysed

    @property
    def read_mail(self) -> bool:
        """Whether the read listed new mail (the headers of mails new to the rows)."""
        return isinstance(self.synced, SyncOutcome) and self.synced.read > 0

    @property
    def more_to_read(self) -> bool:
        """Whether the read left new mails for the next one."""
        return isinstance(self.synced, SyncOutcome) and self.synced.more_to_read

    @property
    def more(self) -> bool:
        """Whether the person has more to do at once: mails left to read, or to analyse."""
        return self.more_to_read or self.analysed.more

    @property
    def done_something(self) -> bool:
        """Whether the run read new mail or analysed one."""
        return self.read_mail or bool(self.analysed.sorted or self.analysed.briefed)

    @property
    def shown_changed(self) -> bool:
        """Whether what the panel shows may have changed: its read — when it was made, or why
        it was not; a read the person's « Refresh » asked ends the « reading » it shows, even
        when it finds nothing new —, rows added, gone or back, mails analysed, failed or found
        gone."""
        if self.synced is not None:
            return True
        analysed = self.analysed
        return bool(
            analysed.sorted
            or analysed.briefed
            or analysed.gone
            or analysed.sort_failed
            or analysed.brief_failed
            or analysed.read_failed
            or analysed.defects
        )

    @property
    def label(self) -> str:
        """The run's outcome, as the metric counts it."""
        if self.analysed.stopped == "ceiling":
            return "paused"
        if self.analysed.sorted or self.analysed.briefed:
            return "analysed"
        if self.analysed.stopped == "mailbox" or isinstance(self.synced, SyncRefused):
            return "mailbox"
        return "read" if self.read_mail else "idle"


def _opened(outcome: RunOutcome) -> frozenset[str]:
    """The register's sections the run opened: new mail listed, and the analysis' reads."""
    return outcome.analysed.opened | ({MAIL} if outcome.read_mail else frozenset())


async def run_mail_analysis(user_id: UUID, *, read_due: bool = True) -> RunOutcome:
    """Serve one person once, under a run of its own (see the module).

    Args:
        user_id: The person.
        read_due: Whether their mailbox is to be read before the analysis.

    Returns:
        What the run did.
    """
    run_id = f"{RUN_ROUTE}_{uuid.uuid4().hex[:12]}"
    started = time.perf_counter()
    async with (
        consultation_collector(run_id),
        out_of_turn_spend(run_id, user_id, RUN_ROUTE) as tracker,
    ):
        synced = await sync_inbox(user_id, now=_now()) if read_due else None
        analysed = await analyse_due(
            user_id,
            tokens=TokenTrackingCallback(tracker, run_id),
            spent=tracker.commit,
            clock=_now,
        )
        outcome = RunOutcome(synced, analysed)
        opened = _opened(outcome)
        if opened:
            _record(user_id, run_id, opened=opened, failed=analysed.unread, started=started)
    if opened:
        await _file_act(user_id=user_id, run_id=run_id, outcome=outcome)
    if outcome.shown_changed:
        await _tell_panel(user_id)
    _count(outcome)
    return outcome


async def _tell_panel(user_id: UUID) -> None:
    """Tell the person's open tabs their panel changed, so an open one reads it again. Never
    raises: a tab that missed it reads the panel when the person comes back to it."""
    try:
        await publish_to_user(user_id, {"type": MAIL_ANALYSIS_SIGNAL})
    except Exception as exc:  # noqa: BLE001 - observing never breaks the observed
        logger.debug("mail_analysis_signal_failed", error_type=type(exc).__name__)


def _record(
    user_id: UUID, run_id: str, *, opened: frozenset[str], failed: frozenset[str], started: float
) -> None:
    """Tell the register what the run read of the person's data. Never raises."""
    try:
        record_surface_consultations(
            surface=RUN_SURFACE,
            user_id=user_id,
            run_id=run_id,
            opened=sorted(opened),
            failed=sorted(failed & opened),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
    except Exception as exc:  # noqa: BLE001 - observing never breaks the observed
        logger.debug("mail_analysis_consultation_not_recorded", error_type=type(exc).__name__)


async def _file_act(*, user_id: UUID, run_id: str, outcome: RunOutcome) -> None:
    """File the act the run's consultations and spend belong to, once. Never raises."""
    try:
        from src.domains.agents.effects.decision_recorder import record_decision_once
        from src.domains.agents.effects.decisions import out_of_turn_decision
        from src.domains.agents.effects.models import DecisionOutcome

        decision = out_of_turn_decision(
            run_id=run_id, user_id=user_id, thread_id=run_id, source="scheduled"
        )
        if outcome.done_something:
            decision.outcome = DecisionOutcome.ANSWERED
        elif outcome.analysed.stopped is not None:
            decision.outcome = DecisionOutcome.INTERRUPTED
        else:
            decision.outcome = DecisionOutcome.FAILED
        decision.route = RUN_ROUTE
        await record_decision_once(decision)
    except Exception as exc:  # noqa: BLE001 - observing never breaks the observed
        logger.warning(
            "mail_analysis_decision_not_recorded", run_id=run_id, error_type=type(exc).__name__
        )


def _count(outcome: RunOutcome) -> None:
    """Count the run, its steps and its read (closed vocabularies only)."""
    mail_analysis_runs_total.labels(outcome=outcome.label).inc()
    analysed = outcome.analysed
    steps = (
        (STEP_SORT, STEP_SUCCEEDED, analysed.sorted),
        (STEP_SORT, STEP_FAILED, analysed.sort_failed),
        (STEP_BRIEF, STEP_SUCCEEDED, analysed.briefed),
        (STEP_BRIEF, STEP_FAILED, analysed.brief_failed),
        ("read", "failed", analysed.read_failed),
        ("read", "gone", analysed.gone),
        ("defect", "failed", analysed.defects),
    )
    for step, result, count in steps:
        if count:
            mail_analysis_steps_total.labels(step=step, outcome=result).inc(count)
    if isinstance(outcome.synced, SyncOutcome):
        mail_analysis_reads_total.labels(
            outcome="read" if outcome.read_mail else "nothing_new"
        ).inc()
    elif isinstance(outcome.synced, SyncRefused):
        mail_analysis_reads_total.labels(outcome=outcome.synced.code).inc()


async def _serve(person: DuePerson) -> RunOutcome | None:
    """One person's run; None when the capability closed meanwhile or the run failed."""
    if not await _available():
        mail_analysis_runs_total.labels(outcome="switched_off").inc()
        return None
    try:
        return await run_mail_analysis(person.user_id, read_due=person.read_due)
    except Exception as exc:  # noqa: BLE001 - one person never stops the sweep
        mail_analysis_runs_total.labels(outcome="error").inc()
        logger.exception(
            "mail_analysis_sweep_person_failed",
            user_id=str(person.user_id),
            error_type=type(exc).__name__,
        )
        return None


async def _pass(people: Sequence[DuePerson], *, until: float | None = None) -> list[DuePerson]:
    """Serve each person once; the ones with more to do at once, for the next pass.

    Args:
        people: Whom to serve, in order.
        until: The stopwatch reading past which no one more is served (a pass after the
            first): the others stay due, for the next sweep.

    Returns:
        The people with more to do at once.
    """
    again: list[DuePerson] = []
    for person in people:
        if until is not None and _monotonic() >= until:
            break
        outcome = await _serve(person)
        if outcome is not None and outcome.more:
            again.append(DuePerson(user_id=person.user_id, read_due=outcome.more_to_read))
    return again


async def _first_pass() -> list[DuePerson]:
    """Serve every person with something to do, one page at a time."""
    again: list[DuePerson] = []
    after: UUID | None = None
    while True:
        now = _now()
        async with get_db_context() as db:
            page = await MailAnalysisPreferencesRepository(db).due_people(
                now=now,
                poll_before=now - timedelta(minutes=settings.mail_analysis_poll_minutes),
                stale_before=now - timedelta(minutes=MAIL_ANALYSIS_CLAIM_STALE_MINUTES),
                after=after,
                limit=MAIL_ANALYSIS_SWEEP_BATCH_SIZE,
            )
        if not page:
            return again
        again += await _pass(page)
        after = page[-1].user_id


async def run_mail_analysis_sweep() -> None:
    """Serve every person with something to do, then again those with more, while time lasts."""
    if not await _available():
        logger.info("mail_analysis_sweep_switched_off")
        return
    budget = (
        settings.mail_analysis_sweep_interval_minutes * 60 * MAIL_ANALYSIS_SWEEP_BUDGET_FRACTION
    )
    deadline = _monotonic() + budget
    again = await _first_pass()
    while again and _monotonic() < deadline:
        again = await _pass(again, until=deadline)


__all__ = [
    "MAIL_ANALYSIS_SIGNAL",
    "RUN_ROUTE",
    "RUN_SURFACE",
    "RunOutcome",
    "run_mail_analysis",
    "run_mail_analysis_sweep",
]
