"""Progress in one language, computed from records alone: no model, no words, no streak.

The notebook says what is kept and how well it is remembered (FSRS states); the review log
says how often and how well the person reviewed; the session summaries say what the
debriefs found (objectives, correction categories, whether the level felt right). A level
change is only ever SUGGESTED, from the person's last sessions at their declared level.
"""

from collections import Counter
from datetime import date, datetime, time, timedelta
from typing import Final, Literal, get_args
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    LANGUAGE_CORRECTION_TREND_SESSIONS,
    LANGUAGE_LEVEL_ADVICE_SESSIONS,
    LANGUAGE_PROGRESS_WEEKS,
)
from src.core.language_learning import CEFR_LEVELS, CefrLevel, next_level, previous_level
from src.core.training import PracticeLanguage
from src.domains.language_learning.models import (
    LanguageLearner,
    LanguageNotebookEntry,
    LanguageReviewLog,
    LanguageSessionMetrics,
)
from src.domains.language_learning.notebook import status_parts
from src.domains.language_learning.notebook_schemas import NotebookKind, NotebookStatus
from src.domains.language_learning.repository import lock_learner

#: Activities whose difficulty follows the declared level (encounters and drills do not).
_LEVELLED: Final = ("situation", "custom", "review")
_LEVELS: Final[dict[str, CefrLevel]] = {level: level for level in CEFR_LEVELS}


class NotebookCounts(BaseModel):
    """What the notebook holds and where each entry's memory stands."""

    total: int = Field(description="Entries in this language")
    by_kind: dict[NotebookKind, int] = Field(description="Entries per kind")
    by_status: dict[NotebookStatus, int] = Field(description="Entries per memory state")
    due_now: int = Field(description="Entries due for review now")


class ReviewStats(BaseModel):
    """How often and how well the person reviewed."""

    last_7_days: int = Field(description="Reviews in the last seven days")
    last_30_days: int = Field(description="Reviews in the last thirty days")
    recall_rate_30_days: float | None = Field(
        description="Share of the last thirty days' reviews not graded Again; none without reviews"
    )


class WeekPoint(BaseModel):
    """One local week of activity, starting on Monday."""

    week_start: date = Field(description="Monday of the week, in the account's timezone")
    entries_added: int = Field(description="Entries added to the notebook")
    reviews: int = Field(description="Reviews and in-context reuses")
    sessions: int = Field(description="Debriefed sessions")


class SessionStats(BaseModel):
    """What the debriefed sessions found."""

    total: int = Field(description="Debriefed sessions in this language")
    last_30_days: int = Field(description="Debriefed sessions in the last thirty days")
    by_activity: dict[str, int] = Field(description="Debriefed sessions per activity")
    objectives_met: int = Field(description="Objectives met over every debriefed session")
    objectives_total: int = Field(description="Objectives set over every debriefed session")


class CorrectionTrend(BaseModel):
    """Correction categories in the latest sessions against the sessions before them."""

    recent: dict[str, int] = Field(description="Corrections per category, latest sessions")
    previous: dict[str, int] = Field(description="Corrections per category, sessions before")


class LevelAdvice(BaseModel):
    """The declared level and, when the last sessions agree, a suggested change."""

    current: CefrLevel | None = Field(description="Declared level, absent without a profile")
    suggestion: Literal["up", "down"] | None = Field(
        description="Raise or lower the level, when the last sessions at it all agree"
    )


class ProgressView(BaseModel):
    """Progress in one practised language."""

    language: PracticeLanguage = Field(description="Practised language")
    notebook: NotebookCounts = Field(description="The notebook")
    reviews: ReviewStats = Field(description="Reviews")
    weeks: list[WeekPoint] = Field(description="The last weeks of activity, oldest first")
    sessions: SessionStats = Field(description="Debriefed sessions")
    corrections: CorrectionTrend = Field(description="Correction categories over time")
    level: LevelAdvice = Field(description="Declared level and advice")


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _week_start(instant: datetime, zone: ZoneInfo) -> date:
    return _monday(instant.astimezone(zone).date())


