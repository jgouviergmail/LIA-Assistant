"""Level advice selects its own eligible history before applying its window."""

from datetime import timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import LANGUAGE_CORRECTION_TREND_SESSIONS, LANGUAGE_LEVEL_ADVICE_SESSIONS
from src.domains.language_learning.models import LanguageSessionMetrics
from src.domains.language_learning.progress import read_progress
from src.domains.language_learning.repository import lock_learner
from src.domains.language_learning.schemas import LearnerProfileRequest
from src.domains.language_learning.service import LearnerService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("challenge, expected", [("too_easy", "up"), ("too_hard", "down")])
@pytest.mark.parametrize(
    "activity, level", [("drill", "A2"), ("encounter", "A2"), ("situation", "B1")]
)
async def test_other_practice_does_not_hide_the_latest_sessions_at_the_declared_level(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    challenge: Literal["too_easy", "too_hard"],
    expected: Literal["up", "down"],
    activity: Literal["drill", "encounter", "situation"],
    level: Literal["A2", "B1"],
) -> None:
    monkeypatch.setattr(settings, "language_quarter_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    noise_count = 2 * LANGUAGE_CORRECTION_TREND_SESSIONS
    async with AsyncSession(async_engine) as db:
        await LearnerService(db).save(
            owner, "it", LearnerProfileRequest(level="A2", explanation_language="fr")
        )
        now = await lock_learner(db, owner)
        # Detached metrics are legitimate: sessions expire while progress is retained.
        for index in range(LANGUAGE_LEVEL_ADVICE_SESSIONS + noise_count):
            eligible = index < LANGUAGE_LEVEL_ADVICE_SESSIONS
            at = now - timedelta(days=2) + timedelta(minutes=index)
            db.add(
                LanguageSessionMetrics(
                    user_id=owner,
                    language="it",
                    level="A2" if eligible else level,
                    activity="situation" if eligible else activity,
                    modality="written",
                    objectives_met=1,
                    objectives_total=1,
                    corrections={"agreement" if eligible else "vocabulary": 1},
                    entries_added=0,
                    challenge=challenge if eligible else "right",
                    created_at=at,
                    updated_at=at,
                )
            )
        await db.commit()
        view = await read_progress(db, owner, "it", ZoneInfo("America/Montreal"))
        assert view.level.current == "A2"
        assert view.level.suggestion == expected
        assert view.sessions.total == LANGUAGE_LEVEL_ADVICE_SESSIONS + noise_count
        assert view.corrections.recent == {"vocabulary": LANGUAGE_CORRECTION_TREND_SESSIONS}
        assert view.corrections.previous == {"vocabulary": LANGUAGE_CORRECTION_TREND_SESSIONS}
