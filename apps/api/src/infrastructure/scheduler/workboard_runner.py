"""The sweep that lets LIA run a ticket alone (ADR-276, lot 2).

One tick does three things, in this order and for a reason:

1. **housekeeping** — retire the claims a dead worker still holds, and delete
   the hidden transcripts of tickets closed past the retention window. Both are
   bounded statements. An unknown result is shown as interrupted and is never
   offered again without the person's explicit retry.
2. **claim ONE ticket** — ``FOR UPDATE SKIP LOCKED`` plus a conditional
   ``UPDATE`` in the same transaction, committed before any work starts. One at
   a time on purpose: a worker that claimed five and was killed would strand
   five.
3. **run it, then settle from an EXPLICIT result** — never from the absence of
   an exception.

The three refusals a claimed ticket can meet are NOT failures and never settle
as one (ADR-272's logging rule): an inactive account, a quota ceiling, and a
conversation that is busy. The first is permanent, so the run settles ``failed``
with a typed code and the ticket waits for the person; the other two RELEASE the
claim, give the run back to the ticket's lifetime budget, and log « skipped ».

Two properties are load-bearing:

- **the settle quotes its run.** ``last_run_id`` is the claim's owner token, so
  a person who moved the ticket while the run was in flight WINS and the late
  settle writes nothing (the fencing rule every durable claim owes).
- **the session is not held across the run.** The claim is committed and the
  session closed before the pipeline starts; a run lasts minutes and a database
  connection held that long is a connection nobody else can have.
"""

from __future__ import annotations

import asyncio
import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import structlog

from src.core.config import settings
from src.core.constants import (
    WORKBOARD_RUN_RETRY_DELAY_SECONDS,
    WORKBOARD_RUN_SESSION_PREFIX,
)
from src.core.conversation_execution import ExecutionRevoked
from src.core.i18n import normalize_language
from src.core.time_utils import now_utc
from src.domains.agents.api.run_origin import ApprovedDraft, RunOrigin
from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.domains.agents.effects.digest import drafts_digest
from src.domains.agents.utils.helpers import generate_run_id
from src.domains.workboard.brief import build_ticket_brief
from src.domains.workboard.constants import (
    NOTIFICATION_TASK_TYPE,
    RUN_ORIGIN_KIND,
    ActorKind,
    AssigneeKind,
    RunError,
    RunOutcome,
    TicketEventKind,
    TicketStatus,
)
from src.domains.workboard.contract import ContractVerdict
from src.domains.workboard.history import holder_fields
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.notifications import (
    WorkboardEvent,
    board_url,
    intent_url,
    notification_body,
    notification_metadata,
    recipients_for,
    ticket_url,
)
from src.domains.workboard.repository import KEEP_PENDING_ACTION, WorkboardRepository
from src.infrastructure.async_utils import finish_owned_task
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_workboard import (
    lia_hidden_run_bytes,
    lia_hidden_run_rows,
    workboard_notifications_total,
    workboard_run_duration_seconds,
    workboard_runs_total,
)
from src.infrastructure.scheduler.out_of_turn_run import (
    RunOutcome as StreamOutcome,
)
from src.infrastructure.scheduler.out_of_turn_run import (
    RunResult,
    StreamRequest,
    clear_question_of_run,
    resolve_run_context,
    stream_instruction,
    unattended_turn_seconds,
    worst_case_run_seconds,
)
from src.infrastructure.scheduler.workboard_contract import (
    ContractRun,
    agreed_contract,
    check_contract,
    contract_check_bound_seconds,
    contract_history,
    contract_run_of,
    cut_check,
    settle_with_contract,
)
from src.infrastructure.scheduler.workboard_settle_plan import (
    HANDED_BACK_STATUSES,
    STOPPED_ON_A_QUESTION,
    SettlePlan,
    plan_settle,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)

