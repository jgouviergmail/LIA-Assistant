"""The telephony vendor seam as the tests hand it to the code under test.

The production code finds a vendor by the connector's type
(``telephony/vendors.telephony_vendor``); a test hands a resolver of its own, so
the vendor's HTTP client is the test's double and nothing reaches a network.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from src.domains.connectors.models import ConnectorType
from src.domains.telephony.elevenlabs_vendor import ClientFactory, ElevenLabsTelephony
from src.domains.telephony.vendor import PhoneLine

if TYPE_CHECKING:
    from src.domains.telephony.vendors import VendorResolver


def elevenlabs_vendor_of(client_factory: ClientFactory) -> VendorResolver:
    """A resolver answering ElevenLabs on the test's own client, whatever type is asked."""
    vendor = ElevenLabsTelephony(client_factory=client_factory)
    return lambda _connector_type: vendor


def elevenlabs_connector(**metadata: Any) -> SimpleNamespace:
    """A stand-in for an active ElevenLabs telephony connector row.

    Args:
        **metadata: The connector's metadata; an agent and a number by default.
    """
    return SimpleNamespace(
        connector_type=ConnectorType.ELEVENLABS_TELEPHONY,
        connector_metadata=metadata or {"agent_id": "ag_1", "agent_phone_number_id": "pn_1"},
    )


def phone_line(connector: Any, *, agent_id: str = "ag_1") -> PhoneLine:
    """The line of a connector double: its agent, a number, a key."""
    return PhoneLine(
        connector=connector, agent_id=agent_id, phone_number_id="pn_1", api_key="sk-xxx"
    )


__all__ = ["elevenlabs_connector", "elevenlabs_vendor_of", "phone_line"]
