"""The person's grants in the settings: list, grant, revoke (ADR-418).

Strictly the account's own: every statement names the session's account, and a grant of
another account answers 404 like one that never was. No route lets a grant be made from
anything but what the person typed here — the chat never writes one (ADR-368 §7).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import RATE_LIMIT_ACT_AUTHORIZATIONS_WRITE_PER_MINUTE
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session
from src.domains.agents.authority.schemas import (
    ActAuthorizationGrantRequest,
    ActAuthorizationListResponse,
    ActAuthorizationResponse,
)
from src.domains.agents.authority.service import ActAuthorizationService
from src.domains.auth.dependencies import create_user_rate_limiter
from src.domains.users.models import User

router = APIRouter(prefix="/act-authorizations", tags=["Act authority"])

rate_limit_act_authorizations = create_user_rate_limiter(
    action="act_authorizations_write",
    max_calls=RATE_LIMIT_ACT_AUTHORIZATIONS_WRITE_PER_MINUTE,
)


@router.get("", response_model=ActAuthorizationListResponse, summary="List the grants")
async def list_act_authorizations(
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ActAuthorizationListResponse:
    """Every grant that holds, the acts a grant may name, and the operator's switch.

    Args:
        user: The authenticated account.
        db: Session.

    Returns:
        The settings screen's page.
    """
    return await ActAuthorizationService(db).list_page(user.id)


@router.post(
    "",
    response_model=ActAuthorizationResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_act_authorizations)],
    summary="Grant an act toward a target",
)
async def grant_act_authorization(
    payload: ActAuthorizationGrantRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ActAuthorizationResponse:
    """Stop LIA asking before this act toward this target.

    Args:
        payload: The act, the target's kind and the target as typed.
        user: The authenticated account.
        db: Session.

    Returns:
        The grant that holds.
    """
    return await ActAuthorizationService(db).grant(user.id, payload)


@router.delete(
    "/{grant_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(rate_limit_act_authorizations)],
    summary="Revoke a grant",
)
async def revoke_act_authorization(
    grant_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Withdraw a grant: LIA asks again before that act toward that target.

    Args:
        grant_id: The grant.
        user: The authenticated account.
        db: Session.

    Returns:
        An empty 204.
    """
    await ActAuthorizationService(db).revoke(user.id, grant_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