#: Prometheus label of this spending layer (ADR-272): every model call a sweep
#: makes answers to the account's ceiling AND to the instance's.
SPEND_LAYER = "workboard_runner"


@dataclass(frozen=True)
class ClaimedRun:
    """A ticket taken for a run, and everything the run needs afterwards.

    Attributes:
        ticket_id: What is being run.
        holder_id: The account the run executes on — its tools, its quota, its
            conversation. NULL assignees resolve to the owner before this.
        run_id: The id the turn files everything under: the three ADR-263
            registers, the token logs, the hidden rows and the ticket.
        language: Backend-canonical code the answer comes back in.
        timezone: IANA zone of the holder.
        display_name: What the assistant calls them.
        display_mode: ``cards`` | ``html`` | ``html_cards`` | ``markdown``.
        brief: The instruction, composed from the OWNER's words only.
        claimed_at: When the claim landed — the start of what
            ``workboard_run_duration_seconds`` measures. Taken from the claim
            rather than from the tick, because the gates and the brief happen
            in between and a duration that included them would describe the
            sweep instead of the run.
        approved_draft: The action the person approved on the ticket, by
            identity, when this run is its replay (lot 7); None otherwise.
        execution_mode: ``pipeline`` or ``react`` — the TICKET's own choice.
    """

    ticket_id: uuid.UUID
    holder_id: uuid.UUID
    run_id: str
    language: str
    timezone: str
    display_name: str
    display_mode: str
    brief: str
    claimed_at: datetime
    execution_mode: str
    approved_draft: ApprovedDraft | None = None
    #: The ticket's contract « Terminé quand… », checked once the run ends (lot 29b).
    contract: ContractRun | None = None


def _approved_draft_of(ticket: WorkboardTicket) -> ApprovedDraft | None:
    """The action the person approved on this ticket, by identity.

    Args:
        ticket: The claimed row.

    Returns:
        The identity the HITL node will let through, or None.
    """
    pending = ticket.pending_action or {}
    if not pending.get("approved"):
        return None
    batch = pending.get("batch") or []
    contents = (
        [dict(item.get("draft_content") or {}) for item in batch]
        if batch
        else [dict(pending.get("draft_content") or {})]
    )
    return ApprovedDraft(
        draft_type=str(pending.get("draft_type") or ""),
        digest=drafts_digest(contents),
    )


def _attempt_bound_seconds() -> int:
    """How long one attempt of a ticket may last, read by its run and its reaper.

    Returns:
        The bound, in seconds.
    """
    return unattended_turn_seconds(settings.workboard_run_timeout_seconds)


def _worst_case_seconds() -> int:
    """How long a legitimate run may hold its claim, on this deployment.

    Reads the attempt's bound and the retry pause through ONE derivation, so the
    reaper cannot free a ticket a live worker is still running — which would
    put two runs on it, spending twice and possibly acting twice. The check of a
    contract runs inside the claim, after the turn (lot 29b): its bound is part of it.
    """
    return worst_case_run_seconds(
        _attempt_bound_seconds(),
        settings.workboard_run_max_attempts,
        WORKBOARD_RUN_RETRY_DELAY_SECONDS,
    ) + math.ceil(contract_check_bound_seconds())


async def _housekeeping(db: AsyncSession, now: datetime) -> None:
    """Release stranded claims and drop transcripts past retention.

    Both are bounded statements over indexed predicates, and both run on every
    tick rather than on a schedule of their own: a second timer is a second
    thing to notice has stopped.

    Args:
        db: The tick's session.
        now: The tick's instant.
    """
    repository = WorkboardRepository(db)
    reaped = await repository.reap_stale_claims(
        older_than=now - timedelta(seconds=_worst_case_seconds())
    )
    purged = await repository.purge_hidden_rows(
        closed_before=now - timedelta(days=settings.workboard_hidden_rows_retention_days)
    )
    if reaped or purged:
        logger.info("workboard_housekeeping", reaped_claims=reaped, purged_rows=purged)
    # The volume the owner asked to WATCH rather than assume (D3b). Published
    # every tick, from the same pass that bounds it — a gauge fed by a separate
    # timer is a second thing to notice has stopped.
    rows, size_bytes = await repository.hidden_volume()
    lia_hidden_run_rows.set(rows)
    lia_hidden_run_bytes.set(size_bytes)


