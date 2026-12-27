"""What the settings read of LIA's own mailbox (spec 2026-12-23).

The reading stays open when an operator switches the capability off: a mailbox already
connected is a record the person must still see and be able to remove. The acts are
elsewhere — connecting is ``GET /connectors/lia-mailbox/authorize`` (guarded by the
capability), removing is ``DELETE /connectors/{id}`` like any connector.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.lia_mailbox.schemas import LiaMailboxView
from src.domains.lia_mailbox.view import read_mailbox_view
from src.domains.users.models import User

router = APIRouter(prefix="/lia-mailbox", tags=["LIA mailbox"])


@router.get(
    "",
    response_model=LiaMailboxView,
    summary="The mailbox the person connected for LIA",
    description=(
        "Whether a mailbox is connected for LIA, its address and what its connection "
        "could check. Read from LIA's own record: no provider call."
    ),
)
async def get_lia_mailbox(
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> LiaMailboxView:
    """The state of the signed-in account's mailbox for LIA."""
    return await read_mailbox_view(db, current_user.id)
