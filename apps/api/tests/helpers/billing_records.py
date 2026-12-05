"""Read the pending accounting records directly in provider/accounting characterizations."""

from src.domains.chat.service import TrackingContext
from src.domains.chat.tracking_records import breakdown_entry


def pending_calls(tracker: TrackingContext) -> list[dict[str, object]]:
    """The provider tests inspect the real record before persistence clears it."""
    return [breakdown_entry(record) for record in tracker._node_records]