async def _claim_and_prepare(db: AsyncSession, now: datetime) -> ClaimedRun | None:
    """Take the next ticket and answer whether it may actually run.

    Commit the claim before any remote gate. Account and quota refusals close
    that owned claim; graph occupancy and pending questions are checked by
    the common admission door immediately before the turn.

    Args:
        db: The tick's session.
        now: The tick's instant.

    Returns:
        The prepared run, or None when nothing was claimable or the claim was
        given straight back.
    """
    repository = WorkboardRepository(db)
    offered = (
        (
            await db.execute(
                repository.claimable_stmt(
                    now,
                    max_runs=settings.workboard_max_runs_per_ticket,
                    max_attempts=settings.workboard_run_max_attempts,
                )
            )
        )
        .scalars()
        .first()
    )
    if offered is None:
        return None
    run_id = generate_run_id()
    ticket = await repository.claim_ticket(offered, run_id=run_id, now=now)
    if ticket is None:
        # Somebody claimed it between the scan and the write. Nothing to undo.
        return None
    ticket_id = ticket.id
    try:
        await db.commit()
        return await _prepare_claimed(repository, ticket, run_id=run_id, now=now)
    except Exception, asyncio.CancelledError:

        async def close_preparation() -> None:
            await db.rollback()
            await _abandon_claim(ticket_id, run_id)

        await finish_owned_task(asyncio.create_task(close_preparation()))
        raise


async def _prepare_claimed(
    repository: WorkboardRepository, ticket: WorkboardTicket, *, run_id: str, now: datetime
) -> ClaimedRun | None:
    """Check the claimed ticket's account and quota, then build its brief.

    Args:
        repository: The tick's repository.
        ticket: The claimed row.
        run_id: The claim's owner token.
        now: The tick's instant.

    Returns:
        The prepared run, or None when a gate refused it.
    """
    from src.domains.usage_limits.service import UsageLimitService

    holder = ticket.effective_assignee_id
    context = await resolve_run_context(repository.db, holder)
    if context is None:
        # Permanent, and nothing here can fix it: the ticket keeps its column
        # and says why, rather than being offered again every minute.
        await repository.settle_run(
            ticket_id=ticket.id,
            run_id=run_id,
            status=TicketStatus.IN_PROGRESS.value,
            outcome=RunOutcome.FAILED.value,
            now=now,
            error=RunError.ASSIGNEE_INACTIVE.value,
        )
        return None
    # The quota gate reads Redis and owns its SQL reads. Release this claim's
    # connection first; the committed owner token protects its later writes.
    await repository.db.commit()
    if await UsageLimitService.is_user_blocked_for_llm(holder, layer=SPEND_LAYER):
        await _release(
            repository,
            ticket_id=ticket.id,
            run_id=run_id,
            outcome=RunOutcome.SKIPPED_QUOTA,
            now=now,
            retry_after=now + timedelta(minutes=settings.workboard_quota_retry_minutes),
        )
        return None
    brief = await build_ticket_brief(repository, ticket, language=context.language)
    return ClaimedRun(
        ticket_id=ticket.id,
        holder_id=holder,
        run_id=run_id,
        language=context.language,
        timezone=context.timezone,
        display_name=context.display_name,
        display_mode=context.display_mode,
        brief=brief,
        claimed_at=now,
        execution_mode=ticket.execution_mode,
        approved_draft=_approved_draft_of(ticket),
        contract=contract_run_of(ticket),
    )


