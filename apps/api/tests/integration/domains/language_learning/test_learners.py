"""One learner profile per account and language, private and revision-checked."""

from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.security.utils import decrypt_data
from src.domains.language_learning.models import LanguageLearner
from src.domains.language_learning.schemas import LearnerDeletion, LearnerProfileRequest
from src.domains.language_learning.service import LearnerService
from tests.helpers.committed_users import commit_owner
from tests.helpers.refusals import refusal_code

pytestmark = pytest.mark.integration


def profile(level: str = "A2", **changes: object) -> LearnerProfileRequest:
    return LearnerProfileRequest.model_validate(
        {"level": level, "explanation_language": "fr", **changes}
    )


@pytest.fixture
def enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "language_quarter_enabled", True)


async def test_profiles_are_kept_per_language_and_updated_at_their_revision(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        service = LearnerService(db)
        italian = await service.save(owner, "it", profile(goals="Je pars vivre à Milan"))
        spanish = await service.save(owner, "es", profile("B1", variant="es-MX"))
        await db.commit()
        assert (italian.language, italian.level, italian.variant) == ("it", "A2", "it-IT")
        assert italian.goals == "Je pars vivre à Milan" and italian.revision == 1
        assert (spanish.variant, spanish.explanation_language) == ("es-MX", "fr")
        listed = await service.learners(owner)
        assert [item.language for item in listed] == ["es", "it"]
        updated = await service.save(owner, "it", profile("B1", revision=1))
        await db.commit()
        assert (updated.level, updated.revision, updated.goals) == ("B1", 2, "")
        assert (
            await refusal_code(service.save(owner, "it", profile("C1", revision=1)))
            == "language_learner_revision_conflict"
        )
        assert (
            await refusal_code(service.save(owner, "it", profile("C1")))
            == "language_learner_revision_conflict"
        )


async def test_goals_are_encrypted_at_rest(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await LearnerService(db).save(owner, "de", profile(goals="Bewerbung in Berlin"))
        await db.commit()
        stored = await db.scalar(
            text("SELECT goals_encrypted FROM language_learners WHERE user_id = :owner"),
            {"owner": owner},
        )
        assert stored and "Berlin" not in stored
        assert decrypt_data(stored) == "Bewerbung in Berlin"


async def test_a_profile_is_private_to_its_account(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        service = LearnerService(db)
        await service.save(owner, "en", profile(variant="en-US"))
        await db.commit()
        assert await service.learners(stranger) == []
        assert (
            await refusal_code(service.delete(stranger, "en", LearnerDeletion(revision=1)))
            == "language_learner_unavailable"
        )
        assert [item.language for item in await service.learners(owner)] == ["en"]


async def test_a_variant_must_belong_to_the_practised_language(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], enabled: None
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        assert (
            await refusal_code(LearnerService(db).save(owner, "de", profile(variant="en-US")))
            == "language_variant_mismatch"
        )


async def test_reads_and_deletion_survive_a_withdrawn_capability(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    monkeypatch.setattr(settings, "language_quarter_enabled", True)
    async with AsyncSession(async_engine) as db:
        service = LearnerService(db)
        await service.save(owner, "fr", profile(explanation_language="en"))
        await db.commit()
        monkeypatch.setattr(settings, "language_quarter_enabled", False)
        assert await refusal_code(service.save(owner, "it", profile())) == "CAPABILITY_DISABLED"
        assert [item.language for item in await service.learners(owner)] == ["fr"]
        await service.delete(owner, "fr", LearnerDeletion(revision=1))
        await db.commit()
        assert (
            await db.scalar(select(LanguageLearner).where(LanguageLearner.user_id == owner))
        ) is None
