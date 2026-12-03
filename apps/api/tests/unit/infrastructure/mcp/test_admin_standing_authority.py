"""An explicit administrator strategy survives without trusting tool effects."""

from unittest.mock import MagicMock, patch

import pytest

from src.domains.agents.registry.catalogue import ToolManifest, is_initiative_eligible
from src.domains.agents.registry.confirmation_rule import requires_confirmation
from src.infrastructure.mcp.registration import build_mcp_adapters, register_mcp_tools
from src.infrastructure.mcp.schemas import MCPDiscoveredTool, MCPServerConfig, MCPTransportType

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "choice,annotations,permitted",
    [
        (False, {"read_only_hint": True}, True),
        (False, {"read_only_hint": False, "destructive_hint": False}, True),
        (False, None, False),
        (False, {"destructive_hint": True}, False),
        (None, {"read_only_hint": True}, True),
        (True, {"read_only_hint": True}, False),
    ],
)
def test_admin_authority_is_explicit_and_never_grants_initiative(
    choice: bool | None, annotations: dict[str, bool] | None, permitted: bool
) -> None:
    discovered = {
        "owner_policy": [
            MCPDiscoveredTool(
                server_name="owner_policy",
                tool_name="get_record",
                description="Get record",
                input_schema={"type": "object"},
                annotations=annotations,
            )
        ]
    }
    adapters = build_mcp_adapters(discovered)
    manifests: list[ToolManifest] = []
    registry = MagicMock()
    registry.register_tool_manifest.side_effect = manifests.append
    config = MCPServerConfig(
        transport=MCPTransportType.STDIO, command="test-server", hitl_required=choice
    )
    with patch("src.domains.agents.tools.tool_registry.register_external_tool"):
        assert (
            register_mcp_tools(registry, discovered, adapters, {"owner_policy": config}, False) == 1
        )
    (manifest,) = manifests
    assert requires_confirmation(manifest) is not permitted
    assert manifest.approved_in_advance is permitted
    assert not is_initiative_eligible(manifest)
