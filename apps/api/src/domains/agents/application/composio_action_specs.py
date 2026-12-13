"""The assistant's Composio acts and their manifests (ADR-413): each one confirmed first."""

from typing import Literal

from pydantic import BaseModel

from src.domains.agents.application.composio_action_schemas import (
    ComposioConnectInput,
    ComposioConnectPatch,
    ComposioDisconnectInput,
    ComposioDisconnectPatch,
    ComposioToolsInput,
    ComposioToolsPatch,
)
from src.domains.agents.application.operation_spec import ApplicationOperationSpec, OperationKind
from src.domains.agents.application.outcomes import ApplicationExecutionOutcome
from src.domains.agents.application.output_contracts import pending_application_output_fields
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.feature_switches.registry import PlatformCapability

_CAPABILITIES = (PlatformCapability.MCP, PlatformCapability.COMPOSIO)

COMPOSIO_CONNECT_OPERATION = ApplicationOperationSpec(
    operation_id="composio.connect",
    tool_name="connect_lia_composio_toolkit_tool",
    sections=("mcp",),
    input_model=ComposioConnectPatch,
    output_model=ApplicationExecutionOutcome,
    kind=OperationKind.ACTION,
    required_capabilities=_CAPABILITIES,
)
COMPOSIO_DISCONNECT_OPERATION = ApplicationOperationSpec(
    operation_id="composio.disconnect",
    tool_name="disconnect_lia_composio_toolkit_tool",
    sections=("mcp",),
    input_model=ComposioDisconnectPatch,
    output_model=ApplicationExecutionOutcome,
    kind=OperationKind.ACTION,
    required_capabilities=_CAPABILITIES,
)
COMPOSIO_TOOLS_OPERATION = ApplicationOperationSpec(
    operation_id="composio.tools.update",
    tool_name="set_lia_composio_tools_tool",
    sections=("mcp",),
    input_model=ComposioToolsPatch,
    output_model=ApplicationExecutionOutcome,
    kind=OperationKind.ACTION,
    required_capabilities=_CAPABILITIES,
)


def _manifest(
    spec: ApplicationOperationSpec,
    *,
    model: type[BaseModel],
    description: str,
    category: Literal["create", "update", "delete"],
    keywords: list[str],
    display: DisplayMetadata,
) -> ToolManifest:
    return ToolManifest(
        name=spec.tool_name,
        agent="setting_agent",
        description=description,
        parameters=[
            ParameterSchema(
                name="request",
                type="object",
                required=True,
                description="Exact Composio act, from the catalogue read",
                schema=model.model_json_schema(),
            )
        ],
        outputs=pending_application_output_fields(
            SemanticDisposition("description", "The confirmation the person answers: nothing ran")
        ),
        cost=CostProfile(),
        permissions=PermissionProfile(data_classification="CONFIDENTIAL"),
        binding_unit="lia_personal_mcp",
        tool_category=category,
        mutation_policy="draft",
        initiative_eligible=False,
        semantic_keywords=keywords,
        # Built at the call site, its key a literal: the progress wording guard reads it.
        display=display,
    )


COMPOSIO_CONNECT_MANIFEST = _manifest(
    COMPOSIO_CONNECT_OPERATION,
    model=ComposioConnectInput,
    description="Prepare mandatory confirmation to connect ONE app of the person's Composio catalogue as one of their MCP servers. Resolve its exact slug through get_lia_composio_toolkits_tool. Preparation makes no connection. Confirmed, it creates the server and its Composio session; an app needing no account is usable at once, an account already authorized too; otherwise the person finishes the authorization on Composio's page from Settings › MCP servers › MCP Composio (« Continue »): the receipt says connected, authorize or pending, never a link. An app needing an auth config its Composio project lacks is refused: the person creates that config in Settings › MCP servers › MCP Composio (it takes their own OAuth application's secret, never asked in the chat). Never promise success.",
    category="create",
    keywords=["connect a Composio app", "add a Composio MCP server", "Composio toolkit"],
    display=DisplayMetadata(emoji="🧩", i18n_key="connect_lia_composio_toolkit", category="tool"),
)
COMPOSIO_DISCONNECT_MANIFEST = _manifest(
    COMPOSIO_DISCONNECT_OPERATION,
    model=ComposioDisconnectInput,
    description="Prepare mandatory confirmation to disconnect ONE of the person's Composio MCP servers. Resolve its exact server_id through get_lia_composio_toolkits_tool. Confirmed, Composio forgets the account linked for it and its session, then LIA removes the server and its tool choices; with the person's Composio connector off, LIA's server alone is removed and the receipt says so. A Composio server is never deleted through the personal MCP delete.",
    category="delete",
    keywords=["disconnect a Composio app", "remove a Composio MCP server"],
    display=DisplayMetadata(
        emoji="🧩", i18n_key="disconnect_lia_composio_toolkit", category="tool"
    ),
)
COMPOSIO_TOOLS_MANIFEST = _manifest(
    COMPOSIO_TOOLS_OPERATION,
    model=ComposioToolsInput,
    description="Prepare mandatory confirmation to choose EXACTLY which tools ONE of the person's Composio MCP servers exposes to LIA. Resolve the server through get_lia_composio_toolkits_tool and its tools' exact slugs through the server's cached tools (get_lia_personal_mcp_servers_tool). Confirmed, the server's Composio session exposes exactly these and its tools are read again. Every slug must be a tool of the app, within the per-server cap.",
    category="update",
    keywords=["choose Composio tools", "Composio server tools"],
    display=DisplayMetadata(emoji="🧩", i18n_key="set_lia_composio_tools", category="tool"),
)
