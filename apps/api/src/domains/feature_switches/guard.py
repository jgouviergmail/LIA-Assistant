"""Route dependency refusing a switched-off capability.

Hiding a capability's tools from the planner keeps the assistant honest;
this is what actually ENFORCES the switch. A direct HTTP call, a replayed
request, or a client that remembers an old endpoint all land here.

One factory serves every capability, so guarding a router is a single line:

    router = APIRouter(
        prefix="/attachments",
        dependencies=[Depends(require_capability(PlatformCapability.ATTACHMENTS))],
    )

The refusal carries a stable code and the capability name, never a sentence:
the frontend says WHICH feature is off, in the reader's language.

Created: 2026-08-06 (live-demonstrator programme, lot 3)
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import NoReturn

import structlog
from fastapi import Depends, params
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import CAPABILITY_DISABLED_ERROR_CODE
from src.core.exceptions import AuthorizationError
from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.feature_switches.registry import (
    CAPABILITY_SPECS,
    PlatformCapability,
    is_capability_enabled,
)
from src.domains.system_settings.models import SystemSetting
from src.domains.system_settings.registry import decode_bool

logger = structlog.get_logger(__name__)


async def _read_capability_fresh(
    db: AsyncSession, capability: PlatformCapability, *, with_revision: bool
) -> int:
    """One authority check, selecting only the fields its caller needs."""
    spec = CAPABILITY_SPECS[capability]
    if not bool(getattr(settings, spec.env_flag, False)):
        raise CapabilityAdmissionError("CAPABILITY_DISABLED", capability)
    try:
        revision = 0
        if with_revision:
            row = await db.scalar(
                select(SystemSetting).where(SystemSetting.key == spec.setting_key)
            )
            raw = row.value if row is not None else None
            revision = row.revision if row is not None else 0
        else:
            raw = await db.scalar(
                select(SystemSetting.value).where(SystemSetting.key == spec.setting_key)
            )
    except SQLAlchemyError as exc:
        raise CapabilityAdmissionError("SERVICE_UNAVAILABLE") from exc
    if raw is not None and not decode_bool(raw):
        raise CapabilityAdmissionError("CAPABILITY_DISABLED", capability)
    return revision


async def require_capability_fresh(db: AsyncSession, capability: PlatformCapability) -> None:
    """Management reads and confirmed writes refuse on unavailable operator authority."""
    await _read_capability_fresh(db, capability, with_revision=False)


async def read_capability_revision_fresh(db: AsyncSession, capability: PlatformCapability) -> int:
    """Read value and generation together when a caller must retain source provenance."""
    return await _read_capability_fresh(db, capability, with_revision=True)


def raise_capability_disabled(capability: PlatformCapability) -> NoReturn:
    """Refuse a request in the words a closed capability's routes answer with.

    Args:
        capability: The capability the request needs.

    Raises:
        AuthorizationError: 403, ``error_code`` ``capability_disabled``, naming the capability.
    """
    raise AuthorizationError(
        detail={
            # Technical, for logs and the admin API.
            "error": f"Capability '{capability.value}' is disabled on this instance",
            # What the client localizes on.
            "error_code": CAPABILITY_DISABLED_ERROR_CODE,
            "capability": capability.value,
        },
        capability=capability.value,
    )


def require_capability(
    capability: PlatformCapability,
) -> Callable[[], Awaitable[None]]:
    """Build a FastAPI dependency that refuses when ``capability`` is off.

    Args:
        capability: The capability the guarded routes need.

    Returns:
        An async dependency raising 403 when the capability is disabled.
    """

    async def _guard() -> None:
        if await is_capability_enabled(capability):
            return
        logger.info("capability_route_refused", capability=capability.value)
        raise_capability_disabled(capability)

    # Bound per capability (never a shared closure variable) and named after
    # it: FastAPI prints dependency names, and a row of identical "<lambda>"
    # entries makes a misconfiguration unreadable.
    _guard.__name__ = f"require_capability_{capability.value}"
    return _guard


def capability_dependencies(
    capability: PlatformCapability,
) -> Sequence[params.Depends]:
    """Router-level dependency list guarding one capability.

    Sugar over ``Depends(require_capability(...))`` so a guarded router reads
    as one line and one import:

        router = APIRouter(
            prefix="/skills",
            dependencies=capability_dependencies(PlatformCapability.SKILLS),
        )

    Args:
        capability: The capability the router needs.

    Returns:
        A dependency list ready for ``APIRouter(dependencies=...)``.
    """
    return [Depends(require_capability(capability))]