async def _release(
    repository: WorkboardRepository,
    *,
    ticket_id: uuid.UUID,
    run_id: str,
    outcome: RunOutcome,
    now: datetime,
    retry_after: datetime | None = None,
) -> None:
    """Give a claim back, and say so as « skipped » rather than « failed ».

    Args:
        repository: The tick's repository.
        ticket_id: The ticket.
        run_id: The claim's owner token.
        outcome: ``skipped_quota`` or ``skipped_busy``.
        now: The tick's instant.
        retry_after: Not before this instant, on a quota back-off.
    """
    await repository.release_claim(
        ticket_id=ticket_id,
        run_id=run_id,
        outcome=outcome.value,
        now=now,
        retry_after=retry_after,
    )
    workboard_runs_total.labels(outcome=outcome.value).inc()
    logger.info(
        "workboard_run_skipped",
        ticket_id=str(ticket_id),
        run_id=run_id,
        reason=outcome.value,
        retry_after=retry_after.isoformat() if retry_after else None,
    )


async def _run(prepared: ClaimedRun) -> RunResult | None:
    """Drive the turn under the shared durable account admission.

    Returns None when the thread is already carrying a live run: a person
    typing in the chat owns their conversation, and a ticket can wait a minute.

    Args:
        prepared: The claimed run.

    Returns:
        What the turn produced, or None when the thread was busy.
    """
    request = StreamRequest(
        user_id=prepared.holder_id,
        prompt=prepared.brief,
        session_id=f"{WORKBOARD_RUN_SESSION_PREFIX}{prepared.ticket_id}",
        language=prepared.language,
        timezone=prepared.timezone,
        display_name=prepared.display_name,
        display_mode=prepared.display_mode,
        timeout_seconds=_attempt_bound_seconds(),
        max_attempts=settings.workboard_run_max_attempts,
        retry_delay_seconds=WORKBOARD_RUN_RETRY_DELAY_SECONDS,
        origin=RunOrigin(
            kind=RUN_ORIGIN_KIND,
            ticket_id=str(prepared.ticket_id),
            run_id=prepared.run_id,
            # A ticket can carry a draft to the person, so the gate lets the
            # run BUILD the confirmation instead of refusing it (lot 7).
            can_carry_draft=True,
            approved_draft=prepared.approved_draft,
        ),
        run_id=prepared.run_id,
        # The TICKET's own choice (react by default), never the chat's toggle
        # and never a deployment switch: the person may change it at any point
        # of the ticket's life, and the next run reads what it says.
        execution_mode=prepared.execution_mode,
    )

    async def announce() -> None:
        await _announce_start(prepared)

    result = await stream_instruction(request, before_run=announce)
    return (
        None if result.outcome in {StreamOutcome.BUSY, StreamOutcome.PENDING_QUESTION} else result
    )


