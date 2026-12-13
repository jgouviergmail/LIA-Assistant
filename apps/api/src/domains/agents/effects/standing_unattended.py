"""In a routine, the person's grants may answer the draft a tool builds (ADR-418).

Nobody answers a card in a routine, so the effect gate refuses a draft tool there BEFORE it
builds its draft (ADR-276): an interrupt nobody answers would outlive the run. A grant lifts
that refusal for the acts it names, and nothing else:

- only a tool the act registry declares as the builder of a dispensable act is let run
  (``authority/acts.ACTS_BY_BUILDER``), and only when the account holds an active grant of
  one of the acts it builds — one indexed read; any other tool stays refused before it runs,
  so no browsing, reading or command is ever started for nothing;
- every draft the tool built is then read by the grants' own reader: all covered, each is
  stamped with the act that answers it (``FIELD_STANDING_APPROVALS``), and the dispatch node
  confirms it from that stamp without reading again — no card is ever raised; one not
  covered, what was built is released and the gate's refusal stands, in the words the model
  read before.

The decision is the gate's: this module only answers « may the person's grants stand in
for them here? », and the caller refuses as before when it says no. It reads a tool's
output, so the gate — imported by every tool — never imports it: it installs itself in
``effects/unattended_stand_in`` at import, and the boot imports it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any
from uuid import UUID

import structlog
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from src.core.config import settings
from src.core.field_names import FIELD_STANDING_APPROVALS
from src.domains.agents.application.cancellation import withdraw_application_draft
from src.domains.agents.authority.acts import ACTS_BY_BUILDER, Act
from src.domains.agents.authority.repository import ActAuthorizationRepository
from src.domains.agents.authority.standing import (
    StandingApproval,
    acting_account,
    standing_approval,
)
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.effects.gate import ERROR_CONFIRMATION_IMPOSSIBLE, GateDecision
from src.domains.agents.effects.unattended_stand_in import install_unattended_stand_in
from src.domains.agents.orchestration.step_results import drafts_of
from src.domains.agents.services.draft_executor_types import REFUSAL_RELEASES
from src.infrastructure.database import get_db_context

logger = structlog.get_logger(__name__)


async def _holds_any_of(account: UUID, acts: frozenset[Act]) -> bool:
    """Whether the account holds an active grant of one of these acts; a failed read: no."""
    try:
        async with get_db_context() as db:
            return await ActAuthorizationRepository(db).holds_any_of(account, acts)
    except SQLAlchemyError as exc:
        logger.warning("act_authority_read_failed", error_type=type(exc).__name__)
        return False


async def _release(drafts: list[dict[str, Any]]) -> None:
    """End what each built draft holds, as a refusal does: nothing will answer it.

    An application command waits for its answer: it is withdrawn. Any other draft that holds
    something for the person releases it through its declared door (``REFUSAL_RELEASES``).
    Best effort: the refusal stands whatever a release meets.
    """
    for draft in drafts:
        draft_type = str(draft.get("draft_type") or "")
        try:
            if draft_type == DraftType.APPLICATION_ACTION.value:
                await withdraw_application_draft(str(draft.get("draft_id") or ""))
                continue
            release = REFUSAL_RELEASES.get(draft_type)
            if release is not None:
                await release(dict(draft.get("draft_content") or {}))
        except Exception:
            logger.exception("act_authority_unattended_release_failed", draft_type=draft_type)


def _stamped(result: BaseModel, approvals: Mapping[str, StandingApproval]) -> BaseModel:
    """The tool's output, every draft it built stamped with the act that answers it.

    The two output models name the same metadata differently (``StandardToolOutput``'s
    ``tool_metadata`` field, ``UnifiedToolOutput``'s ``metadata`` behind a ``tool_metadata``
    alias): the field the model really holds is the one written.
    """
    stamp = {draft_id: approval.act.value for draft_id, approval in approvals.items()}
    field = "tool_metadata" if "tool_metadata" in type(result).model_fields else "metadata"
    metadata = {**(getattr(result, field, None) or {}), FIELD_STANDING_APPROVALS: stamp}
    return result.model_copy(update={field: metadata})


async def stand_in_by_grants(
    tool_name: str,
    policy: str | None,
    decision: GateDecision,
    build: Callable[[], Awaitable[Any]],
) -> Any | None:
    """Let the person's grants answer the draft a routine's tool builds, or say they cannot.

    Args:
        tool_name: The tool the gate refused.
        policy: Its declared policy.
        decision: The gate's refusal.
        build: Runs the tool as a draft tool runs (its consultation recorded).

    Returns:
        The tool's output, its drafts stamped, when every draft it built is covered; None
        when the grants cannot stand in — the caller refuses as before.
    """
    if policy != "draft" or decision.error_code != ERROR_CONFIRMATION_IMPOSSIBLE:
        return None
    acts = ACTS_BY_BUILDER.get(tool_name)
    account = acting_account()
    if (
        not acts
        or account is None
        or not settings.act_authorizations_enabled
        or not await _holds_any_of(account, acts)
    ):
        return None
    result = await build()
    drafts = drafts_of(result, tool_name, None)
    if not drafts or not isinstance(result, BaseModel):
        await _release(drafts)
        return None
    approvals: dict[str, StandingApproval] = {}
    for draft in drafts:
        approval = await standing_approval(
            account, str(draft.get("draft_type") or ""), draft.get("draft_content") or {}
        )
        if approval is None:
            logger.info(
                "act_authority_unattended_refused",
                tool_name=tool_name,
                draft_count=len(drafts),
                covered_count=len(approvals),
            )
            await _release(drafts)
            return None
        approvals[str(draft.get("draft_id") or "")] = approval
    logger.info("act_authority_unattended_answered", tool_name=tool_name, draft_count=len(drafts))
    return _stamped(result, approvals)


install_unattended_stand_in(stand_in_by_grants)
