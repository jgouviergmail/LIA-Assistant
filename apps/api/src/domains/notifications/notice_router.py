"""The banner's unread notices: read, mark one as read, mark all as read (ADR-406).

Mounted where the instance offers the banner. Marking as read takes the notice out of
the banner and nothing else: the message or the SMS it pointed at stays where it is.
Every change is said to the account's other tabs and devices after the commit.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    NOTIFICATION_NOTICES_PAGE_SIZE_DEFAULT,
    NOTIFICATION_NOTICES_PAGE_SIZE_MAX,
)
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.notifications.notice_reader import read_notices
from src.domains.notifications.notice_schemas import (
    NoticeDismissal,
    NoticeDismissalResult,
    NoticePage,
)
from src.domains.notifications.notices import dismiss_notice, dismiss_notices
from src.domains.users.models import User

router = APIRouter(prefix="/notifications/notices", tags=["notifications"])


@router.get("", response_model=NoticePage, summary="The unread notices of the banner")
async def list_notices(
    limit: int = Query(
        NOTIFICATION_NOTICES_PAGE_SIZE_DEFAULT,
        ge=1,
        le=NOTIFICATION_NOTICES_PAGE_SIZE_MAX,
        description=f"Page size (max {NOTIFICATION_NOTICES_PAGE_SIZE_MAX}).",
    ),
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> NoticePage:
    """The newest unread notices, their exact total and the read's instant."""
    return await read_notices(db, current_user.id, limit=limit)


@router.delete(
    "/{notice_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark one notice as read",
)
async def mark_notice_read(
    notice_id: UUID,
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Take one notice out of the banner; already gone (another device) is not an error."""
    await dismiss_notice(db, user_id=current_user.id, notice_id=notice_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/dismiss",
    response_model=NoticeDismissalResult,
    summary="Mark every notice of the page's instant as read",
)
async def mark_notices_read(
    request: NoticeDismissal,
    current_user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> NoticeDismissalResult:
    """Take out every notice that had arrived when the page was read."""
    dismissed = await dismiss_notices(db, user_id=current_user.id, up_to=request.up_to)
    await db.commit()
    return NoticeDismissalResult(dismissed=dismissed)


__all__ = ["router"]
