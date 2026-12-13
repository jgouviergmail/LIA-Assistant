"""The person's takeover of a browser page, and the sign-ins they kept (ADR-403).

- ``POST /browser/takeovers/{id}/ticket``: the owner of a waiting page gets ONE live-view
  connection, valid a minute (the browser's session cookie never reaches the socket). A page
  its owner already gave back is said so (409 ``GIVEN_BACK``): nothing opens, and a page that
  forgot the hand-back answers the card instead of declining it.
- ``WS /browser/takeovers/live?ticket=``: the live view itself (``takeover_live``).
- ``GET`` / ``DELETE /browser/site-sessions``: the sign-ins the person kept, per site — the
  RECORD, readable and revocable whatever the takeover switch says (ADR-280).

Every read is the person's own: a request or a kept sign-in of another account is « not
found », never « forbidden ».
"""

from __future__ import annotations

from contextlib import suppress
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Query, WebSocket, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.dependencies import get_db
from src.core.exceptions import ResourceConflictError, raise_not_found_or_unauthorized
from src.core.session_dependencies import get_current_active_session
from src.domains.agents.browser import site_sessions, takeover
from src.domains.agents.browser.takeover_live import LiveEndedMessage, serve_live_view
from src.domains.agents.browser.takeover_schemas import (
    SiteSessionListResponse,
    SiteSessionResponse,
    TakeoverTicketResponse,
)
from src.domains.users.models import User
from src.infrastructure.observability.metrics_browser import browser_pool_events_total
from src.infrastructure.rate_limiting.redis_limiter import get_rate_limiter

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/browser", tags=["Browser"])

#: Closing codes the client reads (RFC 6455 private range).
_CLOSE_INVALID_TICKET = 4001
_CLOSE_RATE_LIMITED = 4029


@router.post(
    "/takeovers/{takeover_id}/ticket",
    response_model=TakeoverTicketResponse,
    summary="Open the live view of a page waiting for the person",
)
async def issue_takeover_ticket(
    takeover_id: str,
    user: User = Depends(get_current_active_session),
) -> TakeoverTicketResponse:
    """One connection to the page the agent handed to this person, valid a minute.

    Raises:
        ResourceConflictError: The person already gave this page back (``GIVEN_BACK``).
        ResourceNotFoundError: No page of theirs waits under this id, or the switch is off.
    """
    request = await takeover.request_of(takeover_id)
    if request is None and await takeover.given_back(takeover_id, by=str(user.id)):
        # What the server saw, said to its owner: nothing is left to open, and what is owed
        # is the card's answer. A page that forgot the hand-back (a reload, a view whose end
        # never arrived) then answers « done » instead of declining for the person. The
        # record outlives the switch (ADR-280): saying it opens nothing.
        raise ResourceConflictError("browser_takeover", detail={"error_code": "GIVEN_BACK"})
    if request is None or request.user_id != str(user.id) or not settings.browser_takeover_enabled:
        raise_not_found_or_unauthorized("browser_takeover")
    limiter = await get_rate_limiter()
    if not await limiter.acquire(
        key=f"browser:takeover:ticket:{user.id}",
        max_calls=settings.browser_rate_limit_write_calls,
        window_seconds=settings.browser_rate_limit_write_window,
    ):
        raise_not_found_or_unauthorized("browser_takeover")
    return TakeoverTicketResponse(
        ticket=await takeover.issue_ticket(request),
        site=request.site,
        reason=request.reason,
        expires_at=request.expires_at,
    )


@router.websocket("/takeovers/live")
async def takeover_live(
    websocket: WebSocket,
    ticket: Annotated[
        str, Query(min_length=16, max_length=64, description="The live view's ticket")
    ],
) -> None:
    """The live view: frames out, the person's commands in, until they let go."""
    request = await takeover.redeem_ticket(ticket)
    if request is None or not settings.browser_takeover_enabled:
        await websocket.close(code=_CLOSE_INVALID_TICKET, reason="invalid or expired ticket")
        return
    await websocket.accept()
    outcome = await serve_live_view(websocket, request)
    if outcome == "done":
        # What the server saw: written BEFORE the client hears of it, so the card's answer
        # that follows finds its attestation (``tools/browser_handover``).
        await takeover.mark_given_back(request)
    elif outcome in ("cancelled", "expired"):
        await takeover.close_request(request.takeover_id)
    browser_pool_events_total.labels(event=f"takeover_{outcome}").inc()
    logger.info("browser_takeover_ended", outcome=outcome, reason=request.reason)
    with suppress(Exception):  # the person may already be gone: nothing left to tell
        await websocket.send_json(LiveEndedMessage(outcome=outcome).model_dump(mode="json"))
        await websocket.close()


@router.get(
    "/site-sessions",
    response_model=SiteSessionListResponse,
    summary="List the sign-ins the person kept, per site",
)
async def list_site_sessions(
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> SiteSessionListResponse:
    """Every kept sign-in of the account, the most recently kept first."""
    rows = await site_sessions.kept_sites(db, user.id)
    items = [SiteSessionResponse.model_validate(row) for row in rows]
    return SiteSessionListResponse(items=items, total=len(items))


@router.delete(
    "/site-sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Forget a kept sign-in",
)
async def forget_site_session(
    session_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> None:
    """The next task on that site starts signed out."""
    if not await site_sessions.forget(db, user.id, session_id):
        raise_not_found_or_unauthorized("browser_site_session", session_id)
    await db.commit()


__all__ = ["router"]