async def _settle(
    db: AsyncSession,
    prepared: ClaimedRun,
    result: RunResult,
    verdict: ContractVerdict | None = None,
) -> SettlePlan | None:
    """Write what the run produced, on the ticket it belongs to.

    The comment and the event are written ONLY when the settle landed: a run
    that lost its ticket to a person who moved it must not leave a comment
    about work on a column they closed.

    Args:
        db: A fresh session — the run's own was closed before it started.
        prepared: The claimed run.
        result: What the turn produced.
        verdict: The check of the ticket's contract, when the run was checked.

    Returns:
        What was written, for the caller to notify about once it is committed;
        None when the settle lost the ticket and nothing was written.
    """
    repository = WorkboardRepository(db)
    if result.outcome is StreamOutcome.QUOTA_BLOCKED:
        # A ceiling refused the call, so the turn generated nothing: the claim
        # goes BACK the way the pre-check's own refusal returns it, with the
        # same back-off. Settling it would burn one of the ticket's ten runs
        # and tell the person LIA stumbled — a quota refusal is not a
        # generation failure (ADR-272), and until 2026-09-10 this path read it
        # as « LIA answered nothing » because the stream's error chunk was
        # dropped before anyone could see it.
        now = now_utc()
        await _release(
            repository,
            ticket_id=prepared.ticket_id,
            run_id=prepared.run_id,
            outcome=RunOutcome.SKIPPED_QUOTA,
            now=now,
            retry_after=now + timedelta(minutes=settings.workboard_quota_retry_minutes),
        )
        return None
    plan = plan_settle(result, language=prepared.language, timezone=prepared.timezone)
    if plan.outcome in STOPPED_ON_A_QUESTION:
        await clear_question_of_run(result.admission)
    # After that Redis call, never before it: the contract's row is LOCKED until the
    # settle commits, so nothing that waits on a network may follow (ADR-304).
    contract = prepared.contract
    if verdict is not None and contract is not None:
        contract, verdict = await agreed_contract(repository, prepared.ticket_id, contract, verdict)
    plan = settle_with_contract(plan, verdict, contract, language=prepared.language)
    usage = await repository.run_usage(prepared.run_id)
    # A run that stops on a QUESTION or delivers a result to validate has
    # passed the ball: the ticket goes back to its owner in the same statement
    # that settles it. A FAILURE does not — nothing retries it, but nothing is
    # asked of the person either until they say so, and the card must keep
    # saying that LIA is the one that stumbled.
    hand_back = plan.status in HANDED_BACK_STATUSES
    settled = await repository.settle_run(
        ticket_id=prepared.ticket_id,
        run_id=prepared.run_id,
        status=plan.status,
        outcome=plan.outcome,
        now=now_utc(),
        error=plan.error,
        usage=usage,
        hand_back=hand_back,
        contract_verdict=plan.contract_verdict,
        # A run that stopped on a draft stores it; one that ran to its end or
        # to a plain question clears what it may have replayed; a FAILURE
        # leaves it alone, so « run now » can still replay the approval.
        pending_action=(
            KEEP_PENDING_ACTION if plan.outcome == RunOutcome.FAILED.value else plan.pending_action
        ),
    )
    if not settled:
        logger.info(
            "workboard_run_settle_lost",
            ticket_id=str(prepared.ticket_id),
            run_id=prepared.run_id,
            outcome=plan.outcome,
        )
        return None
    if plan.comment:
        await repository.add_comment(
            ticket_id=prepared.ticket_id,
            author_kind=ActorKind.LIA.value,
            author_user_id=None,
            # A model answering in HTML would put its tags in front of the
            # person, in the panel, in the push excerpt and in the heartbeat
            # quote alike — and so would the Markdown of its own prose and of
            # the confirmation preview beside it, since a comment is a
            # paragraph of escaped text. Flattened ONCE here, at the only
            # place that writes LIA's words; the flattening only ever shortens,
            # so the cap the confirming comment was built against still holds.
            body=markdown_to_plain_text(plan.comment)[: settings.workboard_comment_max_chars],
            run_id=prepared.run_id,
        )
    await repository.add_event(
        ticket_id=prepared.ticket_id,
        actor_kind=ActorKind.LIA.value,
        actor_user_id=None,
        kind=TicketEventKind.RUN_FINISHED.value,
        payload={"run_id": prepared.run_id, "outcome": plan.outcome, **contract_history(plan)},
    )
    if hand_back:
        # The history says WHY the ticket came back, so the panel can tell it
        # from a hand-over and from a connection that ended (lot 5).
        await repository.add_event(
            ticket_id=prepared.ticket_id,
            actor_kind=ActorKind.LIA.value,
            actor_user_id=None,
            kind=TicketEventKind.ASSIGNED.value,
            payload={
                **holder_fields("from", AssigneeKind.LIA.value, None),
                **holder_fields("to", AssigneeKind.HUMAN.value, None),
                "reason": "handed_back",
            },
        )
    workboard_runs_total.labels(outcome=plan.outcome).inc()
    workboard_run_duration_seconds.labels(outcome=plan.outcome).observe(
        (now_utc() - prepared.claimed_at).total_seconds()
    )
    logger.info(
        "workboard_run_finished",
        ticket_id=str(prepared.ticket_id),
        run_id=prepared.run_id,
        outcome=plan.outcome,
        status=plan.status,
        tokens_in=usage.tokens_in,
        tokens_out=usage.tokens_out,
    )
    return plan


