"""The heartbeat's work: what the decision retained is worked before it is told (2026-12-26).

Off by default (``HEARTBEAT_WORK_ENABLED``). On, a decision that notifies hands its subject
to the work the agents offer (``shared/proactive_work``): a loop on the slot « Heartbeat
Message (ReAct) » that reads and searches with every reading tool of the account and writes
the notification itself, or declares that nothing is worth telling. The decision's floors
and checks hold before it, and nothing in it acts.

What this module decides:

- **what is worked.** Everything a decision retains, but a departure advice and a pass
  admitted for it alone (``departure_only``): they are told at once, never delayed.
- **what the work is given.** The subject (the decision's reason, its draft, what it rests
  on), all that was read, the recent notifications, and how the person is written to:
  personality, language, psyche, portrait, identity, the conversation the message lands in
  — what the one-call message reads, plus the work's own rules (``heartbeat_work_prompt``).
- **how it ends.** A message: sent as it is. Nothing: a silence, its subject remembered for
  a few hours (``worked_memory``) so that no pass works it again. A failure: the fact told
  as it stands, written in one call as before. The work's cost joins the selection's in
  every case (``HeartbeatTarget.decision_*``), so whatever bills the target bills the work.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Final
from uuid import UUID

import structlog

from src.core.config import get_settings
from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.core.i18n import get_language_name
from src.core.llm_config_helper import run_bound_seconds
from src.core.prompt_store import read_prompt_file
from src.domains.heartbeat.departure import SOURCE_LABEL as DEPARTURE_LABEL
from src.domains.heartbeat.opening import conversation_for, conversation_section
from src.domains.heartbeat.prompt_lines import heartbeat_lines
from src.domains.heartbeat.prompts import message_clock, message_zone, profile_context
from src.domains.heartbeat.schemas import HeartbeatOutcome, HeartbeatTarget
from src.domains.heartbeat.worked_memory import remember_worked
from src.domains.shared.proactive_work import (
    WorkOutcome,
    WorkReading,
    WorkRequest,
    proactive_worker,
)
from src.infrastructure.owner_identity import owner_identity_block

logger = structlog.get_logger(__name__)

#: The slot whose loop works and writes: « Heartbeat Message (ReAct) ».
WORK_SLOT: Final = "heartbeat_message"
#: The source label of an SMS: a subject resting on one is written in one call.
_SMS_LABEL: Final = "SMS"


@dataclass(frozen=True, slots=True)
class WorkSettlement:
    """What became of a retained subject once its work ended.

    Attributes:
        target: What is told — the worked message, or the fact to write in one call — or
            None for a silence.
        outcome: What the decision counter files it under.
        spent: The target carrying everything the selection spent (decision and work):
            what bills a silence.
    """

    target: HeartbeatTarget | None
    outcome: HeartbeatOutcome
    spent: HeartbeatTarget


def work_enabled() -> bool:
    """Whether the deployment switched the work on (read at call time)."""
    return bool(get_settings().heartbeat_work_enabled)


def work_wanted(target: HeartbeatTarget) -> bool:
    """Whether a retained subject is worked before it is told.

    Args:
        target: The decision and what it was taken on.

    Returns:
        False for a departure advice and a pass admitted for it alone (time-critical, told
        at once), and for a subject resting on an SMS: the agents' loop revalidates no SMS
        (ADR-107 amendment (c)), the one-call message does, before and after. True for any
        other subject.
    """
    cited = target.decision.sources_used
    return (
        not target.context.departure_only
        and DEPARTURE_LABEL not in cited
        and _SMS_LABEL not in cited
    )


async def work_request(
    user_id: UUID, target: HeartbeatTarget, *, language: str, personality: str | None
) -> WorkRequest:
    """What the work is given: the subject, all that was read, and how to write.

    Args:
        user_id: The person.
        target: The decision and its context.
        language: The person's language code.
        personality: Their personality instruction; the default one when None.

    Returns:
        The request, its values covering every placeholder of ``heartbeat_work_prompt``
        but the two the loop writes (``current_datetime``, ``tool_groups``).
    """
    from src.domains.personalities.constants import default_personality_prompt

    context, decision = target.context, target.decision
    settings = get_settings()
    _, zone_name = message_clock(context)
    # Read now, a message about to be written (``heartbeat/opening``).
    exchanges = await conversation_for(user_id, decision)()
    psyche, portrait = await profile_context(user_id, zone_name)
    none = heartbeat_lines()["none_sent_recently"]
    return WorkRequest(
        user_id=user_id,
        language=language,
        timezone=zone_name or DEFAULT_USER_DISPLAY_TIMEZONE,
        slot=WORK_SLOT,
        prompt_name="heartbeat_work_prompt",
        prompt_values={
            "personality_instruction": personality or default_personality_prompt(),
            "language": get_language_name(language),
            "owner_identity": owner_identity_block(context.owner_identity) or "",
            "user_model": portrait,
            "psyche_context": psyche,
            "conversation_so_far": conversation_section(exchanges, message_zone(context) or UTC),
        },
        task=read_prompt_file("heartbeat_work_task_prompt").format(
            reason=decision.reason,
            draft=decision.message_draft or none,
            sources=", ".join(decision.sources_used) or none,
            # Never the SMS section: the loop revalidates no SMS (ADR-107 amendment (c)).
            context=replace(context, sms=None).to_prompt_context(),
            recent_heartbeats=context.recent_heartbeats_summary or none,
            recent_interests=context.recent_interest_notifications_summary or none,
            recent_other=context.recent_other_notifications_summary or none,
        ),
        reminder=heartbeat_lines()["work_reminder"],
        max_rounds=settings.heartbeat_work_max_rounds,
        bound_seconds=run_bound_seconds(float(settings.heartbeat_work_timeout_seconds), WORK_SLOT),
        spend_task_type="heartbeat",
    )


def _with_spend(target: HeartbeatTarget, reading: WorkReading) -> HeartbeatTarget:
    """The target, its selection's spend now including the work's."""
    return replace(
        target,
        decision_tokens_in=target.decision_tokens_in + reading.tokens_in,
        decision_tokens_out=target.decision_tokens_out + reading.tokens_out,
        decision_tokens_cache=target.decision_tokens_cache + reading.tokens_cache,
        decision_tokens_cache_write=(
            target.decision_tokens_cache_write + reading.tokens_cache_write
        ),
        billing_records=target.billing_records + reading.billing_records,
    )


async def work_on(
    user_id: UUID, target: HeartbeatTarget, *, language: str, personality: str | None
) -> WorkSettlement:
    """Work a retained subject, and say what is told.

    Args:
        user_id: The person.
        target: The decision that notifies, and its context.
        language: The person's language code.
        personality: Their personality instruction.

    Returns:
        The settlement: the message worked, nothing, or the fact as it stands.
    """
    worker = proactive_worker()
    if worker is None:
        # The boot refuses the work on without a worker; a script or a test without one
        # tells the fact as before.
        return WorkSettlement(target, HeartbeatOutcome.NOTIFY, target)
    try:
        request = await work_request(user_id, target, language=language, personality=personality)
    except Exception as exc:  # noqa: BLE001 — a request that cannot be built tells the fact
        logger.warning(
            "heartbeat_work_request_failed", user_id=str(user_id), error_type=type(exc).__name__
        )
        return WorkSettlement(target, HeartbeatOutcome.NOTIFY, target)
    # The worker never raises but a cancellation: every failure is a reading.
    reading = await worker(request)
    spent = _with_spend(target, reading)
    if reading.outcome is WorkOutcome.MESSAGE:
        worked = replace(spent, prepared_message=reading.message)
        return WorkSettlement(worked, HeartbeatOutcome.NOTIFY, worked)
    if reading.outcome is WorkOutcome.NOTHING:
        await remember_worked(user_id, target.decision.reason, now=datetime.now(UTC))
        return WorkSettlement(None, HeartbeatOutcome.NOTHING_PREPARED, spent)
    logger.info(
        "heartbeat_work_failed_told_as_it_stands",
        user_id=str(user_id),
        failure=reading.failure,
    )
    return WorkSettlement(spent, HeartbeatOutcome.NOTIFY, spent)


__all__ = ["WORK_SLOT", "WorkSettlement", "work_enabled", "work_on", "work_request", "work_wanted"]
