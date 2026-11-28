"""Minutes projection verdicts and pending-source reads share one persistence boundary."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.meetings.models import Meeting, MeetingIndexState, MeetingStatus
from src.domains.rag_spaces.models import RAGDocument
from src.domains.users.models import User


class MeetingIndexRepository(BaseRepository[Meeting]):
    """A queue scan grants no ownership; the document worker and source validator do."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, Meeting)

    async def set_state(
        self,
        meeting_id: UUID,
        *,
        state: MeetingIndexState,
        rag_document_id: UUID | None,
        indexed_at: datetime | None,
        commit: bool = True,
        expected_updated_at: datetime | None = None,
    ) -> None:
        """Record the projection verdict, optionally fenced to a preparation snapshot."""
        statement = update(Meeting).where(Meeting.id == meeting_id)
        if expected_updated_at is not None:
            statement = statement.where(Meeting.updated_at == expected_updated_at)
        await self.db.execute(
            statement.values(
                index_state=state,
                rag_document_id=rag_document_id,
                indexed_at=indexed_at,
            ).execution_options(synchronize_session=False)
        )
        if commit:
            await self.db.commit()

    async def pending(self, *, limit: int, grace_seconds: int) -> list[UUID]:
        """Read a bounded ordered page of pending sources without a live indexing worker."""
        return list(
            await self.db.scalars(
                select(Meeting.id)
                .join(User, User.id == Meeting.user_id)
                .outerjoin(RAGDocument, RAGDocument.id == Meeting.rag_document_id)
                .where(
                    Meeting.status == MeetingStatus.READY,
                    Meeting.stage.is_(None),
                    Meeting.index_state == MeetingIndexState.PENDING,
                    Meeting.report_current.is_not(None),
                    Meeting.updated_at < func.clock_timestamp() - timedelta(seconds=grace_seconds),
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                    or_(
                        RAGDocument.worker_id.is_(None),
                        RAGDocument.lease_expires_at <= func.clock_timestamp(),
                    ),
                )
                .order_by(Meeting.updated_at, Meeting.id)
                .limit(limit)
            )
        )