def _event_of(plan: SettlePlan) -> WorkboardEvent:
    """Which notification a settled run produces.

    Args:
        plan: What the run wrote.

    Returns:
        The event the recipients will read about.
    """
    if plan.outcome == RunOutcome.WAITING.value:
        return WorkboardEvent.WAITING
    if plan.outcome == RunOutcome.CONFIRMING.value:
        return WorkboardEvent.CONFIRMING
    if plan.outcome == RunOutcome.FAILED.value:
        return WorkboardEvent.RUN_FAILED
    return WorkboardEvent.RUN_FINISHED


async def _notify(
    db: AsyncSession, prepared: ClaimedRun, event: WorkboardEvent, comment: str | None
) -> None:
    """Tell whoever asked to be told, and whoever must be told.

    Best-effort by contract: a notification that could not leave must never
    turn a settled run into a failed one — the ticket already carries the
    answer, which is the durable half.

    Args:
        db: The settling session.
        prepared: The claimed run.
        event: What happened.
        comment: What LIA wrote, when the event carries an answer.
    """
    ticket = await db.get(WorkboardTicket, prepared.ticket_id)
    if ticket is None:  # deleted while the run was in flight
        return
    for user_id in recipients_for(event, ticket):
        await _notify_one(
            db,
            user_id=user_id,
            ticket=ticket,
            event=event,
            run_id=prepared.run_id,
            comment=comment,
        )


async def _announce_start(prepared: ClaimedRun) -> None:
    """« LIA a commencé » — sent once the run REALLY starts.

    After admission, never at the claim: a claim that is then released for a
    busy thread or a quota ceiling ran nothing, and a person following the
    ticket would have been told about work that did not happen.

    The history keeps every run; the person is told ONCE per cycle of the
    ticket's contract: an automatic pass is the same work going on, announced
    when it began and again when the cycle ends (lot 29b).

    Args:
        prepared: The claimed run.
    """
    async with get_db_context() as db:
        repository = WorkboardRepository(db)
        if not await repository.lock_owned_run(prepared.ticket_id, prepared.run_id):
            raise ExecutionRevoked()
        await repository.add_event(
            ticket_id=prepared.ticket_id,
            actor_kind=ActorKind.LIA.value,
            actor_user_id=None,
            kind=TicketEventKind.RUN_STARTED.value,
            payload={"run_id": prepared.run_id},
        )
        await db.commit()
        if prepared.contract is None or prepared.contract.passes == 0:
            await _notify(db, prepared, WorkboardEvent.RUN_STARTED, None)
            await db.commit()


