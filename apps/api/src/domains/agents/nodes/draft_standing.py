"""The person's grants, or their own message, answer a draft before its card (ADR-418).

The HITL dispatch node presents a draft through ``interrupt()``, and LangGraph runs the node
again from its start on every resume. Grants read in the execution that raises the
interrupt would be read again when the person answers — and a grant typed while the card
waited would then override their « cancel ». So the grants are read in a node execution of
their OWN, the first one a draft gets: either they answer it (the decision is the person's
standing one, terminal, like a confirmation), or the draft comes back marked
``standing_checked`` and the routing self-loops into the execution that shows the card —
the one a resume replays, which never reads a grant. Read once, checkpointed once.

When no grant covers it, the person's own message of the turn may still dispense THIS draft
from its card (C4, ``authority/message_waiver``): every target named in it, the waiver read
by meaning and cited. Its words are kept for the register before the act is confirmed;
words that cannot be kept leave the card to ask.

Only a FIRST showing is answered: a draft the person is already reviewing (an edit, a
clarification) or a lot they approved whole keeps its card. A draft that is never
dispensable goes straight to its card: its reach is read from its content alone, so the
replay reads the same.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final
from uuid import UUID

import structlog
from sqlalchemy.exc import SQLAlchemyError

from src.core.config import settings
from src.core.field_names import FIELD_STANDING_APPROVAL
from src.domains.agents.api.access_scope import current_external_access
from src.domains.agents.authority.acts import Act, act_reach
from src.domains.agents.authority.message_waiver import MessageWaiver, message_waiver
from src.domains.agents.authority.repository import ActMessageWaiverRepository
from src.domains.agents.authority.standing import (
    StandingApproval,
    acting_account,
    standing_approval,
)
from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.domains.agents.effects.gate import turn_follows_the_conversation, turn_has_nobody_to_ask
from src.domains.agents.models import MessagesState
from src.domains.agents.nodes.draft_sequence import (
    STATE_KEY_DRAFT_CLARIFICATION_QUESTION,
    STATE_KEY_DRAFT_EDIT_ITERATION,
    STATE_KEY_PENDING_DRAFT_CRITIQUE,
    STATE_KEY_PENDING_DRAFTS_GROUPED,
    STATE_KEY_PENDING_DRAFTS_QUEUE,
    advance_sequence,
    decision_entry,
    settle,
)
from src.domains.agents.orchestration.step_results import PendingDraftInfo
from src.domains.agents.utils.state_tracking import track_state_updates
from src.infrastructure.database import get_db_context

logger = structlog.get_logger(__name__)

#: The field a draft carries once its grants were read (``PendingDraftInfo``).
STANDING_CHECKED_FIELD: Final = "standing_checked"


def _first_showing(state: MessagesState, draft: Mapping[str, Any]) -> bool:
    """Whether the draft is about to be shown for the first time, alone."""
    return not (
        draft.get(STANDING_CHECKED_FIELD)
        or state.get(STATE_KEY_PENDING_DRAFTS_GROUPED)
        or state.get(STATE_KEY_DRAFT_EDIT_ITERATION)
        or state.get(STATE_KEY_DRAFT_CLARIFICATION_QUESTION)
    )


def _stamped(draft: Mapping[str, Any]) -> StandingApproval | None:
    """The approval the effect gate stamped on a routine's draft (``standing_unattended``)."""
    act = draft.get(FIELD_STANDING_APPROVAL)
    if not act:
        return None
    try:
        return StandingApproval(Act(str(act)))
    except ValueError:
        logger.warning("hitl_dispatch_standing_stamp_unknown", draft_type=draft.get("draft_type"))
        return None


def _persons_own_words() -> str:
    """The person's own words of this turn, typed or dictated in the conversation itself.

    Through the run's one door (``LiaRuntimeContext.persons_words``). A routine, a ticket
    and a relayed call carry words written elsewhere (``turn_follows_the_conversation``),
    and a voice session's delegation carries words its model wrote: none is read. Nor are
    a device's (external access): a key's turn dispenses through its level alone, and a
    Standard key confirms every act in the app (ADR-420).

    Returns:
        The words, or ``""`` when the turn has none that are the person's own.
    """
    if not turn_follows_the_conversation():
        return ""
    context = runtime_context_if_running()
    if context is None or context.relayed_by_voice or current_external_access() is not None:
        return ""
    return "\n\n".join(context.persons_words())


