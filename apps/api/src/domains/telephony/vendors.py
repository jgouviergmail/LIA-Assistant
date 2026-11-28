"""Which vendor phones for an account — the registry of the telephony seam (ADR-393).

ONE table, keyed by the connector a vendor's credentials are stored under. The
``telephony`` connector category is exclusive (one active provider per
account), so « the account's telephony connector » is a single row whichever
vendor it names: every reader that used to ask for ONE connector type asks
here instead.

A connector type of the category without a vendor refuses the boot (ADR-085):
the dial path indexes this table without a fallback, and a silent default
would phone through the wrong vendor's API.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Final
from uuid import UUID

from src.domains.connectors.models import (
    CONNECTOR_FUNCTIONAL_CATEGORIES,
    Connector,
    ConnectorStatus,
    ConnectorType,
)
from src.domains.telephony.elevenlabs_vendor import ElevenLabsTelephony
from src.domains.telephony.fishaudio_vendor import FishAudioTelephony

if TYPE_CHECKING:
    from src.domains.connectors.service import ConnectorService
    from src.domains.telephony.vendor import TelephonyVendor

#: The connector category telephony vendors belong to.
TELEPHONY_CATEGORY: Final = "telephony"

#: Every telephony vendor, by the connector its credentials are stored under.
TELEPHONY_VENDORS: Final[Mapping[ConnectorType, TelephonyVendor]] = {
    vendor.connector_type: vendor for vendor in (ElevenLabsTelephony(), FishAudioTelephony())
}

#: How a caller finds the vendor of a connector — the seam the tests replace.
VendorResolver = Callable[[ConnectorType], "TelephonyVendor"]


def telephony_connector_types() -> tuple[ConnectorType, ...]:
    """The connector types of the telephony category, in a stable order."""
    return tuple(
        sorted(CONNECTOR_FUNCTIONAL_CATEGORIES[TELEPHONY_CATEGORY], key=lambda kind: kind.value)
    )


def telephony_vendor(connector_type: ConnectorType) -> TelephonyVendor:
    """The vendor whose credentials a connector type stores.

    Args:
        connector_type: A connector type of the telephony category.

    Returns:
        Its vendor; the boot assert guarantees one exists.
    """
    return TELEPHONY_VENDORS[connector_type]


def assert_telephony_vendor_completeness() -> None:
    """Refuse to boot on a telephony connector type no vendor answers for, or the reverse.

    Raises:
        RuntimeError: Naming the connector types without a vendor, and the
            vendors filed under a type outside the category.
    """
    declared = set(telephony_connector_types())
    served = set(TELEPHONY_VENDORS)
    missing = sorted(kind.value for kind in declared - served)
    stray = sorted(kind.value for kind in served - declared)
    if missing or stray:
        raise RuntimeError(
            "telephony vendors and the telephony connector category disagree: "
            f"without a vendor {missing}, outside the category {stray}"
        )


async def telephony_connectors(connectors: ConnectorService, user_id: UUID) -> list[Connector]:
    """Every telephony connector the account holds, whatever its vendor or its status.

    Args:
        connectors: The connector service of the caller's session.
        user_id: The account.

    Returns:
        The rows, in the category's stable order — at most one per vendor.
    """
    rows = [
        await connectors.repository.get_by_user_and_type(user_id, connector_type)
        for connector_type in telephony_connector_types()
    ]
    return [row for row in rows if row is not None]


async def active_telephony_connector(
    connectors: ConnectorService, user_id: UUID
) -> Connector | None:
    """The account's ACTIVE telephony connector, or None.

    The category is exclusive, so at most one is active: activating a vendor
    switches the other off (``ConnectorService.activate_api_key_connector``).

    Args:
        connectors: The connector service of the caller's session.
        user_id: The account.
    """
    for connector in await telephony_connectors(connectors, user_id):
        if connector.status == ConnectorStatus.ACTIVE:
            return connector
    return None


__all__ = [
    "TELEPHONY_CATEGORY",
    "TELEPHONY_VENDORS",
    "VendorResolver",
    "active_telephony_connector",
    "assert_telephony_vendor_completeness",
    "telephony_connector_types",
    "telephony_vendor",
    "telephony_connectors",
]
