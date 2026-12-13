"""The person's vault in the settings: list, keep, replace, delete a login (ADR-419).

Strictly the account's own: every statement names the session's account, and a login of
another account answers 404 like one that never was. No route returns a password — not even a
refused one: the routes are private inputs (`PrivateApplicationInputRoute`), so a request the
validation refuses is answered without a word of what was typed, and no answer is cached.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import RATE_LIMIT_VAULT_WRITE_PER_MINUTE
from src.core.dependencies import get_db
from src.core.private_input_route import PrivateApplicationInputRoute
from src.core.session_dependencies import get_current_active_session
from src.domains.auth.dependencies import create_user_rate_limiter
from src.domains.users.models import User
from src.domains.vault.schemas import (
    VaultLoginCreateRequest,
    VaultLoginResponse,
    VaultLoginUpdateRequest,
    VaultPageResponse,
)
from src.domains.vault.service import VaultService

router = APIRouter(prefix="/vault", tags=["Vault"], route_class=PrivateApplicationInputRoute)

rate_limit_vault_write = create_user_rate_limiter(
    action="vault_write",
    max_calls=RATE_LIMIT_VAULT_WRITE_PER_MINUTE,
)


@router.get("/logins", response_model=VaultPageResponse, summary="List the kept logins")
async def list_vault_logins(
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> VaultPageResponse:
    """Every login the account kept — never a password — and the operator's switch.

    Args:
        user: The authenticated account.
        db: Session.

    Returns:
        The vault's page.
    """
    return await VaultService(db).page(user.id)


@router.post(
    "/logins",
    response_model=VaultLoginResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_vault_write)],
    summary="Keep a login",
)
async def keep_vault_login(
    payload: VaultLoginCreateRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> VaultLoginResponse:
    """Keep a site's identifier and password, sealed.

    Args:
        payload: The site, the identifier, the password.
        user: The authenticated account.
        db: Session.

    Returns:
        The login kept, without its password.
    """
    return await VaultService(db).keep(user.id, payload)


@router.patch(
    "/logins/{login_id}",
    response_model=VaultLoginResponse,
    dependencies=[Depends(rate_limit_vault_write)],
    summary="Replace a login's identifier or password",
)
async def replace_vault_login(
    login_id: UUID,
    payload: VaultLoginUpdateRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> VaultLoginResponse:
    """Replace what the person typed anew; the site never changes.

    Args:
        login_id: The login.
        payload: What is replaced.
        user: The authenticated account.
        db: Session.

    Returns:
        The login, without its password.
    """
    return await VaultService(db).replace(user.id, login_id, payload)


@router.delete(
    "/logins/{login_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(rate_limit_vault_write)],
    summary="Delete a login",
)
async def delete_vault_login(
    login_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Delete a login: LIA can no longer sign in with it.

    Args:
        login_id: The login.
        user: The authenticated account.
        db: Session.

    Returns:
        An empty 204.
    """
    await VaultService(db).delete(user.id, login_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