async def _notebook(
    db: AsyncSession, owner: UUID, language: str, now: datetime
) -> tuple[NotebookCounts, list[datetime]]:
    rows = (
        await db.execute(
            select(
                LanguageNotebookEntry.kind,
                LanguageNotebookEntry.known,
                LanguageNotebookEntry.reps,
                LanguageNotebookEntry.state,
                LanguageNotebookEntry.stability,
                LanguageNotebookEntry.due_at,
                LanguageNotebookEntry.created_at,
            ).where(
                LanguageNotebookEntry.user_id == owner, LanguageNotebookEntry.language == language
            )
        )
    ).all()
    kinds = Counter(row.kind for row in rows)
    statuses = Counter(status_parts(row.known, row.reps, row.state, row.stability) for row in rows)
    due = sum(1 for row in rows if not row.known and row.reps > 0 and row.due_at <= now)
    counts = NotebookCounts(
        total=len(rows),
        by_kind={kind: kinds.get(kind, 0) for kind in get_args(NotebookKind)},
        by_status={status: statuses.get(status, 0) for status in get_args(NotebookStatus)},
        due_now=due,
    )
    return counts, [row.created_at for row in rows]


async def _reviews(
    db: AsyncSession, owner: UUID, language: str, since: datetime
) -> list[tuple[int, datetime]]:
    rows = await db.execute(
        select(LanguageReviewLog.rating, LanguageReviewLog.reviewed_at).where(
            LanguageReviewLog.user_id == owner,
            LanguageReviewLog.language == language,
            LanguageReviewLog.reviewed_at >= since,
        )
    )
    return [(rating, at) for rating, at in rows.tuples()]


def _review_stats(reviews: list[tuple[int, datetime]], now: datetime) -> ReviewStats:
    month = [rating for rating, at in reviews if at >= now - timedelta(days=30)]
    week = [rating for rating, at in reviews if at >= now - timedelta(days=7)]
    recalled = sum(1 for rating in month if rating > 1)
    return ReviewStats(
        last_7_days=len(week),
        last_30_days=len(month),
        recall_rate_30_days=recalled / len(month) if month else None,
    )


def _weeks(
    now: datetime,
    zone: ZoneInfo,
    added: list[datetime],
    reviews: list[tuple[int, datetime]],
    sessions: list[datetime],
) -> list[WeekPoint]:
    current = _monday(now.astimezone(zone).date())
    starts = [
        current - timedelta(weeks=offset) for offset in range(LANGUAGE_PROGRESS_WEEKS - 1, -1, -1)
    ]
    added_by = Counter(_week_start(at, zone) for at in added)
    reviews_by = Counter(_week_start(at, zone) for _, at in reviews)
    sessions_by = Counter(_week_start(at, zone) for at in sessions)
    return [
        WeekPoint(
            week_start=start,
            entries_added=added_by.get(start, 0),
            reviews=reviews_by.get(start, 0),
            sessions=sessions_by.get(start, 0),
        )
        for start in starts
    ]


def _advice(level: CefrLevel | None, metrics: list[LanguageSessionMetrics]) -> LevelAdvice:
    """Suggest a change only when the last sessions at the declared level all agree."""
    if level is None:
        return LevelAdvice(current=None, suggestion=None)
    latest = [row for row in metrics if row.level == level and row.activity in _LEVELLED]
    signals = {row.challenge for row in latest[:LANGUAGE_LEVEL_ADVICE_SESSIONS]}
    suggestion: Literal["up", "down"] | None = None
    enough = len(latest) >= LANGUAGE_LEVEL_ADVICE_SESSIONS
    if enough and signals == {"too_easy"} and next_level(level):
        suggestion = "up"
    elif enough and signals == {"too_hard"} and previous_level(level):
        suggestion = "down"
    return LevelAdvice(current=level, suggestion=suggestion)


