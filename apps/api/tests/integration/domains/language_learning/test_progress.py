"""Progress is computed from the notebook, its reviews and session summaries: no model, no words."""

from datetime import timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.security.utils import encrypt_data
from src.domains.language_learning.models import LanguageSessionMetrics
from src.domains.language_learning.notebook import NotebookService
from src.domains.language_learning.notebook_schemas import EntryCreate, ReviewRequest
from src.domains.language_learning.progress import read_progress
from src.domains.language_learning.repository import lock_learner
from src.domains.language_learning.schemas import LearnerProfileRequest
from src.domains.language_learning.service import LearnerService
from src.domains.training.models import TrainingAttempt, TrainingPayload
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

ZONE = ZoneInfo("America/Montreal")


async def _session(
    db: AsyncSession, owner: UUID, challenge: str, corrections: dict[str, int], ago: timedelta
) -> None:
    """A debriefed Italian session, as the debrief leaves it."""
    now = await lock_learner(db, owner)
    attempt = TrainingAttempt(
        id=uuid4(),
        user_id=owner,
        exercise_id=uuid4(),
        feature="language",
        practice_language="it",
        revision=1,
        modality="written",
        phase="closed",
        created_at=now - ago - timedelta(minutes=5),
        updated_at=now,
        expires_at=now + timedelta(days=3650),
        started_at=now - ago - timedelta(minutes=4),
    )
    db.add(attempt)
    await db.flush()
    db.add(TrainingPayload(id=attempt.id, user_id=owner, content_encrypted=encrypt_data("{}")))
    db.add(
        LanguageSessionMetrics(
            attempt_id=attempt.id,
            user_id=owner,
            language="it",
            level="A2",
            activity="situation",
            situation="order_coffee",
            modality="written",
            objectives_met=2,
            objectives_total=3,
            corrections=corrections,
            entries_added=4,
            challenge=challenge,
            created_at=now - ago,
            updated_at=now - ago,
        )
    )
    await db.flush()


async def test_progress_counts_the_notebook_reviews_sessions_and_corrections(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "language_quarter_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await LearnerService(db).save(
            owner,
            "it",
            LearnerProfileRequest.model_validate({"level": "A2", "explanation_language": "fr"}),
        )
        notebook = NotebookService(db)
        words = [
            await notebook.add(
                owner,
                EntryCreate.model_validate(
                    {"language": "it", "kind": kind, "term": f"termine {index}", "gloss": "g"}
                ),
            )
            for index, kind in enumerate(("word", "word", "expression", "grammar"))
        ]
        for rating in (3, 1):
            await notebook.review(
                owner, words[0].id, ReviewRequest(command_id=uuid4(), rating=rating, mode="typing")
            )
        for ago, challenge, corrections in (
            (timedelta(days=1), "too_easy", {"agreement": 2}),
            (timedelta(days=2), "too_easy", {"agreement": 1, "vocabulary": 1}),
            (timedelta(days=3), "too_easy", {"tense": 3}),
        ):
            await _session(db, owner, challenge, corrections, ago)
        await db.commit()
        view = await read_progress(db, owner, "it", ZONE)
        assert view.notebook.total == 4
        assert view.notebook.by_kind == {"word": 2, "expression": 1, "grammar": 1, "culture": 0}
        assert view.notebook.by_status["new"] == 3 and view.notebook.by_status["learning"] == 1
        assert view.reviews.last_30_days == 2 and view.reviews.recall_rate_30_days == 0.5
        assert view.sessions.total == 3 and view.sessions.objectives_met == 6
        assert view.sessions.objectives_total == 9 and view.sessions.by_activity == {"situation": 3}
        assert view.corrections.recent == {"agreement": 3, "vocabulary": 1, "tense": 3}
        assert view.corrections.previous == {}
        assert (view.level.current, view.level.suggestion) == ("A2", "up")
        assert len(view.weeks) == 8 and sum(week.reviews for week in view.weeks) == 2
        assert sum(week.sessions for week in view.weeks) == 3
        assert sum(week.entries_added for week in view.weeks) == 4
        assert view.weeks[-1].week_start.weekday() == 0


async def test_an_empty_language_reads_zeroes_and_no_advice(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        view = await read_progress(db, owner, "de", ZONE)
        assert view.notebook.total == 0 and view.reviews.recall_rate_30_days is None
        assert view.sessions.total == 0 and view.level.current is None
        assert view.level.suggestion is None
