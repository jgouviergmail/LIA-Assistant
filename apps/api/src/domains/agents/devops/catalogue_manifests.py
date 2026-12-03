"""Catalogue manifests for DevOps tools (Claude CLI remote server management)."""

from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition

claude_server_task_catalogue_manifest = ToolManifest(
    name="claude_server_task_tool",
    mutation_policy="draft",
    agent="devops_agent",
    description=(
        "**Tool: claude_server_task_tool** - Execute a task on a remote server using"
        " Claude Code CLI.\n"
        "Claude will independently inspect, diagnose, and report on the server.\n"
        "**Use for**: Log inspection, Docker container management, system health checks, "
        "deployment status, error diagnosis, service restart.\n"
        "**Output**: Claude CLI's analysis and findings, with session ID for follow-up."
    ),
    parameters=[
        ParameterSchema(
            name="task",
            type="string",
            required=True,
            description=(
                "Natural language description of the task to perform on the server. "
                "Be specific: 'Check the last 100 lines of lia-api-prod logs for errors' "
                "is better than 'check logs'."
            ),
            semantic_type="Text",
        ),
        ParameterSchema(
            name="server",
            type="string",
            required=False,
            description="Target server name. Leave empty to use the default (first configured) server.",
            semantic_disposition=SemanticDisposition(
                "control", "One of the declared servers, by its name"
            ),
        ),
        ParameterSchema(
            name="context",
            type="string",
            required=False,
            semantic_type="Text",
            description=(
                "Additional context or constraints for Claude CLI "
                "(e.g. 'focus on 500 errors since 14:00')."
            ),
        ),
        ParameterSchema(
            name="resume_session",
            type="string",
            required=False,
            semantic_type="devops_session_id",
            description=(
                "Previous Claude CLI session ID to resume an investigation. "
                "Use when the user wants to continue a previous analysis."
            ),
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="output",
            type="string",
            description="Claude CLI analysis output after draft approval",
            semantic_type="Text",
            nullable=True,
        ),
        OutputFieldSchema(
            path="server",
            type="string",
            description="Server name used after approval",
            nullable=True,
            semantic_disposition=SemanticDisposition("description", "The server the task ran on"),
        ),
        OutputFieldSchema(
            path="session_id",
            type="string",
            description="Claude session ID for follow-up",
            semantic_type="devops_session_id",
            nullable=True,
        ),
    ],
    cost=CostProfile(
        est_tokens_in=500,
        est_tokens_out=2000,
        est_cost_usd=0.0,  # Uses Claude Max/Pro subscription, no API cost
        est_latency_ms=30000,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        allowed_roles=[],  # Access controlled by DEVOPS_ENABLED feature flag (admin-only env)
        hitl_required=False,
        data_classification="RESTRICTED",
    ),
    semantic_keywords=[
        "devops check docker container logs",
        "devops inspect docker container status",
        "devops restart docker service container",
        "devops server health check disk memory cpu",
        "devops diagnose production server issue",
        "devops analyze docker error logs stderr",
        "devops deployment status docker compose",
    ],
    tool_category="readonly",
    version="1.0.0",
    maintainer="Team AI",
    display=DisplayMetadata(
        emoji="🖥️",
        i18n_key="claude_server_task",
        visible=True,
        category="tool",
    ),
    initiative_eligible=False,  # Infrastructure tool, not enrichment data
)
