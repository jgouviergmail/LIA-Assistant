"""A skill proposed in the chat, installed on the person's confirmation (ADR-327, 2026-12-24).

The proposal's own card installs it at a click (``skills/proposal_service.install``).
A messaging channel, a device's key or an account lived in by a model draws no
such card: there the same install is an application action — prepared from the
pending proposal, confirmed like any other, bound to the package its
confirmation described.

- The preparation reads the proposal and seals what its card states — the name,
  the description, each file's size, what a replacement changes — with a
  fingerprint of the package. Nothing of a file's text enters the draft.
- The confirmation goes through the proposal's own door, handed what the
  command approved (``proposal_service.CommandApproval``): the door reads the
  proposal under its claim and refuses a package that is not the approved one,
  a replaced skill that changed since, an install in flight, an approval that
  expired by the commit.
- One executed install is one effect row: the confirmed command is the act's
  claim, so the door files no row of the click's own beside it.

No transaction is held while Redis answers (ADR-304): the preparation ends its
own before the read, and the door commits the session it is handed before its
claim.
"""

import asyncio
from datetime import UTC, datetime
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.skill_proposal_install_schemas import (
    SKILL_PROPOSAL_INSTALL_KEY,
    SKILL_PROPOSAL_INSTALL_MAX_BYTES,
    SkillProposalInstallInput,
    SkillProposalInstallPatch,
    SkillProposalInstallSnapshot,
    canonical_skill_proposal_install,
)
from src.domains.agents.application.skill_proposal_install_spec import (
    SKILL_PROPOSAL_INSTALL_OPERATION,
)
from src.domains.agents.application.skill_proposal_read import require_proposal_access
from src.domains.skills import proposal_service
from src.domains.skills.models import Skill
from src.domains.skills.proposal_errors import (
    BUSY,
    COMPLETION_UNKNOWN,
    DISABLED,
    INVALID,
    NAME_TAKEN,
    NOT_FOUND,
    QUOTA_REACHED,
    STALE,
    UNAVAILABLE,
    ProposalRefusal,
)
from src.domains.users.preference_cas import PreferenceWriteReceipt
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_registry import skill_proposals_total

logger = get_logger(__name__)

#: Asked to confirm a proposal that is installed already: there is nothing left
#: to approve. A reason of this operation, not a refusal of the door, which
#: answers an installed proposal as done.
ALREADY_INSTALLED: Final = "skill_proposal_already_installed"

#: What each refusal reads as on a command's card (``core/i18n_draft_refusals``):
#: the sentence that is true of every way the door produces it. « Nothing was
#: done » is claimed only by codes the door raises before any effect.
PROPOSAL_COMMAND_CODES: Final[dict[str, str]] = {
    NOT_FOUND: "NOT_FOUND_OR_UNAUTHORIZED",
    STALE: "STALE_STATE",
    BUSY: "BUSY",
    DISABLED: "CAPABILITY_DISABLED",
    NAME_TAKEN: "CONSTRAINT_VIOLATION",
    QUOTA_REACHED: "CONSTRAINT_VIOLATION",
    INVALID: "CONSTRAINT_VIOLATION",
    UNAVAILABLE: "DEPENDENCY_ERROR",
    COMPLETION_UNKNOWN: "COMPLETION_UNKNOWN",
    ALREADY_INSTALLED: "STALE_STATE",
}

_OK: Final = "ok"


class ProposalInstallRefused(CommandRejected):
    """A proposal that cannot be confirmed or installed, said to the card and to the assistant.

    The card reads the command code; the assistant also reads the door's own
    bounded reason, so it can say why without inventing a diagnosis (ADR-303).
    """

    def __init__(self, reason: str) -> None:
        """Name the refusal.

        Args:
            reason: A code of ``skills/proposal_errors``, or :data:`ALREADY_INSTALLED`.
        """
        super().__init__(PROPOSAL_COMMAND_CODES[reason])
        self.model_message = f"Skill proposal not installable ({reason})."


async def _pending(actor_id: UUID, proposal_id: str) -> SkillProposalInstallSnapshot:
    """The proposal as a confirmation may describe it — or the refusal its state says.

    Raises:
        ProposalInstallRefused: It does not exist for this account, the cache
            did not answer, it is installed already, or an earlier install's
            outcome is unknown.
    """
    try:
        proposal = await proposal_service.read(actor_id, proposal_id)
        # The door's own reading of its state: in flight or of unknown outcome
        # is refused here exactly as at the card's button, never replayed.
        installed = proposal_service.recorded_as_installed(proposal)
    except ProposalRefusal as refusal:
        raise ProposalInstallRefused(refusal.code) from refusal
    if installed:
        raise ProposalInstallRefused(ALREADY_INSTALLED)
    return SkillProposalInstallSnapshot.of(proposal)


