"""Owner-scoped library and revision queries for short-lived sessions."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from src.core.repository import BaseRepository
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.domains.writing.models import WritingDocument, WritingReceipt, WritingRevision


class WritingRepository(BaseRepository[WritingDocument]):
    """Read owner-filtered rows, keeping originals and old prose out of lists."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, WritingDocument)

    async def owned(self, owner: UUID, document: UUID) -> WritingDocument:
        """Resolve a private identity without administrative bypass."""
        row = await self.db.scalar(
            select(WritingDocument).where(
                WritingDocument.id == document, WritingDocument.user_id == owner
            )
        )
        check_resource_ownership_by_user_id(row, owner, "writing_document")
        assert row is not None
        return row

    async def page(
        self, owner: UUID, archived: bool, offset: int, limit: int
    ) -> tuple[list[WritingDocument], int]:
        """Page metadata by activity, with an exact total from one SQL snapshot."""
        with_state = (
            WritingDocument.archived_at.is_not(None)
            if archived
            else WritingDocument.archived_at.is_(None)
        )
        visible = (WritingDocument.user_id == owner, with_state)
        totals = (
            select(func.count().label("total"))
            .select_from(WritingDocument)
            .where(*visible)
            .subquery()
        )
        page = (
            select(WritingDocument.id)
            .where(*visible)
            .order_by(WritingDocument.updated_at.desc(), WritingDocument.id.desc())
            .offset(offset)
            .limit(limit)
            .subquery()
        )
        # The outer join preserves the count on an empty or out-of-range page.
        rows = (
            await self.db.execute(
                select(WritingDocument, totals.c.total)
                .select_from(totals)
                .outerjoin(page, true())
                .outerjoin(WritingDocument, WritingDocument.id == page.c.id)
                .order_by(WritingDocument.updated_at.desc(), WritingDocument.id.desc())
            )
        ).all()
        return [document for document, _ in rows if document is not None], int(rows[0][1])

    async def capacity(self, owner: UUID) -> tuple[int, int]:
        """Read exact figures under the writer's account fence."""
        statement = select(func.count(), func.coalesce(func.sum(WritingDocument.stored_bytes), 0))
        count, size = (
            await self.db.execute(statement.where(WritingDocument.user_id == owner))
        ).one()
        return int(count), int(size)

    async def revision(self, document: UUID, number: int) -> WritingRevision | None:
        """Read one exact revision of an already-authorized document."""
        revision: WritingRevision | None = await self.db.scalar(
            select(WritingRevision)
            .where(WritingRevision.document_id == document, WritingRevision.number == number)
            .options(undefer(WritingRevision.content_encrypted))
        )
        return revision

    async def history(
        self, document: UUID, head: int, offset: int, limit: int
    ) -> tuple[list[WritingRevision], int]:
        """Page editorial checkpoints, excluding library-state receipts from the exact count."""
        visible = (
            WritingRevision.document_id == document,
            WritingRevision.number <= head,
            WritingRevision.kind != "archive",
        )
        total = (
            select(func.count().label("total"))
            .select_from(WritingRevision)
            .where(*visible)
            .subquery()
        )
        page = (
            select(WritingRevision.id)
            .where(*visible)
            .order_by(WritingRevision.number.desc(), WritingRevision.id.desc())
            .offset(offset)
            .limit(limit)
            .subquery()
        )
        rows = (
            await self.db.execute(
                select(WritingRevision, total.c.total)
                .select_from(total)
                .outerjoin(page, true())
                .outerjoin(WritingRevision, WritingRevision.id == page.c.id)
                .order_by(WritingRevision.number.desc(), WritingRevision.id.desc())
            )
        ).all()
        return [row for row, _ in rows if row is not None], int(rows[0][1])

    async def receipt(self, owner: UUID, command: UUID) -> WritingReceipt | None:
        """Find a replay only within the requesting owner's namespace."""
        receipt: WritingReceipt | None = await self.db.scalar(
            select(WritingReceipt).where(
                WritingReceipt.user_id == owner, WritingReceipt.command_id == command
            )
        )
        return receipt

    async def prune_receipts(self, owner: UUID, now: datetime) -> int:
        """Expire old receipts on the next command and return the true live count."""
        await self.db.execute(
            delete(WritingReceipt).where(
                WritingReceipt.user_id == owner, WritingReceipt.expires_at <= now
            )
        )
        count = await self.db.scalar(select(func.count()).where(WritingReceipt.user_id == owner))
        return int(count or 0)
