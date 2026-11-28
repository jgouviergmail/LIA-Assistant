"""Free personal review notes under the attempt's native authority and original deadline."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.training import commands
from src.domains.training.errors import refuse
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.grants import fingerprint
from src.domains.training.live_ownership import has_live_producer
from src.domains.training.repository import TrainingRepository, database_now
from src.domains.training.schemas import AttemptContent, CommandResult, UpdateNotes
from src.domains.training.service import TrainingService
from src.infrastructure.account_exports import get_account_exports


class TrainingNotes:
    """A person owns their notes; recording them never starts coaching or learning."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = TrainingRepository(db)

    async def write(self, owner: UUID, identity: UUID, request: UpdateNotes) -> CommandResult:
        """Store a revisioned review; lost acknowledgments are replayed without restoring erased text."""
        digest = fingerprint("notes", identity, request.model_dump_json())
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        # This shared read holds the account/source fences and validates retained content.
        view = await TrainingService(self.db).read(owner, identity)
        old = await commands.replay(self.db, owner, request.command_id, digest)
        if old is not None:
            return old
        if view.revision != request.revision:
            refuse("training_revision_conflict")
        if view.phase not in ("review", "closed"):
            refuse("training_transition_refused")
        unfinished = await self.db.scalar(
            select(TrainingExecution.id).where(
                TrainingExecution.user_id == owner,
                TrainingExecution.attempt_id == identity,
                TrainingExecution.closed_at.is_(None),
            )
        )
        if unfinished is not None or await has_live_producer(self.db, owner, identity):
            refuse("training_producer_busy")
        now = await database_now(self.db)
        row = await self.repository.owned(owner, identity)
        payload = await self.repository.payload(owner, row, now)
        content = AttemptContent.model_validate_json(decrypt_data(payload.content_encrypted))
        content.notes = request.notes
        payload.content_encrypted = encrypt_data(content.model_dump_json())
        payload.updated_at = row.updated_at = now
        row.revision += 1
        await get_account_exports().invalidate(self.db, owner)
        return await commands.record(
            self.db, owner, request.command_id, identity, "notes", digest, row.revision, now
        )
