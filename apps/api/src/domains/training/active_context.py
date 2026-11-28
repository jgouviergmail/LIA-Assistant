"""Current explicit training input shared by written and native Live admission."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import decrypt_data
from src.domains.training.authority import TrainingAuthority, lock_authority
from src.domains.training.context import approved_source
from src.domains.training.errors import refuse
from src.domains.training.models import TrainingAttempt, TrainingPayload
from src.domains.training.repository import TrainingRepository
from src.domains.training.schemas import AttemptContent, SourceSelection


async def read_active_context(
    db: AsyncSession, owner: UUID, identity: UUID, *, record_read: bool = False, live: bool = False
) -> tuple[TrainingAuthority, TrainingAttempt, TrainingPayload, AttemptContent]:
    """Lock and reread the selected source before decrypting a current payload."""
    hint = await db.scalar(
        select(TrainingAttempt.source_ticket_id).where(
            TrainingAttempt.id == identity, TrainingAttempt.user_id == owner
        )
    )
    feature = (await TrainingRepository(db).owned(owner, identity)).feature
    authority = await lock_authority(
        db, owner, new_act=True, ticket=hint, feature=feature, live=live
    )
    row = await TrainingRepository(db).owned(owner, identity)
    payload = await TrainingRepository(db).payload(owner, row, authority.now)
    if row.source_ticket_id != hint:
        refuse("training_revision_conflict")
    if row.source_kind == "workboard_ticket":
        if row.source_ticket_id is None or row.source_digest is None:
            refuse("training_source_unavailable", 410)
        await approved_source(
            db,
            owner,
            SourceSelection(ticket_id=row.source_ticket_id, digest=row.source_digest),
            record_read=record_read,
        )
    return (
        authority,
        row,
        payload,
        AttemptContent.model_validate_json(decrypt_data(payload.content_encrypted)),
    )
