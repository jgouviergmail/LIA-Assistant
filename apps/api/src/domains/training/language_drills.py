"""An exercise set's answers: graded here, free and once; translations wait for the coach.

Submitting the answers ends the set (it moves to review, like a stop), and every entry
whose items are all graded is reviewed in the notebook, once per set. A translation is
graded only when the person asks the coach for it, as a separate accounted call.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import encrypt_data
from src.domains.training import commands
from src.domains.training.active_context import read_active_context
from src.domains.training.controls import move
from src.domains.training.errors import refuse
from src.domains.training.grants import fingerprint
from src.domains.training.language_checks import grade_drill
from src.domains.training.language_publication import drill_ratings, practise_entries
from src.domains.training.schemas import CommandResult, SubmitDrill
from src.domains.training.types import TrainingFeature
from src.infrastructure.account_exports import get_account_exports


async def submit_drill(
    db: AsyncSession, owner: UUID, identity: UUID, request: SubmitDrill
) -> CommandResult:
    """Grade a started exercise set's answers once and move it to review.

    Raises:
        BaseAPIException: ``training_transition_refused`` for anything but a started,
            unanswered exercise set; ``training_revision_conflict`` for a stale revision.
    """
    digest = fingerprint("drill_answers", identity, request.model_dump_json())
    old = await commands.replay(db, owner, request.command_id, digest)
    if old is not None:
        return old
    authority, row, payload, content = await read_active_context(db, owner, identity)
    old = await commands.replay(db, owner, request.command_id, digest)
    if old is not None:
        return old
    if row.revision != request.revision:
        refuse("training_revision_conflict")
    profile = content.preparation.immersion
    if (
        row.feature != TrainingFeature.LANGUAGE
        or profile is None
        or profile.activity != "drill"
        or content.drill is None
        or content.drill_answers
        or row.phase not in {"practising", "paused"}
    ):
        refuse("training_transition_refused")
    given = {answer.index: answer.text for answer in request.answers}
    content.drill_answers = grade_drill(content.drill, given, profile.language)
    await move(db, row, "stop", authority.now)
    await practise_entries(
        db,
        owner,
        row.id,
        drill_ratings(content.drill, content.drill_answers),
        authority.now,
        mode="drill",
    )
    payload.content_encrypted = encrypt_data(content.model_dump_json())
    payload.updated_at = row.updated_at = authority.now
    row.revision += 1
    await get_account_exports().invalidate(db, owner)
    return await commands.record(
        db,
        owner,
        request.command_id,
        identity,
        "drill_answers",
        digest,
        row.revision,
        authority.now,
    )
