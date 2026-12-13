"""The settings routes of external access: the view, the person's switch, the keys.

Strictly the account's own: every statement names the session's account, and another account's
key answers 404 like one that never was. Making, rotating and changing the level of a key ask for
a recent re-authentication. Every answer carries ``Cache-Control: no-store``: a secret, or a list
of keys, is never kept by a cache on its way.

The operator's switch guards the ACTS that add or widen a door (make, rotate, change a level);
reading, turning the person's switch off, the answer option and revoking stay open, because a
switch removes the capability, never the record (ADR-280).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import RATE_LIMIT_EXTERNAL_ACCESS_SETTINGS_WRITE_PER_MINUTE
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session, require_recent_step_up
from src.domains.auth.dependencies import create_user_rate_limiter
from src.domains.external_access.keys import (
    change_level,
    issue_key,
    revoke_key,
    rotate_key,
    set_concise_answers,
)
from src.domains.external_access.preferences import set_external_access_enabled
from src.domains.external_access.schemas import (
    ExternalAccessView,
    IssuedKeyView,
    KeyCreateRequest,
    KeyLevelRequest,
    KeyOptionsRequest,
    KeyView,
    PreferencesUpdateRequest,
    PreferencesView,
)
from src.domains.external_access.settings_view import external_access_view
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.users.models import User

router = APIRouter(prefix="/external-access", tags=["External access"])

rate_limit_writes = create_user_rate_limiter(
    action="external_access_settings_write",
    max_calls=RATE_LIMIT_EXTERNAL_ACCESS_SETTINGS_WRITE_PER_MINUTE,
)


def _no_store(response: Response) -> None:
    """Keep every answer of these routes out of any cache."""
    response.headers["Cache-Control"] = "no-store"


_WRITE = [Depends(rate_limit_writes), Depends(_no_store)]
# The capability guard comes first: a closed door says so before asking to re-authenticate.
_ACT = [*capability_dependencies(PlatformCapability.EXTERNAL_ACCESS), *_WRITE]


@router.get(
    "",
    response_model=ExternalAccessView,
    dependencies=[Depends(_no_store)],
    summary="Read external access",
)
async def read_external_access(
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ExternalAccessView:
    """The person's switch, the operator's ceilings, the address and the keys.

    Args:
        user: The authenticated account.
        db: Session.

    Returns:
        The settings view.
    """
    return await external_access_view(db, user)


@router.patch(
    "/preferences",
    response_model=PreferencesView,
    dependencies=_WRITE,
    summary="Turn the person's switch",
)
async def update_preferences(
    payload: PreferencesUpdateRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> PreferencesView:
    """Turn external access on or off for this account; the keys stay.

    Args:
        payload: The switch's new state.
        user: The authenticated account.
        db: Session.

    Returns:
        The stored switch.
    """
    stored = await set_external_access_enabled(db, user.id, payload.enabled)
    return PreferencesView(enabled=stored.enabled)


@router.post(
    "/keys",
    response_model=IssuedKeyView,
    status_code=status.HTTP_201_CREATED,
    dependencies=_ACT,
    summary="Make a key",
)
async def create_key(
    payload: KeyCreateRequest,
    user: User = Depends(require_recent_step_up),
    db: AsyncSession = Depends(get_db),
) -> IssuedKeyView:
    """Make a key; its secret is in this answer and nowhere else, ever.

    Args:
        payload: The label, the level and the answer option.
        user: The account, re-authenticated recently.
        db: Session.

    Returns:
        The key and its secret.
    """
    issued = await issue_key(
        db,
        user.id,
        label=payload.label,
        level=payload.level,
        concise_answers=payload.concise_answers,
    )
    return IssuedKeyView(key=issued.key, secret=issued.secret)


@router.post(
    "/keys/{key_id}/rotate",
    response_model=IssuedKeyView,
    dependencies=_ACT,
    summary="Give a key a new secret",
)
async def rotate(
    key_id: UUID,
    user: User = Depends(require_recent_step_up),
    db: AsyncSession = Depends(get_db),
) -> IssuedKeyView:
    """Give a key a new secret; the previous one stops at once.

    Args:
        key_id: The key.
        user: The account, re-authenticated recently.
        db: Session.

    Returns:
        The key and its new secret.
    """
    issued = await rotate_key(db, user.id, key_id)
    return IssuedKeyView(key=issued.key, secret=issued.secret)


@router.patch(
    "/keys/{key_id}/level",
    response_model=KeyView,
    dependencies=_ACT,
    summary="Change a key's level",
)
async def update_level(
    key_id: UUID,
    payload: KeyLevelRequest,
    user: User = Depends(require_recent_step_up),
    db: AsyncSession = Depends(get_db),
) -> KeyView:
    """Change a key's level; its secret stays.

    Args:
        key_id: The key.
        payload: The new level.
        user: The account, re-authenticated recently.
        db: Session.

    Returns:
        The key as it now is.
    """
    return await change_level(db, user.id, key_id, payload.level)


@router.patch(
    "/keys/{key_id}",
    response_model=KeyView,
    dependencies=_WRITE,
    summary="Turn a key's answer option",
)
async def update_options(
    key_id: UUID,
    payload: KeyOptionsRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> KeyView:
    """Turn a key's « concise answers » option.

    Args:
        key_id: The key.
        payload: The option's new state.
        user: The authenticated account.
        db: Session.

    Returns:
        The key as it now is.
    """
    return await set_concise_answers(db, user.id, key_id, payload.concise_answers)


@router.delete(
    "/keys/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=_WRITE,
    summary="Revoke a key",
)
async def revoke(
    key_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Stop a key at once; the next call of its device is refused.

    Args:
        key_id: The key.
        user: The authenticated account.
        db: Session.

    Returns:
        An empty answer.
    """
    await revoke_key(db, user.id, key_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"Cache-Control": "no-store"})
