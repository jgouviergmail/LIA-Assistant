"""The confirmed label deletion and its complete previewed record set."""

from typing import Any
from uuid import UUID

import structlog

from src.core.i18n import resolve_language
from src.core.i18n_api_messages import APIMessages
from src.domains.agents.draft_source import confirmed_source_dependency, confirmed_source_target
from src.domains.agents.tools.base import ConnectorTool
from src.domains.agents.tools.exceptions import ConnectorNotEnabledError
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.lifetime import owned_client
from src.domains.connectors.models import ConnectorType
from src.domains.shared.inbox_moves import note_inbox_moves, relabelled

logger = structlog.get_logger(__name__)


class DeleteLabelDirectTool(ConnectorTool[GoogleGmailClient]):
    """
    Execute label deletion after HITL confirmation.

    Called by draft execution system after user confirms.
    """

    connector_type = ConnectorType.GOOGLE_GMAIL
    client_class = GoogleGmailClient

    def __init__(self) -> None:
        super().__init__(tool_name="delete_label_direct_tool", operation="delete")

    async def execute_api_call(
        self,
        client: GoogleGmailClient,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Execute the actual label deletion."""
        label_id: str = kwargs.get("label_id", "")
        label_name: str = kwargs.get("label_name", "")
        children_only: bool = kwargs.get("children_only", False)
        sublabels: list[dict[str, Any]] = kwargs.get("sublabels", [])
        language = resolve_language(kwargs.get("language"))

        deleted_count = 0

        if children_only:
            # Delete only sublabels, keep parent
            for sublabel in sublabels:
                sublabel_id = sublabel.get("id")
                if sublabel_id:
                    await client.delete_label(sublabel_id)
                    deleted_count += 1
            if deleted_count:
                # The inbox analysis forgets the listing of the labels it keeps (2026-12-12).
                await note_inbox_moves(relabelled(user_id, client))

            logger.info(
                "label_children_deleted",
                user_id=str(user_id),
                label_id=label_id,
                deleted_count=deleted_count,
            )

            return {
                "success": True,
                "deleted_count": deleted_count,
                "parent_preserved": True,
                "message": APIMessages.labels_deleted_success(deleted_count, language),
            }
        else:
            # Delete the label (and Gmail will delete sublabels automatically)
            await client.delete_label(label_id)
            deleted_count = 1 + len(sublabels)
            await note_inbox_moves(relabelled(user_id, client))

            logger.info(
                "label_deleted",
                user_id=str(user_id),
                label_id=label_id,
                sublabels_deleted=len(sublabels),
            )

            return {
                "success": True,
                "deleted_count": deleted_count,
                "message": APIMessages.label_deleted_success(label_name, language),
            }


async def execute_label_delete_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """
    Execute a label delete draft after HITL confirmation.

    Called by DraftExecutor when user confirms label deletion.

    Args:
        draft_content: LabelDeleteDraftInput as dict
        user_id: User ID
        deps: ToolDependencies with connector access

    Returns:
        Execution result dict
    """
    connector_service = await deps.get_connector_service()

    # Get credentials
    credentials = await connector_service.get_connector_credentials(
        user_id, ConnectorType.GOOGLE_GMAIL
    )
    if not credentials:
        raise ConnectorNotEnabledError(
            APIMessages.connector_not_enabled("Google Gmail"),
            connector_name="Google Gmail",
        )

    async with owned_client(GoogleGmailClient(user_id, credentials, connector_service)) as client:
        confirmed_source_target(
            draft_content, client, client.connector_type, item_id=draft_content.get("label_id")
        )
        # Validate the entire set before the first deletion, never midway through a batch.
        for sublabel in draft_content.get("sublabels", []):
            confirmed_source_dependency(
                draft_content, client, client.connector_type, item_id=sublabel.get("id")
            )
        tool = DeleteLabelDirectTool()
        return await tool.execute_api_call(
            client,
            user_id,
            label_id=draft_content.get("label_id"),
            label_name=draft_content.get("label_name"),
            children_only=draft_content.get("children_only", False),
            sublabels=draft_content.get("sublabels", []),
            language=resolve_language(draft_content.get("user_language")),
        )
