"""An install's amendment needs fresh approval and never retargets another proposal."""

from src.domains.agents.application.command_repository import replace_pending_command
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.skill_proposal_install import (
    prepare_skill_proposal_install,
)
from src.domains.agents.application.skill_proposal_install_schemas import (
    SkillProposalInstallInput,
    SkillProposalInstallPatch,
)
from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.infrastructure.database.session import get_db_context


async def rebuild_skill_proposal_install(
    old: ApplicationActionDraftContent, modified: dict[str, object]
) -> dict[str, object]:
    """Prepare the same proposal again, as it stands now, under the same command.

    Args:
        old: The pending draft being amended.
        modified: The editor's answer: the request it was offered, unchanged.

    Returns:
        The fresh draft's content.

    Raises:
        CommandRejected: ``FORBIDDEN`` outside the account's own turn,
            ``INVALID_INPUT`` for a removal or another proposal,
            ``STALE_STATE`` when the pending command changed meanwhile.
    """
    context = runtime_context_if_running()
    if context is None or context.user_id != old.actor_id:
        raise CommandRejected("FORBIDDEN")
    if modified.get("remove_fields"):
        raise CommandRejected("INVALID_INPUT")
    desired = SkillProposalInstallInput.model_validate(modified.get("intent"))
    selected = SkillProposalInstallPatch.model_validate(old.intent).skill_proposal_install
    if desired.proposal_id != selected.request.proposal_id:
        raise CommandRejected("INVALID_INPUT")
    async with get_db_context() as db:
        revised = await prepare_skill_proposal_install(
            db, old.actor_id, desired, command_id=old.command_id
        )
        if not await replace_pending_command(db, old, revised, origin=context.application_origin):
            raise CommandRejected("STALE_STATE")
    return revised.model_dump(mode="json")
