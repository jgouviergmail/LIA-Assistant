"""The person's own MCP servers, as the assistant's application catalogue offers them.

One family in its registration order: the personal servers' reads and acts, then those of
the servers a platform manages for them (Composio, ADR-413). ``catalogue_registration``
splices it in place, so the order every turn binds its tools in is unchanged.
"""

from src.domains.agents.application.composio_action_specs import (
    COMPOSIO_CONNECT_MANIFEST,
    COMPOSIO_DISCONNECT_MANIFEST,
    COMPOSIO_TOOLS_MANIFEST,
)
from src.domains.agents.application.composio_read_spec import COMPOSIO_READ_MANIFEST
from src.domains.agents.application.personal_mcp_configuration_manifest import (
    PERSONAL_MCP_CONFIGURATION_MANIFEST,
)
from src.domains.agents.application.personal_mcp_connection_manifest import (
    PERSONAL_MCP_CONNECTION_MANIFEST,
)
from src.domains.agents.application.personal_mcp_delete_manifest import (
    PERSONAL_MCP_DELETE_MANIFEST,
)
from src.domains.agents.application.personal_mcp_description_manifest import (
    PERSONAL_MCP_DESCRIPTION_MANIFEST,
)
from src.domains.agents.application.personal_mcp_oauth_disconnect_manifest import (
    PERSONAL_MCP_OAUTH_DISCONNECT_MANIFEST,
)
from src.domains.agents.application.personal_mcp_oauth_manifest import (
    PERSONAL_MCP_OAUTH_MANIFEST,
)
from src.domains.agents.application.personal_mcp_read_spec import PERSONAL_MCP_READ_MANIFEST
from src.domains.agents.application.personal_mcp_settings_manifest import (
    PERSONAL_MCP_SETTINGS_MANIFEST,
)
from src.domains.agents.application.personal_mcp_state_manifest import (
    PERSONAL_MCP_STATE_MANIFEST,
)
from src.domains.agents.registry.catalogue import ToolManifest

PERSONAL_MCP_MANIFESTS: tuple[ToolManifest, ...] = (
    PERSONAL_MCP_READ_MANIFEST,
    PERSONAL_MCP_STATE_MANIFEST,
    PERSONAL_MCP_SETTINGS_MANIFEST,
    PERSONAL_MCP_DELETE_MANIFEST,
    PERSONAL_MCP_DESCRIPTION_MANIFEST,
    PERSONAL_MCP_CONNECTION_MANIFEST,
    PERSONAL_MCP_OAUTH_DISCONNECT_MANIFEST,
    PERSONAL_MCP_CONFIGURATION_MANIFEST,
    PERSONAL_MCP_OAUTH_MANIFEST,
    COMPOSIO_READ_MANIFEST,
    COMPOSIO_CONNECT_MANIFEST,
    COMPOSIO_DISCONNECT_MANIFEST,
    COMPOSIO_TOOLS_MANIFEST,
)
