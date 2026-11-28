"""Only an explicitly selected currently authorized ticket may enter a rehearsal."""

from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import TRAINING_CONTEXT_MAX_CHARS
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.training.errors import refuse
from src.domains.training.grants import fingerprint
from src.domains.training.schemas import SourcePreview, SourceSelection
from src.domains.workboard.detail_queries import read_visible

#: The section the rehearsal's surface (``training``) files for the selected ticket.
_TICKET: Final = "ticket"


async def selected_ticket(
    db: AsyncSession, owner: UUID, identity: UUID, *, record_read: bool = False
) -> SourcePreview:
    """Read the complete bounded title/description; never load mailbox or personal history.

    With ``record_read`` (the read made for a model or a voice, never a manual preview) the
    consultation is filed in the run's collector: the ticket answered, or it could no longer
    be read — a read that failed is filed as failed, never left unsaid (ADR-263).
    """
    ticket = await read_visible(db, identity, owner)
    if record_read:
        record_surface_consultations(
            surface="training",
            user_id=owner,
            opened=[_TICKET],
            failed=[_TICKET] if ticket is None else [],
            duration_ms=0,
        )
    if ticket is None:
        refuse("training_source_unavailable", 404)
    text = "\n\n".join(part for part in (ticket.title, ticket.description) if part)
    if len(text) > TRAINING_CONTEXT_MAX_CHARS:
        refuse("training_source_too_long", 422)
    return SourcePreview(
        ticket_id=identity, digest=fingerprint("ticket_preview", identity, text), text=text
    )


async def approved_source(
    db: AsyncSession, owner: UUID, selection: SourceSelection | None, *, record_read: bool = False
) -> SourcePreview | None:
    """Reject a stale preview before copying even a single source word."""
    if selection is None:
        return None
    preview = await selected_ticket(db, owner, selection.ticket_id, record_read=record_read)
    if preview.digest != selection.digest:
        refuse("training_source_changed")
    return preview
