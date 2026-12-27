"""The skills proposed in the chat that still wait, read for the assistant (ADR-327).

Where no card is drawn — a messaging channel, a device's key, an account lived
in by a model — the person installs a proposed skill by asking for it
(amendment 2026-12-24). The assistant then has to say what is waiting, and to
name one proposal by its id.

The account's access is checked, the request's transaction ended, the cache
asked, the access checked again: nothing is held while Redis answers (ADR-304).
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.skill_proposal_read_schemas import (
    SKILL_PROPOSAL_READ_MAX_BYTES,
    SkillProposalReadInput,
    SkillProposalReadItem,
    SkillProposalReadProjection,
)
from src.domains.agents.application.skill_read import require_skill_access
from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.skills import proposal_service
from src.domains.skills.proposal_errors import ProposalRefusal


async def require_proposal_access(db: AsyncSession, actor_id: UUID) -> None:
    """Refuse unless skills are the account's to use AND the chat may propose them.

    Args:
        db: The request's session.
        actor_id: The authenticated account.

    Raises:
        AuthorizationError: The application tools or the skills are switched
            off, the account is not active, or the operator switched off skills
            written in the chat (``CAPABILITY_DISABLED``).
    """
    await require_skill_access(db, actor_id)
    if not settings.skills_chat_import_enabled:
        raise CapabilityAdmissionError("CAPABILITY_DISABLED")


async def read_skill_proposals(
    db: AsyncSession, actor_id: UUID, query: SkillProposalReadInput
) -> SkillProposalReadProjection:
    """One page of the account's pending proposals, their exact total and next offset.

    Args:
        db: The tool's session (its transaction ends before the cache is asked).
        actor_id: The authenticated account.
        query: The bounded page.

    Returns:
        The page, newest first.

    Raises:
        AuthorizationError: See :func:`require_proposal_access`.
        CommandRejected: ``DEPENDENCY_ERROR`` — the cache did not answer, which
            is never read as « nothing is waiting ».
        ValueError: The page exceeds one answer; a smaller one is asked for.
    """
    selected = SkillProposalReadInput.model_validate(query.model_dump())
    await require_proposal_access(db, actor_id)
    await db.commit()
    try:
        pending = await proposal_service.pending(actor_id)
    except ProposalRefusal as refusal:
        # The one refusal a listing knows: the cache did not answer.
        raise CommandRejected("DEPENDENCY_ERROR") from refusal
    await require_proposal_access(db, actor_id)
    page = pending[selected.offset : selected.offset + selected.limit]
    end = selected.offset + len(page)
    result = SkillProposalReadProjection(
        observed_at=datetime.now(UTC),
        items=tuple(SkillProposalReadItem.of(proposal) for proposal in page),
        total=len(pending),
        next_offset=end if end < len(pending) else None,
    )
    if len(result.model_dump_json().encode("utf-8")) > SKILL_PROPOSAL_READ_MAX_BYTES:
        raise ValueError("Skill proposals projection too large; request a smaller page")
    return result
