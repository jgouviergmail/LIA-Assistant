"""Build confirmed fixture content with the same source contract as real previews."""

from src.domains.agents.draft_source import capture_source_destination, capture_source_target
from src.domains.connectors.models import ConnectorType


def source_fields(
    client: object,
    provider: ConnectorType,
    *,
    item_id: str | None = None,
    container_id: str | None = None,
) -> dict[str, object]:
    """Capture the real preview binding for an executor's behavioral fixture."""
    proof = (
        capture_source_destination(client, provider, container_id=container_id)
        if item_id is None
        else capture_source_target(client, provider, item_id=item_id, container_id=container_id)
    )
    return {"source_target": proof.model_dump(mode="json")}
