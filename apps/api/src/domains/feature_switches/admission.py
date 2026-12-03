"""Fresh capability admission ends its owned transaction before external work."""

from collections.abc import Iterable

from sqlalchemy.exc import SQLAlchemyError

from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.feature_switches.guard import read_capability_revision_fresh
from src.domains.feature_switches.registry import (
    CAPABILITY_SPECS,
    PlatformCapability,
    deployment_allows,
)
from src.domains.system_settings.fence import lock_setting
from src.infrastructure.database.session import get_db_context


async def require_capabilities_fresh_owned(
    capabilities: Iterable[PlatformCapability],
) -> dict[str, int]:
    """Admit against deployment and SQL authority, without retaining a lock.

    Args:
        capabilities: All capabilities the impending invocation requires.

    Returns:
        Admitted capability generations, after the owned transaction ends.

    Raises:
        CapabilityAdmissionError: Disabled deployment/operator policy or unavailable SQL.
        asyncio.CancelledError: Cancellation remains cancellation, never permission.
    """
    ordered = sorted(set(capabilities), key=lambda cap: CAPABILITY_SPECS[cap].setting_key.value)
    if not ordered:
        return {}
    for capability in ordered:
        if not deployment_allows(capability):
            raise CapabilityAdmissionError("CAPABILITY_DISABLED", capability)
    try:
        async with get_db_context() as db:
            for capability in ordered:
                await lock_setting(db, CAPABILITY_SPECS[capability].setting_key, shared=True)
            revisions = {
                capability.value: await read_capability_revision_fresh(db, capability)
                for capability in ordered
            }
        return revisions
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        raise CapabilityAdmissionError("SERVICE_UNAVAILABLE") from exc
