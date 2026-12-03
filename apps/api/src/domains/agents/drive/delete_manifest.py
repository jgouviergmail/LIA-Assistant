"""The recoverable file deletion already implemented by the confirmed draft executor."""

from src.core.constants import GOOGLE_DRIVE_SCOPES
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition

delete_file_catalogue_manifest = ToolManifest(
    name="delete_file_tool",
    agent="file_agent",
    description=(
        "Prepare moving a Google Drive or OneDrive file to its trash/recycle bin. "
        "The returned draft is the confirmation: nothing is deleted before approval. "
        "Use the file_id from get_files_tool. Never deletes permanently. "
        "A changed provider, connected account or target requires a new preview."
    ),
    tool_category="delete",
    mutation_policy="draft",
    parameters=[
        ParameterSchema(
            name="file_id",
            type="string",
            required=True,
            description="The file ID read from the active drive",
            semantic_type="file_id",
        )
    ],
    outputs=[
        OutputFieldSchema(
            path="draft",
            type="object",
            description="Pending confirmation, not a completed deletion",
            semantic_disposition=SemanticDisposition("control", "HITL draft envelope"),
        ),
        OutputFieldSchema(
            path="draft.id",
            type="string",
            description="Pending draft identifier",
            semantic_disposition=SemanticDisposition("control", "Confirmation workflow identifier"),
        ),
        OutputFieldSchema(
            path="draft.type",
            type="string",
            description="file_delete",
            semantic_disposition=SemanticDisposition("control", "Confirmation workflow kind"),
        ),
    ],
    cost=CostProfile(),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_DRIVE_SCOPES, data_classification="CONFIDENTIAL"
    ),
    display=DisplayMetadata(emoji="🗑️", i18n_key="delete_file", category="tool"),
)
