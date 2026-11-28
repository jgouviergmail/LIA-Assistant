"""Read precisely an explicitly selected native ticket; no mailbox, history or hidden context."""

from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import FOCUS_COACH_INPUT_MAX_CHARS
from src.domains.focus.attempt_schemas import SourcePreview
from src.domains.focus.errors import refuse
from src.domains.focus.grants import fingerprint
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.workboard.detail_queries import read_visible

#: The one section the coach's surface (``focus_coach``) files: the selected ticket.
_TICKET: Final = "ticket"


async def selected_ticket(
    db: AsyncSession, owner: UUID, ticket_id: UUID, *, record_read: bool = False
) -> SourcePreview:
    """Return the complete bounded title and description under current native visibility.

    With ``record_read`` (the read made for a model, never a manual preview) the consultation
    is filed in the run's collector: the ticket answered, or it could no longer be read — a
    read that failed is filed as failed, never left unsaid (ADR-263).
    """
    ticket = await read_visible(db, ticket_id, owner)
    if record_read:
        record_surface_consultations(
            surface="focus_coach",
            user_id=owner,
            opened=[_TICKET],
            failed=[_TICKET] if ticket is None else [],
            duration_ms=0,
        )
    if ticket is None:
        refuse("focus_source_unavailable", 404)
    text = "\n\n".join(part for part in (ticket.title, ticket.description) if part)
    if len(text) > FOCUS_COACH_INPUT_MAX_CHARS:
        refuse("focus_context_too_long", 422)
    return SourcePreview(ticket_id=ticket.id, digest=fingerprint(text), text=text)
