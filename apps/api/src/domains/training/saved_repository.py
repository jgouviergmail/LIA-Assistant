"""Independent retained-selection reads, shared by history, adoption and new preparations."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.core.security.utils import decrypt_data
from src.domains.training.errors import refuse
from src.domains.training.models import TrainingSavedOutcome
from src.domains.training.saved_schemas import SavedContent
from src.domains.training.schemas import SavedGoalSelection
from src.domains.training.types import TrainingFeature


def saved_content(row: TrainingSavedOutcome) -> SavedContent:
    """Decode the owned row only after its caller enforced ownership."""
    return SavedContent.model_validate_json(decrypt_data(row.content_encrypted))


class SavedOutcomeRepository(BaseRepository[TrainingSavedOutcome]):
    """Every lookup names its owner; source lifetime no longer gates a selected copy."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, TrainingSavedOutcome)

    async def owned(self, owner: UUID, identity: UUID) -> TrainingSavedOutcome:
        """Hide another account's saved selection, including after its source was erased."""
        row = await self.db.scalar(
            select(TrainingSavedOutcome)
            .where(TrainingSavedOutcome.id == identity, TrainingSavedOutcome.user_id == owner)
            .execution_options(populate_existing=True)
        )
        check_resource_ownership_by_user_id(
            row, owner, "training_saved_outcome", hide_existence=True
        )
        if row is None:
            refuse("training_unavailable", 404)
        return row

    async def for_attempt(self, owner: UUID, identity: UUID) -> TrainingSavedOutcome | None:
        """Read at most one independently selected outcome for an immutable repetition."""
        row: TrainingSavedOutcome | None = await self.db.scalar(
            select(TrainingSavedOutcome)
            .where(
                TrainingSavedOutcome.user_id == owner,
                TrainingSavedOutcome.origin_attempt_ref == identity,
            )
            .execution_options(populate_existing=True)
        )
        return row

    async def continuation(
        self, owner: UUID, selected: SavedGoalSelection, feature: TrainingFeature
    ) -> UUID:
        """Link a fresh, owner-edited preparation to a reviewed retained goal, without old content."""
        row = await self.owned(owner, selected.id)
        if row.revision != selected.revision:
            refuse("training_revision_conflict")
        if row.feature != feature:
            refuse("training_feature_conflict")
        if not saved_content(row).next_goal:
            refuse("training_saved_goal_required", 422)
        return row.exercise_id
