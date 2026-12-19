"""The feed's meetings (ADR-422): the minutes ready since the window began.

A meeting whose minutes are ready is a card, dated by the end of its recording (owner decision
2026-12-14: nothing records when the minutes became ready). Its words are the current minutes':
their title, their first point (``meetings/render.first_point``) and what they hold. Only the
columns a card reads are loaded — never the transcript. Offered while the instance offers
meetings; a card opens the meeting.
"""

from __future__ import annotations

from datetime import datetime
from typing import ClassVar
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import load_only

from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.feed.constants import FEED_EXCERPT_MAX_CHARS, FEED_TITLE_MAX_CHARS, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedFact, FeedTarget
from src.domains.feed.sources.base import LocalSource, SourceContext, SourceResult, capped
from src.domains.feed.sources.text import clipped
from src.domains.meetings.models import Meeting, MeetingStatus
from src.domains.meetings.render import first_point
from src.domains.meetings.schemas import MeetingReport
from src.infrastructure.database.session import get_db_context


def _ended() -> ColumnElement[datetime]:
    return func.coalesce(Meeting.stopped_at, Meeting.started_at)


def _ready_since(user_id: UUID, since: datetime) -> tuple[ColumnElement[bool], ...]:
    return (Meeting.user_id == user_id, Meeting.status == MeetingStatus.READY, _ended() >= since)


def meeting_card(meeting: Meeting) -> FeedCardDraft:
    """A meeting's card: its minutes' title, their first point and what they hold."""
    report = (
        MeetingReport.model_validate(meeting.report_current) if meeting.report_current else None
    )
    return FeedCardDraft(
        kind=FeedKind.MEETING,
        item_key=str(meeting.id),
        occurred_at=meeting.stopped_at or meeting.started_at,
        title=clipped(report.title if report else None, FEED_TITLE_MAX_CHARS) or "",
        excerpt=clipped(first_point(report), FEED_EXCERPT_MAX_CHARS) if report else None,
        facts=(
            FeedFact(
                label_key="meeting_minutes",
                values={
                    "duration_seconds": meeting.audio_duration_seconds,
                    "participants": len(report.participants) if report else 0,
                    "actions": (
                        sum(len(section.action_items) for section in report.sections)
                        if report
                        else 0
                    ),
                },
            ),
        ),
        target=FeedTarget(type="meeting", params={"id": str(meeting.id)}),
    )


class MeetingSource(LocalSource):
    """The meetings whose minutes are ready, recorded during the window."""

    kind: ClassVar[FeedKind] = FeedKind.MEETING

    async def available(self, ctx: SourceContext) -> bool:
        """Offered while the instance offers meetings."""
        return await is_capability_enabled(PlatformCapability.MEETINGS)

    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult:
        """The window's ready meetings, the most recently ended first, with their exact total."""
        window = _ready_since(ctx.user.id, ctx.since)
        async with get_db_context() as db:
            meetings = (
                await db.execute(
                    select(Meeting)
                    .options(
                        load_only(
                            Meeting.id,
                            Meeting.started_at,
                            Meeting.stopped_at,
                            Meeting.audio_duration_seconds,
                            Meeting.report_current,
                            raiseload=True,
                        )
                    )
                    .where(*window)
                    .order_by(_ended().desc(), Meeting.id.asc())
                    .limit(ctx.cap)
                )
            ).scalars()
            cards = [meeting_card(meeting) for meeting in meetings]
            total = await db.scalar(select(func.count()).select_from(Meeting).where(*window))
        return capped(self.kind, cards, int(total or 0), ctx.cap)
