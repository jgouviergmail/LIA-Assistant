"""Edits repeat source validation and replace the same pending creation command.

A revised proposal is still the proposal of the turn that first asked for the
ticket: it keeps that turn's reference, which the created ticket stores.
"""

from src.domains.agents.application.command_repository import replace_pending_command
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.workboard_create import prepare_workboard_creation
from src.domains.agents.application.workboard_create_schemas import (
    WorkboardCreateInput,
    WorkboardCreatePatch,
)
from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.infrastructure.database.session import get_db_context


async def rebuild_workboard_creation(
    old: ApplicationActionDraftContent, modified: dict[str, object]
) -> dict[str, object]:
    """Replace a pending creation with the same one, revised.

    Args:
        old: The proposal being revised.
        modified: What the revision asks for (``intent``: the new request).

    Returns:
        The revised draft's content.

    Raises:
        CommandRejected: Somebody else's proposal, a field removal, or a
            proposal that is no longer the pending one.
    """
    context = runtime_context_if_running()
    if context is None or context.user_id != old.actor_id:
        raise CommandRejected("FORBIDDEN")
    if modified.get("remove_fields"):
        raise CommandRejected("INVALID_INPUT")
    request = WorkboardCreateInput.model_validate(modified.get("intent"))
    asked_in = WorkboardCreatePatch.model_validate(old.intent).workboard_create.created_run_id
    async with get_db_context() as db:
        revised = await prepare_workboard_creation(
            db, old.actor_id, request, command_id=old.command_id, run_id=asked_in
        )
        if not await replace_pending_command(db, old, revised):
            raise CommandRejected("STALE_STATE")
    return revised.model_dump(mode="json")