def _corrections(rows: list[LanguageSessionMetrics]) -> CorrectionTrend:
    def total(part: list[LanguageSessionMetrics]) -> dict[str, int]:
        counter: Counter[str] = Counter()
        for row in part:
            counter.update(row.corrections)
        return dict(counter)

    return CorrectionTrend(
        recent=total(rows[:LANGUAGE_CORRECTION_TREND_SESSIONS]),
        previous=total(
            rows[LANGUAGE_CORRECTION_TREND_SESSIONS : 2 * LANGUAGE_CORRECTION_TREND_SESSIONS]
        ),
    )


async def _session_stats(
    db: AsyncSession, owner: UUID, language: str, month: datetime
) -> SessionStats:
    """Totals over EVERY debriefed session, aggregated in SQL (ADR-185: exact, unbounded)."""
    mine = (
        LanguageSessionMetrics.user_id == owner,
        LanguageSessionMetrics.language == language,
    )
    totals = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(LanguageSessionMetrics.created_at >= month),
                func.coalesce(func.sum(LanguageSessionMetrics.objectives_met), 0),
                func.coalesce(func.sum(LanguageSessionMetrics.objectives_total), 0),
            ).where(*mine)
        )
    ).one()
    activities = await db.execute(
        select(LanguageSessionMetrics.activity, func.count())
        .where(*mine)
        .group_by(LanguageSessionMetrics.activity)
    )
    return SessionStats(
        total=int(totals[0]),
        last_30_days=int(totals[1]),
        by_activity={activity: int(count) for activity, count in activities.tuples()},
        objectives_met=int(totals[2]),
        objectives_total=int(totals[3]),
    )


async def read_progress(
    db: AsyncSession, owner: UUID, language: PracticeLanguage, zone: ZoneInfo
) -> ProgressView:
    """Progress in one language, from the account's own records."""
    now = await lock_learner(db, owner)
    first_week = datetime.combine(
        _monday(now.astimezone(zone).date()) - timedelta(weeks=LANGUAGE_PROGRESS_WEEKS - 1),
        time(),
        tzinfo=zone,
    )
    since = min(first_week, now - timedelta(days=30))
    notebook, added = await _notebook(db, owner, language, now)
    reviews = await _reviews(db, owner, language, since)
    mine = (
        LanguageSessionMetrics.user_id == owner,
        LanguageSessionMetrics.language == language,
    )
    latest = list(
        await db.scalars(
            select(LanguageSessionMetrics)
            .where(*mine)
            .order_by(LanguageSessionMetrics.created_at.desc(), LanguageSessionMetrics.id)
            .limit(2 * LANGUAGE_CORRECTION_TREND_SESSIONS)
        )
    )
    recent_sessions = list(
        await db.scalars(
            select(LanguageSessionMetrics.created_at).where(
                *mine, LanguageSessionMetrics.created_at >= first_week
            )
        )
    )
    level = await db.scalar(
        select(LanguageLearner.level).where(
            LanguageLearner.user_id == owner, LanguageLearner.language == language
        )
    )
    levelled = (
        list(
            await db.scalars(
                select(LanguageSessionMetrics)
                .where(
                    *mine,
                    LanguageSessionMetrics.level == level,
                    LanguageSessionMetrics.activity.in_(_LEVELLED),
                )
                .order_by(LanguageSessionMetrics.created_at.desc(), LanguageSessionMetrics.id)
                .limit(LANGUAGE_LEVEL_ADVICE_SESSIONS)
            )
        )
        if level is not None
        else []
    )
    return ProgressView(
        language=language,
        notebook=notebook,
        reviews=_review_stats(reviews, now),
        weeks=_weeks(now, zone, added, reviews, recent_sessions),
        sessions=await _session_stats(db, owner, language, now - timedelta(days=30)),
        corrections=_corrections(latest),
        level=_advice(_LEVELS.get(level or ""), levelled),
    )
