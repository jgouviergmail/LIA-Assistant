"""The settings view: the person's switch, the one address, the keys, what a Complete key
dispenses here, and the waits a device may ask (the guide writes them in).

The operator's switch of external access is not repeated here: the web reads it at its one door
(`/config`). The switch of permissions without asking is read through what a Complete key
dispenses: nothing when it is off (ADR-420).
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.agents.authority.acts import Act
from src.domains.agents.authority.external_keys import key_dispenses
from src.domains.external_access.keys import list_keys
from src.domains.external_access.preferences import ExternalAccessPreferences
from src.domains.external_access.schemas import ExternalAccessView
from src.domains.users.models import User

#: The device routes, under the API prefix.
_ASSISTANT_PATH = "/assistant"
#: The Live door, under the device routes (spec 2026-12-15 § 5.2).
_LIVE_PATH = "/live"


def rest_resource_url() -> str:
    """The one address a device calls, as the server knows itself.

    Returns:
        ``{api_url}{api_prefix}/assistant``, with no trailing slash.
    """
    return f"{settings.api_url.rstrip('/')}{settings.api_prefix}{_ASSISTANT_PATH}"


def live_door_url() -> str:
    """The address an Audio Direct key opens its voice sessions at.

    Returns:
        ``{api_url}{api_prefix}/assistant/live``, with no trailing slash.
    """
    return f"{rest_resource_url()}{_LIVE_PATH}"


async def external_access_view(db: AsyncSession, user: User) -> ExternalAccessView:
    """Build the settings view of one account.

    Args:
        db: The request's session.
        user: The authenticated account.

    Returns:
        The view; the keys never carry a secret.
    """
    return ExternalAccessView(
        enabled=ExternalAccessPreferences.from_stored(user.external_access_preferences).enabled,
        rest_url=rest_resource_url(),
        keys=await list_keys(db, user.id),
        full_dispenses=full_dispenses(),
        wait_default_seconds=settings.external_access_default_wait_seconds,
        wait_max_seconds=settings.external_access_max_wait_seconds,
    )


def full_dispenses() -> list[str]:
    """The acts a Complete key answers in the person's place on this instance.

    Returns:
        The registry's acts a key dispenses, in its order; empty when the operator switched
        permissions without asking off.
    """
    if not settings.act_authorizations_enabled:
        return []
    return [act.value for act in Act if key_dispenses(act)]
