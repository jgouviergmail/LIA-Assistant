"""The address book selected for a confirmed contact creation."""

from src.domains.agents.draft_source import SourceDestination, SourceTargetChangedError
from src.domains.agents.tools.draft_source_preview import (
    capture_preview_destination,
    source_provider,
)
from src.domains.agents.tools.exceptions import ToolValidationError
from src.domains.connectors.clients.apple_contacts_client import AppleContactsClient
from src.domains.connectors.models import ConnectorType


async def contact_creation_container(client: object) -> str | None:
    """Pin CardDAV discovery on this client before it can perform its PUT.

    Google/Graph create in their account's default collection without an
    additional container parameter. CardDAV discovers a URL which must remain
    the preview's exact URL; the client's existing discovery cache pins it for
    the following write and its transport retries.
    """
    if source_provider(client) != ConnectorType.APPLE_CONTACTS:
        return None
    if not isinstance(client, AppleContactsClient):
        raise SourceTargetChangedError("The address book cannot be verified.")
    return await client.creation_addressbook()


async def prepare_contact_destination(client: object) -> SourceDestination:
    """Capture the real creation destination through the preview error contract."""
    try:
        container = await contact_creation_container(client)
    except SourceTargetChangedError as error:
        raise ToolValidationError(
            "The preview source cannot be verified.", field="source_target"
        ) from error
    return capture_preview_destination(client, container_id=container)
