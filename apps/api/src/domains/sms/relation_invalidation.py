"""A new exchange invalidates existing SMS-derived prose without scheduling a model.

A relationship debrief that read the SMS section was written from the exchanges it saw; an SMS
received or sent since makes it stale, so its text is dropped and rebuilt on the next open.
"""

from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.relations.debrief.models import DebriefState, RelationDebrief
from src.domains.sms.schemas import IngestItemReceipt


async def invalidate_sms_debriefs(
    db: AsyncSession, owner: UUID, receipts: list[IngestItemReceipt]
) -> None:
    """Drop the SMS-derived debriefs when an ingestion batch stored at least one SMS."""
    if not any(item.verdict == "stored" for item in receipts):
        return
    await forget_sms_debriefs(db, owner)


async def forget_sms_debriefs(db: AsyncSession, owner: UUID) -> None:
    """Drop every ready debrief of the owner that read the SMS section, in the caller's transaction."""
    await db.execute(
        update(RelationDebrief)
        .where(
            RelationDebrief.user_id == owner,
            RelationDebrief.state == DebriefState.READY,
            RelationDebrief.sections_used.contains(["sms"]),
        )
        .values(evidence_digest=None, body=None)
    )
