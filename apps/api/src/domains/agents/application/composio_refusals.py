"""Every Composio refusal, as a run reads it (ADR-413): one total table, held by a test."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.tools.common import ToolErrorCode
from src.infrastructure.mcp.composio_contract import ComposioPortRefusal

#: Every Composio refusal (``COMPOSIO_*``) → the tool error a run reads.
COMPOSIO_TOOL_ERRORS: Final[Mapping[str, ToolErrorCode]] = MappingProxyType(
    {
        "COMPOSIO_PLATFORM_UNAVAILABLE": ToolErrorCode.CONNECTOR_NOT_ACTIVATED,
        "COMPOSIO_KEY_REJECTED": ToolErrorCode.UNAUTHORIZED,
        "COMPOSIO_SETUP_REQUIRED": ToolErrorCode.CONFIGURATION_ERROR,
        "COMPOSIO_SESSION_MISSING": ToolErrorCode.STALE_STATE,
        "COMPOSIO_NOT_FOUND": ToolErrorCode.NOT_FOUND,
        "COMPOSIO_RATE_LIMITED": ToolErrorCode.RATE_LIMIT_EXCEEDED,
        "COMPOSIO_UNAVAILABLE": ToolErrorCode.EXTERNAL_API_ERROR,
        "COMPOSIO_INVALID_REQUEST": ToolErrorCode.EXTERNAL_API_ERROR,
        "COMPOSIO_SERVER_LIMIT": ToolErrorCode.CONSTRAINT_VIOLATION,
        "COMPOSIO_TOOLS_INVALID": ToolErrorCode.INVALID_PARAM_VALUE,
        "COMPOSIO_NOT_MANAGED": ToolErrorCode.NOT_FOUND,
        "COMPOSIO_RETURN_UNCONFIGURED": ToolErrorCode.CONFIGURATION_ERROR,
        # The settings' own refusals: a project auth config takes the person's secrets,
        # so it is never set up from the chat; held complete all the same.
        "COMPOSIO_SETUP_NOT_NEEDED": ToolErrorCode.INVALID_PARAM_VALUE,
        "COMPOSIO_SETUP_INVALID": ToolErrorCode.INVALID_PARAM_VALUE,
        "COMPOSIO_SETUP_EXISTS": ToolErrorCode.CONSTRAINT_VIOLATION,
    }
)


def composio_tool_error(refusal: ComposioPortRefusal) -> ToolErrorCode:
    """The tool error of a refusal; a code this build does not know is an external failure."""
    return COMPOSIO_TOOL_ERRORS.get(refusal.code, ToolErrorCode.EXTERNAL_API_ERROR)


def rejected(refusal: ComposioPortRefusal) -> CommandRejected:
    """A refusal, as an application command's finite refusal."""
    return CommandRejected(composio_tool_error(refusal).value)
