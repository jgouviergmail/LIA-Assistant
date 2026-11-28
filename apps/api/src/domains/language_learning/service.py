"""Learner profiles: one per account and language, changed at the revision seen."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.language_learning import require_variant
from src.core.security.utils import decrypt_data, encrypt_data
from src.core.training import PracticeLanguage
from src.domains.language_learning.errors import refuse
from src.domains.language_learning.models import LanguageLearner
from src.domains.language_learning.repository import LearnerRepository, lock_learner
from src.domains.language_learning.schemas import (
    LearnerDeletion,
    LearnerProfileRequest,
    LearnerView,
)
from src.infrastructure.account_exports import get_account_exports


def learner_view(row: LanguageLearner) -> LearnerView:
    """Publish a profile with its goals decrypted for their owner."""
    return LearnerView.model_validate(
        {
            "language": row.language,
            "level": row.level,
            "explanation_language": row.explanation_language,
            "variant": row.variant,
            "goals": decrypt_data(row.goals_encrypted) if row.goals_encrypted else "",
            "revision": row.revision,
            "created_at": row.created_at,
            "practised_at": row.practised_at,
        }
    )


class LearnerService:
    """Serve the account's learner profiles; no model, provider or network call."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = LearnerRepository(db)

    async def learners(self, owner: UUID) -> list[LearnerView]:
        """Every language the account learns, the most recently practised first."""
        await lock_learner(self.db, owner)
        return [learner_view(row) for row in await self.repository.of(owner)]

    async def save(
        self, owner: UUID, language: PracticeLanguage, request: LearnerProfileRequest
    ) -> LearnerView:
        """Create the profile, or replace it at the revision the person saw.

        Raises:
            BaseAPIException: ``language_variant_mismatch`` (422) for a variant of
                another language; ``language_learner_revision_conflict`` (409) when
                the profile changed since it was read, or exists for a creation.
        """
        try:
            variant = require_variant(language, request.variant)
        except ValueError:
            refuse("language_variant_mismatch", 422)
        now = await lock_learner(self.db, owner, new_act=True)
        row = await self.repository.find(owner, language)
        if (row.revision if row else None) != request.revision:
            refuse("language_learner_revision_conflict")
        if row is None:
            row = LanguageLearner(user_id=owner, language=language, revision=0, created_at=now)
            self.db.add(row)
        row.level = request.level
        row.explanation_language = request.explanation_language
        row.variant = variant
        row.goals_encrypted = encrypt_data(request.goals) if request.goals else None
        row.revision += 1
        row.updated_at = now
        await get_account_exports().invalidate(self.db, owner)
        await self.db.flush()
        return learner_view(row)

    async def delete(self, owner: UUID, language: str, request: LearnerDeletion) -> None:
        """Remove the profile at the revision the person saw; the notebook stays."""
        await lock_learner(self.db, owner)
        row = await self.repository.owned(owner, language)
        if row.revision != request.revision:
            refuse("language_learner_revision_conflict")
        await self.db.delete(row)
        await get_account_exports().invalidate(self.db, owner)

    async def mark_practised(self, owner: UUID, language: str, now: datetime) -> None:
        """Note a session start, under the caller's fences; no profile, no change."""
        row = await self.repository.find(owner, language)
        if row is not None:
            row.practised_at = now