def install_draft(
    actor_id: UUID,
    selected: SkillProposalInstallSnapshot,
    *,
    command_id: UUID | None = None,
) -> ApplicationActionDraftContent:
    """The exact proposal to confirm: nothing stood before, the described package after.

    Args:
        actor_id: The account the skill is for.
        selected: The sealed proposal.
        command_id: The pending command an amendment keeps.

    Returns:
        The draft a card is drawn from.

    Raises:
        CommandRejected: ``INVALID_INPUT`` — the package is too large to be
            described on a card.
    """
    if len(selected.model_dump_json().encode("utf-8")) > SKILL_PROPOSAL_INSTALL_MAX_BYTES:
        raise CommandRejected("INVALID_INPUT")
    return build_action_content(
        actor_id,
        SKILL_PROPOSAL_INSTALL_OPERATION,
        SkillProposalInstallPatch(skill_proposal_install=selected),
        {SKILL_PROPOSAL_INSTALL_KEY: None},
        {SKILL_PROPOSAL_INSTALL_KEY: selected.public_scope()},
        command_id=command_id,
    )


async def prepare_skill_proposal_install(
    db: AsyncSession,
    actor_id: UUID,
    request: SkillProposalInstallInput,
    *,
    command_id: UUID | None = None,
) -> ApplicationActionDraftContent:
    """Prepare the confirmation of one pending proposal; nothing is installed.

    Args:
        db: The tool's session (its transaction ends before the cache is asked).
        actor_id: The authenticated account.
        request: The proposal named.
        command_id: The pending command an amendment keeps.

    Returns:
        The draft to confirm.

    Raises:
        AuthorizationError: Skills, or skills written in the chat, are not the
            account's to use.
        CommandRejected: See :func:`_pending` and :func:`install_draft`.
    """
    desired = SkillProposalInstallInput.model_validate(request.model_dump())
    await require_proposal_access(db, actor_id)
    await db.commit()
    selected = await _pending(actor_id, desired.proposal_id)
    await require_proposal_access(db, actor_id)
    return install_draft(actor_id, selected, command_id=command_id)


async def execute_skill_proposal_install(
    db: AsyncSession,
    actor_id: UUID,
    draft: ApplicationActionDraftContent,
    receipt: PreferenceWriteReceipt,
) -> None:
    """Install the approved proposal through its own door, once.

    Args:
        db: The executor's session; the door commits it before its claim.
        actor_id: The authenticated account.
        draft: The confirmed draft.
        receipt: Set from the import's commit: ``committed`` once it is
            acknowledged, ``no_op`` when the proposal was installed already.

    Raises:
        AuthorizationError: Skills are no longer the account's to use.
        CommandRejected: The draft is not this account's canonical proposal,
            its approval expired — before the door, or by the commit — or the
            door refused (:data:`PROPOSAL_COMMAND_CODES`).
    """
    if (
        draft.actor_id != actor_id
        or draft.operation_id != SKILL_PROPOSAL_INSTALL_OPERATION.operation_id
    ):
        raise CommandRejected("FORBIDDEN")
    if not canonical_skill_proposal_install(draft):
        raise CommandRejected("INVALID_INPUT")
    approved = SkillProposalInstallPatch.model_validate(draft.intent).skill_proposal_install

    async def still_approved(session: AsyncSession) -> None:
        if datetime.now(UTC) >= draft.expires_at:
            raise CommandRejected("EXPIRED")

    def committed(skill: Skill) -> None:
        receipt.committed = True
        receipt.values = {
            SKILL_PROPOSAL_INSTALL_KEY: {"skill_id": str(skill.id), "name": skill.name},
            "cache_refresh_pending": True,
        }

    await still_approved(db)
    try:
        # The door is the one authority on who may install and when: it reads
        # the account's access and the switch itself, at each of its checks.
        installed = await proposal_service.install(
            db,
            actor_id,
            approved.request.proposal_id,
            approval=proposal_service.CommandApproval(
                package=approved.package_digest,
                still_holds=still_approved,
                after_commit=committed,
            ),
        )
    except ProposalRefusal as refusal:
        skill_proposals_total.labels(operation="install", outcome=refusal.code).inc()
        raise ProposalInstallRefused(refusal.code) from refusal
    except (Exception, asyncio.CancelledError) as error:
        if not receipt.committed:
            raise
        # Past its commit the skill IS installed: only what follows it failed.
        skill_proposals_total.labels(operation="install", outcome=_OK).inc()
        logger.warning(
            "application_skill_proposal_refresh_pending", error_type=type(error).__name__
        )
        return
    skill_proposals_total.labels(operation="install", outcome=_OK).inc()
    if receipt.committed and receipt.values is not None:
        receipt.values["cache_refresh_pending"] = installed.cache_refresh_pending
    else:
        # Installed already — the card's button, or an earlier confirmation: nothing ran.
        receipt.committed, receipt.no_op = True, True
        receipt.values = {
            SKILL_PROPOSAL_INSTALL_KEY: {"name": installed.name, "already_installed": True}
        }
    logger.info(
        "application_skill_proposal_installed", actor_id=str(actor_id), already=receipt.no_op
    )