async def _notify_one(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    ticket: WorkboardTicket,
    event: WorkboardEvent,
    run_id: str,
    comment: str | None,
) -> None:
    """Send ONE notification about a run, through the shared seam.

    The claim, the dispatch and the settle live in the seam's adapter
    (``domains/shared/proactive_sink``), which the assignment notification uses
    too: a proactive notification is an ACTION claimed before it happens and
    closed from what the dispatch REPORTS (ADR-263), and writing that twice is
    one chance too many to write it differently. What stays here is what is
    the WORKBOARD's: which recipient, which sentence, and the counter.

    Args:
        db: The settling session.
        user_id: Who is told.
        ticket: What about.
        event: What happened.
        run_id: The run, shared with the three registers.
        comment: What LIA wrote, when there is one to quote.
    """
    from src.domains.shared.proactive_sink import send_proactive_notification
    from src.domains.users.models import User

    delivered = False
    try:
        user = await db.get(User, user_id)
        if user is None:
            return
        language = normalize_language(getattr(user, "language", None))
        # The link is built PER RECIPIENT: two sides of a shared ticket do not
        # necessarily read the same language, and an instruction in the wrong
        # one is an instruction the model answers in the wrong one.
        link = intent_url(ticket, language) if event is WorkboardEvent.WAITING else ""
        delivered = await send_proactive_notification(
            db=db,
            user=user,
            content=notification_body(
                event,
                ticket,
                language=language,
                comment=comment,
                intent_url=link,
                ticket_url=ticket_url(ticket),
            ),
            task_type=NOTIFICATION_TASK_TYPE,
            target_id=str(ticket.id),
            metadata=notification_metadata(
                event,
                ticket,
                board_url=board_url(),
                ticket_url=ticket_url(ticket),
                intent_url=link,
            ),
            run_id=run_id,
            # Only an account that FOLLOWS the ticket is told (``recipients_for``,
            # off by default): its own instruction, deferred, like the run's
            # decision and readings.
            source="scheduled",
            # A run speaks up to three times (started, then finished, waiting
            # or confirming): each is its own claimed action, never a replay
            # of the first.
            occurrence=event.value,
        )
    except Exception as notify_error:  # noqa: BLE001 — never costs a settled run
        # `notification_event`, never `event`: structlog OWNS that key — it is
        # the message itself — and passing it raises inside the very handler
        # written so a failed notification costs nothing.
        logger.warning(
            "workboard_notification_failed",
            ticket_id=str(ticket.id),
            run_id=run_id,
            notification_event=event.value,
            error_type=type(notify_error).__name__,
        )
    workboard_notifications_total.labels(event=event.value, delivered=str(delivered).lower()).inc()


async def sweep_workboard_runs() -> None:
    """One tick of the workboard sweep; cancellation closes its owned claim.

    A scheduler job that raises is a job the operator finds out about from a
    stack trace; this one settles or releases whatever it took and logs.
    """
    now = datetime.now(UTC)
    try:
        async with get_db_context() as db:
            await _housekeeping(db, now)
            await db.commit()
    except Exception as housekeeping_error:  # noqa: BLE001 — never blocks a run
        logger.warning(
            "workboard_housekeeping_failed", error_type=type(housekeeping_error).__name__
        )

    try:
        async with get_db_context() as db:
            prepared = await _claim_and_prepare(db, now)
            await db.commit()
    except Exception as claim_error:  # noqa: BLE001 — the reaper covers a lost claim
        logger.error("workboard_claim_failed", error_type=type(claim_error).__name__)
        return
    if prepared is None:
        return

    try:
        await _serve_claim(prepared)
    except asyncio.CancelledError:
        await finish_owned_task(
            asyncio.create_task(_abandon_claim(prepared.ticket_id, prepared.run_id))
        )
        raise


async def _abandon_claim(ticket_id: uuid.UUID, run_id: str) -> None:
    """Close only this interrupted claim and retain spend; never queue it again.

    A failed database write leaves the conditional reaper as the recovery path.
    The caller joins this closer through repeated cancellation before teardown.
    """
    try:
        async with get_db_context() as db:
            repository = WorkboardRepository(db)
            usage = await repository.run_usage(run_id)
            changed = await repository.settle_run(
                ticket_id=ticket_id,
                run_id=run_id,
                status=TicketStatus.IN_PROGRESS.value,
                outcome=RunOutcome.FAILED.value,
                error=RunError.RUN_FAILED.value,
                now=now_utc(),
                usage=usage,
            )
            await db.commit()
        if changed:
            workboard_runs_total.labels(outcome=RunOutcome.FAILED.value).inc()
    except Exception as error:
        logger.error(
            "workboard_claim_close_failed",
            ticket_id=str(ticket_id),
            run_id=run_id,
            error_type=type(error).__name__,
        )


