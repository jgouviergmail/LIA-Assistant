"""The settings routes of Audio Direct: the view and the keys of the Live door.

The section does one thing (owner decision 2026-12-15): make a key, list it, give it a new
secret, revoke it. No level, no option, no switch of its own: holding a key is the consent,
revoking it withdraws it.

Strictly the account's own: every statement names the session's account, and another account's
key, or a key of the other kind, answers 404 like one that never was. Making and rotating ask
for a recent re-authentication, and the operator's switch guards those two acts alone: reading
and revoking stay open, because a switch removes the capability, never the record (ADR-280).
The deployment's offer is asked the same way: mounted with the API keys' routes, wherever
external access is deployed, the two acts wait for ``audio_direct_deployed()`` and refuse in
the capability guard's own words while it is false — a key made before the operator withdrew
Audio Direct stays listed and revocable. Every answer carries ``Cache-Control: no-store``.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import RATE_LIMIT_EXTERNAL_ACCESS_SETTINGS_WRITE_PER_MINUTE
from src.core.dependencies import get_db
from src.core.session_dependencies import get_current_active_session, require_recent_step_up
from src.domains.auth.dependencies import create_user_rate_limiter
from src.domains.external_access.audio_availability import audio_direct_deployed
from src.domains.external_access.audio_schemas import (
    AudioDirectView,
    AudioKeyCreateRequest,
    IssuedAudioKeyView,
)
from src.domains.external_access.keys import (
    issue_audio_key,
    list_audio_keys,
    revoke_audio_key,
    rotate_audio_key,
)
from src.domains.external_access.settings_view import live_door_url
from src.domains.feature_switches.guard import capability_dependencies, raise_capability_disabled
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.users.models import User

router = APIRouter(prefix="/external-access/audio", tags=["External access"])

rate_limit_writes = create_user_rate_limiter(
    action="external_access_audio_settings_write",
    max_calls=RATE_LIMIT_EXTERNAL_ACCESS_SETTINGS_WRITE_PER_MINUTE,
)


def _no_store(response: Response) -> None:
    """Keep every answer of these routes out of any cache."""
    response.headers["Cache-Control"] = "no-store"


async def _offered() -> None:
    """Making or rotating a key waits for the deployment to offer Audio Direct.

    Raises:
        AuthorizationError: 403 ``capability_disabled`` naming ``external_access``, the answer of
            the capability's own guard, while ``audio_direct_deployed()`` is false.
    """
    if not audio_direct_deployed():
        raise_capability_disabled(PlatformCapability.EXTERNAL_ACCESS)


_WRITE = [Depends(rate_limit_writes), Depends(_no_store)]
# The deployment's offer and the capability guard come first: a closed door says so before
# asking to re-authenticate.
_ACT = [
    Depends(_offered),
    *capability_dependencies(PlatformCapability.EXTERNAL_ACCESS),
    *_WRITE,
]


@router.get(
    "",
    response_model=AudioDirectView,
    dependencies=[Depends(_no_store)],
    summary="Read Audio Direct",
)
async def read_audio_direct(
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> AudioDirectView:
    """The Live door's address and the account's Audio Direct keys.

    Args:
        user: The authenticated account.
        db: Session.

    Returns:
        The settings view; the keys never carry a secret.
    """
    return AudioDirectView(live_url=live_door_url(), keys=await list_audio_keys(db, user.id))


@router.post(
    "/keys",
    response_model=IssuedAudioKeyView,
    status_code=status.HTTP_201_CREATED,
    dependencies=_ACT,
    summary="Make an Audio Direct key",
)
async def create_audio_key(
    payload: AudioKeyCreateRequest,
    user: User = Depends(require_recent_step_up),
    db: AsyncSession = Depends(get_db),
) -> IssuedAudioKeyView:
    """Make a key; its secret is in this answer and nowhere else, ever.

    Args:
        payload: The device's name.
        user: The account, re-authenticated recently.
        db: Session.

    Returns:
        The key and its secret.
    """
    issued = await issue_audio_key(db, user.id, label=payload.label)
    return IssuedAudioKeyView(key=issued.key, secret=issued.secret)


@router.post(
    "/keys/{key_id}/rotate",
    response_model=IssuedAudioKeyView,
    dependencies=_ACT,
    summary="Give an Audio Direct key a new secret",
)
async def rotate_audio(
    key_id: UUID,
    user: User = Depends(require_recent_step_up),
    db: AsyncSession = Depends(get_db),
) -> IssuedAudioKeyView:
    """Give a key a new secret; the previous one stops at once.

    Args:
        key_id: The key.
        user: The account, re-authenticated recently.
        db: Session.

    Returns:
        The key and its new secret.
    """
    issued = await rotate_audio_key(db, user.id, key_id)
    return IssuedAudioKeyView(key=issued.key, secret=issued.secret)


@router.delete(
    "/keys/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=_WRITE,
    summary="Revoke an Audio Direct key",
)
async def revoke_audio(
    key_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Stop a key at once; the next request of its device is refused.

    Args:
        key_id: The key.
        user: The authenticated account.
        db: Session.

    Returns:
        An empty answer.
    """
    await revoke_audio_key(db, user.id, key_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"Cache-Control": "no-store"})