async def _waived(account: UUID, draft: Mapping[str, Any]) -> MessageWaiver | None:
    """The person's own words that dispense this draft from its card, kept for the register.

    Read with both switches on, from the person's own words alone. Words that cannot be
    kept are no waiver: the register must be able to show what answered the card.
    """
    if not (settings.act_authorizations_enabled and settings.act_message_waiver_enabled):
        return None
    words = _persons_own_words()
    if not words:
        return None
    draft_type = str(draft.get("draft_type") or "")
    waiver = await message_waiver(words, draft_type, draft.get("draft_content") or {})
    if waiver is None:
        return None
    try:
        async with get_db_context() as db:
            await ActMessageWaiverRepository(db).record(
                account, str(draft.get("draft_id") or ""), waiver.act, waiver.passage
            )
    except SQLAlchemyError as exc:
        logger.warning("act_message_waiver_not_kept", error_type=type(exc).__name__)
        return None
    return waiver


def _confirmed(
    state: MessagesState, draft: Mapping[str, Any], approval: StandingApproval | MessageWaiver
) -> dict[str, Any]:
    """The confirmation in the person's place, filed under what gave it: terminal, or next."""
    draft_id = str(draft.get("draft_id") or "")
    logger.info(
        "hitl_dispatch_draft_answered_without_card",
        draft_id=draft_id,
        draft_type=draft.get("draft_type"),
        act=approval.act.value,
        approval_kind=approval.decision_fields()["approval_kind"],
    )
    current = {**decision_entry(dict(draft), "confirm"), **approval.decision_fields()}
    queued = bool(state.get(STATE_KEY_PENDING_DRAFTS_QUEUE))
    result = advance_sequence(state, current) if queued else settle(state, current)
    track_state_updates(state, result, "hitl_dispatch", draft_id)
    return result


async def answer_by_standing(
    state: MessagesState, pending: Mapping[str, Any] | PendingDraftInfo
) -> dict[str, Any] | None:
    """Answer a draft from the person's grants, before its card, in an execution of its own.

    A draft a routine built carries a stamp (the effect gate's for a draft tool, the browsing
    task's for a sign-in): every target was covered when it was built, nobody can answer a
    card, and it is confirmed from the stamp (each of a lot's drafts in turn, never the lot
    whole). The stamp is honoured only in a turn where nobody can answer, the one turn a
    stamp is written in: anywhere else a stamp is no authority, and the draft is read like
    any other at its first showing.

    Args:
        state: The graph state.
        pending: The pending draft, as the state holds it.

    Returns:
        None when the card is shown at once (already read, not a first showing, never
        dispensable, outside a run); else a state update — the grants' confirmation,
        terminal or advancing the sequence, or the draft marked as read, which self-loops
        into the execution that shows its card.
    """
    draft = pending.model_dump() if isinstance(pending, PendingDraftInfo) else pending
    stamped = _stamped(draft)
    if stamped is not None and turn_has_nobody_to_ask():
        return _confirmed(state, draft, stamped)
    if not _first_showing(state, draft):
        return None
    draft_type = str(draft.get("draft_type") or "")
    content = draft.get("draft_content") or {}
    if not isinstance(content, Mapping) or act_reach(draft_type, content) is None:
        return None
    account = acting_account()
    if account is None:
        return None
    answered = await standing_approval(account, draft_type, content) or await _waived(
        account, draft
    )
    if answered is not None:
        return _confirmed(state, draft, answered)
    result = {STATE_KEY_PENDING_DRAFT_CRITIQUE: {**draft, STANDING_CHECKED_FIELD: True}}
    track_state_updates(state, result, "hitl_dispatch", str(draft.get("draft_id") or ""))
    return result
