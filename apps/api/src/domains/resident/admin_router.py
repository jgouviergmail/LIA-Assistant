"""The administration's routes of the lived-in accounts (spec 2026-12-22): administrators only.

Six operations under ``/residents/admin``: the list, the switch of one account, its pause,
the end of a pause, a wake now, and the journal of its sessions. The router resolves a
superuser session before anything else, and every answer carries ``Cache-Control:
no-store`` (addresses, an administrator's words).

The operator's switch guards the ONE act that starts a session, the wake. Reading, the
administrator's switch, a pause and its end stay open whatever it says: a closed
capability starts no session by itself (the sweep asks it at every tick), and a switch
removes the capability, never the record (ADR-280).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.client_ip import resolve_client_ip
from src.core.constants import RATE_LIMIT_RESIDENT_ADMIN_WRITE_PER_MINUTE
from src.core.dependencies import get_db
from src.core.pagination_helpers import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from src.core.session_dependencies import get_current_superuser_session
from src.domains.auth.dependencies import create_user_rate_limiter
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.resident.admin_service import Actor, ResidentAdminService
from src.domains.resident.admin_view import resident_admin_row, resident_admin_rows
from src.domains.resident.repository import ResidentRepository
from src.domains.resident.schemas import (
    ResidentAdminList,
    ResidentAdminRow,
    ResidentPauseRequest,
    ResidentSessionPage,
    ResidentSessionRow,
    ResidentSwitchRequest,
)
from src.domains.users.models import User

rate_limit_writes = create_user_rate_limiter(
    action="resident_admin_write",
    max_calls=RATE_LIMIT_RESIDENT_ADMIN_WRITE_PER_MINUTE,
)


def _no_store(response: Response) -> None:
    """Keep every answer of these routes out of any cache."""
    response.headers["Cache-Control"] = "no-store"


# The administrator is resolved by the ROUTER, so an ordinary account reads « administrators
# only » before a rate limit or the operator's switch can answer instead.
router = APIRouter(
    prefix="/residents/admin",
    tags=["admin", "residents"],
    dependencies=[Depends(get_current_superuser_session), Depends(_no_store)],
)

_WRITE = [Depends(rate_limit_writes)]
_ACT = [*capability_dependencies(PlatformCapability.RESIDENT), *_WRITE]


def _actor(request: Request, admin: User) -> Actor:
    """The administrator as the audit log names them."""
    return Actor(
        user_id=admin.id,
        ip_address=resolve_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@router.get("", response_model=ResidentAdminList, summary="List the lived-in accounts")
async def list_residents(db: AsyncSession = Depends(get_db)) -> ResidentAdminList:
    """Every account declared lived in, with its state, its rhythm and what it cost.

    Args:
        db: Session.

    Returns:
        The accounts and their exact number.
    """
    rows = await resident_admin_rows(db)
    return ResidentAdminList(items=rows, total=len(rows))


@router.put(
    "/{user_id}",
    response_model=ResidentAdminRow,
    dependencies=_WRITE,
    summary="Declare an account lived in, or take it back",
)
async def switch_resident(
    user_id: UUID,
    payload: ResidentSwitchRequest,
    request: Request,
    admin: User = Depends(get_current_superuser_session),
    db: AsyncSession = Depends(get_db),
) -> ResidentAdminRow:
    """Turn the administrator's switch of one account.

    Args:
        user_id: The account.
        payload: The switch.
        request: The request, for the audit log.
        admin: The administrator.
        db: Session.

    Returns:
        The account's row.
    """
    await ResidentAdminService(db).set_enabled(_actor(request, admin), user_id, payload.enabled)
    return await resident_admin_row(db, user_id)


@router.post(
    "/{user_id}/pause",
    response_model=ResidentAdminRow,
    dependencies=_WRITE,
    summary="Pause a lived-in account",
)
async def pause_resident(
    user_id: UUID,
    payload: ResidentPauseRequest,
    request: Request,
    admin: User = Depends(get_current_superuser_session),
    db: AsyncSession = Depends(get_db),
) -> ResidentAdminRow:
    """Pause one account: no session starts, a running one stops at its next step.

    Args:
        user_id: The account.
        payload: The reason, if the administrator gives one.
        request: The request, for the audit log.
        admin: The administrator.
        db: Session.

    Returns:
        The account's row.
    """
    await ResidentAdminService(db).pause(_actor(request, admin), user_id, payload.note)
    return await resident_admin_row(db, user_id)


@router.post(
    "/{user_id}/resume",
    response_model=ResidentAdminRow,
    dependencies=_WRITE,
    summary="End a pause",
)
async def resume_resident(
    user_id: UUID,
    request: Request,
    admin: User = Depends(get_current_superuser_session),
    db: AsyncSession = Depends(get_db),
) -> ResidentAdminRow:
    """End the pause of one account.

    Args:
        user_id: The account.
        request: The request, for the audit log.
        admin: The administrator.
        db: Session.

    Returns:
        The account's row.
    """
    await ResidentAdminService(db).resume(_actor(request, admin), user_id)
    return await resident_admin_row(db, user_id)


@router.post(
    "/{user_id}/wake",
    response_model=ResidentAdminRow,
    dependencies=_ACT,
    summary="Wake a lived-in account now",
)
async def wake_resident(
    user_id: UUID,
    request: Request,
    admin: User = Depends(get_current_superuser_session),
    db: AsyncSession = Depends(get_db),
) -> ResidentAdminRow:
    """Bring the next wake of one account to now; refused while the capability is closed.

    Args:
        user_id: The account.
        request: The request, for the audit log.
        admin: The administrator.
        db: Session.

    Returns:
        The account's row.
    """
    await ResidentAdminService(db).wake_now(_actor(request, admin), user_id)
    return await resident_admin_row(db, user_id)


@router.get(
    "/{user_id}/sessions",
    response_model=ResidentSessionPage,
    summary="Read the journal of an account's sessions",
)
async def list_sessions(
    user_id: UUID,
    page: int = Query(1, ge=1, description="The page, from 1."),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE, description="Its size."),
    db: AsyncSession = Depends(get_db),
) -> ResidentSessionPage:
    """One page of an account's sessions, newest first: facts only.

    Args:
        user_id: The account.
        page: The page, from 1.
        page_size: Its size.
        db: Session.

    Returns:
        The page and the exact total.
    """
    rows, total = await ResidentRepository(db).sessions_page(
        user_id, page=page, page_size=page_size
    )
    return ResidentSessionPage(
        items=[ResidentSessionRow.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