async def _settle_cut_check(prepared: ClaimedRun, result: RunResult) -> None:
    """File a finished run whose contract check a cancellation cut.

    The turn is over and what it produced is known. Left to the abandon path it
    would read as a failed run with no answer — one a person runs again, acts
    included. Nobody is notified: the worker is stopping, and the ticket holds
    the answer. A write that fails here leaves the claim to that same path.
    """
    verdict = cut_check(
        prepared.contract,
        result,
        run_id=prepared.run_id,
        language=prepared.language,
        timezone=prepared.timezone,
    )
    try:
        async with get_db_context() as db:
            await _settle(db, prepared, result, verdict)
            await db.commit()
    except Exception as settle_error:  # noqa: BLE001 — the abandon path closes the claim
        logger.error(
            "workboard_settle_failed",
            ticket_id=str(prepared.ticket_id),
            run_id=prepared.run_id,
            error_type=type(settle_error).__name__,
        )


async def _serve_claim(prepared: ClaimedRun) -> None:
    """Run, settle and then notify for the one committed ticket claim."""

    try:
        result = await _run(prepared)
    except Exception as run_error:  # noqa: BLE001 — a claim always gets settled
        # Everything INSIDE the turn is already settled by the engine; reaching
        # here means the plumbing around it broke (Redis, the lock). The claim
        # is closed now rather than left for the reaper.
        logger.error(
            "workboard_run_crashed",
            ticket_id=str(prepared.ticket_id),
            run_id=prepared.run_id,
            error_type=type(run_error).__name__,
        )
        result = RunResult(
            outcome=StreamOutcome.FAILED,
            error=f"{type(run_error).__name__}: {run_error}",
        )

    # Before any session: the check reads the ticket's record on its own and asks
    # a model, and nothing may be held across that wait (ADR-304).
    try:
        verdict = (
            None
            if result is None
            else await check_contract(
                prepared.contract,
                result,
                ticket_id=prepared.ticket_id,
                run_id=prepared.run_id,
                holder_id=prepared.holder_id,
                language=prepared.language,
                timezone=prepared.timezone,
            )
        )
    except asyncio.CancelledError:
        if result is not None:
            await finish_owned_task(asyncio.create_task(_settle_cut_check(prepared, result)))
        raise
    plan: SettlePlan | None = None
    try:
        async with get_db_context() as db:
            repository = WorkboardRepository(db)
            if result is None:
                await _release(
                    repository,
                    ticket_id=prepared.ticket_id,
                    run_id=prepared.run_id,
                    outcome=RunOutcome.SKIPPED_BUSY,
                    now=now_utc(),
                )
            else:
                plan = await _settle(db, prepared, result, verdict)
            await db.commit()
    except Exception as settle_error:  # noqa: BLE001 — the reaper covers the claim
        # The claim was committed and the turn has run; a database that goes
        # away in between leaves nothing to do but say so. Raising here would
        # hand the operator a stack trace from the scheduler for a state the
        # reaper already releases — and it would skip the notification too.
        logger.error(
            "workboard_settle_failed",
            ticket_id=str(prepared.ticket_id),
            run_id=prepared.run_id,
            error_type=type(settle_error).__name__,
        )
        return

    # The notification comes AFTER the settle is committed, in its own session:
    # the ticket carries the answer whatever happens next, and the dispatcher
    # commits its own archived row rather than deciding when ours lands. It is
    # also the LAST thing a tick does, and the least durable: the ticket holds
    # the answer, so a channel that is down costs a log line and nothing else.
    if plan is not None and plan.notify:
        try:
            async with get_db_context() as db:
                await _notify(db, prepared, _event_of(plan), plan.comment)
                await db.commit()
        except Exception as notify_error:  # noqa: BLE001 — never costs a settled run
            logger.warning(
                "workboard_notification_phase_failed",
                ticket_id=str(prepared.ticket_id),
                run_id=prepared.run_id,
                error_type=type(notify_error).__name__,
            )
