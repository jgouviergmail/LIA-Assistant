"""Connectors set up only while their platform capability is on (ADR-280).

A connector that is the door of a platform capability cannot be activated, nor its key
sent to the vendor to be checked, while an operator has that capability switched off:
the person would set up something that does nothing. A key already stored stays
recorded — the switch removes the capability, never the record. Live does the same in
its own connector service (ADR-299).
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.connectors.models import ConnectorType
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability

#: A connector type → the capability it is the door of.
CONNECTOR_CAPABILITY_GATES: Final[Mapping[ConnectorType, PlatformCapability]] = MappingProxyType(
    {ConnectorType.COMPOSIO: PlatformCapability.COMPOSIO}
)


async def require_connector_capability(db: AsyncSession, connector_type: ConnectorType) -> None:
    """Refuse setting a connector up while its capability is off.

    Args:
        db: A session the operator's switch is read with.
        connector_type: The connector being validated or activated.

    Raises:
        AuthorizationError: The connector's capability is off on this instance.
    """
    capability = CONNECTOR_CAPABILITY_GATES.get(connector_type)
    if capability is not None:
        await require_capability_fresh(db, capability)
