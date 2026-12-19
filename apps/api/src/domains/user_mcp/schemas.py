"""
User MCP Server Pydantic v2 schemas.

Input/output models for the user MCP servers CRUD API.

Phase: evolution F2.1 — MCP Per-User
Created: 2026-02-28
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.core.capability_origin import CapabilityOrigin, CapabilityShare
from src.core.constants import MCP_DEFAULT_TIMEOUT_SECONDS
from src.domains.user_mcp.models import (
    UserMCPAuthType,
    UserMCPServerStatus,
    UserMCPTestErrorCode,
)
from src.infrastructure.mcp.confirmation import ToolChoice
from src.infrastructure.mcp.utils import widget_result_parts


def _refuse_managed(value: UserMCPAuthType) -> UserMCPAuthType:
    """Refuse the managed authentication on a person's form.

    Raises:
        ValueError: The value is ``managed`` — a platform's server is its platform's.
    """
    if value is UserMCPAuthType.MANAGED:
        raise ValueError("A managed server is created and configured by its platform alone")
    return value


class UserMCPServerCreate(BaseModel):
    """Schema for creating a new user MCP server."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="User-facing server name (unique per user)",
    )
    url: str = Field(
        ...,
        min_length=1,
        max_length=2048,
        description="Streamable HTTP endpoint URL (must be HTTPS)",
    )

    @field_validator("url")
    @classmethod
    def validate_url_scheme(cls, v: str) -> str:
        """MCP servers must use HTTPS for transport security."""
        if not v.startswith("https://"):
            raise ValueError("MCP server URL must use HTTPS")
        return v

    auth_type: UserMCPAuthType = Field(
        default=UserMCPAuthType.NONE,
        description="Authentication type for this server",
    )

    # Credentials (mutually exclusive based on auth_type)
    api_key: str | None = Field(
        default=None,
        min_length=1,
        description="API key value (for auth_type=api_key)",
    )
    header_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Header name for API key (default: X-API-Key)",
    )
    bearer_token: str | None = Field(
        default=None,
        min_length=1,
        description="Bearer token value (for auth_type=bearer)",
    )

    # OAuth 2.1 optional client credentials (for pre-registered clients)
    oauth_client_id: str | None = Field(
        default=None,
        description="Pre-registered OAuth client_id (if auth server requires it)",
    )
    oauth_client_secret: str | None = Field(
        default=None,
        description="Pre-registered OAuth client_secret (if auth server requires it)",
    )
    oauth_scopes: str | None = Field(
        default=None,
        max_length=500,
        description="OAuth scopes to request (space-separated, e.g. 'repo project read:org')",
    )

    # Domain description for query routing
    domain_description: str | None = Field(
        default=None,
        max_length=500,
        description="Describe what this server does so the assistant knows when to use it",
    )

    # Configuration
    timeout_seconds: int = Field(
        default=MCP_DEFAULT_TIMEOUT_SECONDS,
        ge=5,
        le=120,
        description="Timeout for tool calls on this server (seconds)",
    )
    hitl_required: bool | None = Field(
        default=None,
        description=(
            "Per-server confirmation: true always asks, false follows the server's "
            "declarations, null follows the account's strategy"
        ),
    )
    iterative_mode: bool = Field(
        default=False,
        description=(
            "Enable ReAct iterative mode. When true, the assistant interacts with "
            "this server's tools iteratively (multiple calls per request) for better "
            "results on complex tasks. Incurs additional LLM costs."
        ),
    )
    react_expand_iterative: bool | None = Field(
        default=None,
        description=(
            "ReAct shape of an iterative server: true lets the loop drive its tools, "
            "false keeps its dedicated agent, null follows the instance default"
        ),
    )

    @field_validator("auth_type")
    @classmethod
    def refuse_managed_auth(cls, value: UserMCPAuthType) -> UserMCPAuthType:
        """A platform's server is created by its platform alone (ADR-413)."""
        return _refuse_managed(value)

    @model_validator(mode="after")
    def validate_credentials_match_auth_type(self) -> UserMCPServerCreate:
        """Validate that provided credentials match the declared auth_type."""
        if self.auth_type == UserMCPAuthType.API_KEY:
            if not self.api_key:
                raise ValueError("api_key is required when auth_type is 'api_key'")
        elif self.auth_type == UserMCPAuthType.BEARER:
            if not self.bearer_token:
                raise ValueError("bearer_token is required when auth_type is 'bearer'")
        elif self.auth_type == UserMCPAuthType.OAUTH2:
            if self.api_key or self.bearer_token:
                raise ValueError(
                    "api_key/bearer_token should not be provided when auth_type is 'oauth2'"
                )
        elif self.auth_type == UserMCPAuthType.NONE:
            if self.api_key or self.bearer_token:
                raise ValueError("Credentials should not be provided when auth_type is 'none'")
        return self


class UserMCPServerUpdate(BaseModel):
    """Schema for updating a user MCP server (all fields optional)."""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="User-facing server name",
    )
    url: str | None = Field(
        default=None,
        min_length=1,
        max_length=2048,
        description="Streamable HTTP endpoint URL",
    )

    @field_validator("url")
    @classmethod
    def validate_url_scheme(cls, v: str | None) -> str | None:
        """MCP servers must use HTTPS for transport security."""
        if v is not None and not v.startswith("https://"):
            raise ValueError("MCP server URL must use HTTPS")
        return v

    auth_type: UserMCPAuthType | None = Field(
        default=None,
        description="Authentication type",
    )
    api_key: str | None = Field(
        default=None,
        min_length=1,
        description="API key value (for auth_type=api_key)",
    )
    header_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Header name for API key",
    )
    bearer_token: str | None = Field(
        default=None,
        min_length=1,
        description="Bearer token value (for auth_type=bearer)",
    )
    oauth_client_id: str | None = Field(
        default=None,
        description="Pre-registered OAuth client_id",
    )
    oauth_client_secret: str | None = Field(
        default=None,
        description="Pre-registered OAuth client_secret",
    )
    oauth_scopes: str | None = Field(
        default=None,
        max_length=500,
        description="OAuth scopes to request (space-separated, e.g. 'repo project read:org')",
    )
    domain_description: str | None = Field(
        default=None,
        max_length=500,
        description="Describe what this server does so the assistant knows when to use it",
    )
    timeout_seconds: int | None = Field(
        default=None,
        ge=5,
        le=120,
        description="Timeout for tool calls (seconds)",
    )
    hitl_required: bool | None = Field(
        default=None,
        description=(
            "Per-server confirmation: true always asks, false follows the server's "
            "declarations, null follows the account's strategy"
        ),
    )
    iterative_mode: bool | None = Field(
        default=None,
        description="Enable/disable ReAct iterative mode",
    )
    react_expand_iterative: bool | None = Field(
        default=None,
        description=(
            "ReAct shape of an iterative server: true lets the loop drive its tools, "
            "false keeps its dedicated agent, null follows the instance default"
        ),
    )

    @field_validator("auth_type")
    @classmethod
    def refuse_managed_auth(cls, value: UserMCPAuthType | None) -> UserMCPAuthType | None:
        """No server becomes a platform's, nor leaves one, through this form (ADR-413)."""
        return None if value is None else _refuse_managed(value)

    @model_validator(mode="after")
    def validate_credentials_match_auth_type(self) -> UserMCPServerUpdate:
        """Validate that provided credentials match the declared auth_type (if set)."""
        if self.auth_type is None:
            return self
        if self.auth_type == UserMCPAuthType.NONE:
            if self.api_key or self.bearer_token:
                raise ValueError("Credentials should not be provided when auth_type is 'none'")
        elif self.auth_type == UserMCPAuthType.OAUTH2:
            if self.api_key or self.bearer_token:
                raise ValueError(
                    "api_key/bearer_token should not be provided when auth_type is 'oauth2'"
                )
        # api_key / bearer: credentials can be None in update (keep existing)
        return self


class MCPDiscoveredToolResponse(BaseModel):
    """Schema for a single discovered MCP tool in API responses."""

    tool_name: str
    description: str
    input_schema: dict[str, Any] = Field(default_factory=dict)
    title: str | None = Field(
        default=None,
        description=(
            "Human-readable display name declared by the server. The MCP spec "
            "fixes the precedence: title, then annotations.title, then name -- "
            "so a client with None here falls back to tool_name."
        ),
    )
    choice: ToolChoice | None = Field(
        default=None,
        description="The person's own choice that applies; null: the levels below decide",
    )
    choice_suspended: bool = Field(
        default=False,
        description="A « never » made against another declaration: it does not apply",
    )
    enabled: bool = Field(
        default=True,
        description="False: the person switched the tool off; no run offers it",
    )


class MCPOAuthRedirectionResponse(BaseModel):
    """One redirection an OAuth authorization crossed, for the card to state."""

    asked_host: str = Field(description="The host the server's metadata named")
    contacted_host: str = Field(description="The host that redirect sent LIA's request to")


class UserMCPServerResponse(BaseModel):
    """Schema for a single user MCP server response."""

    shared_origin: CapabilityOrigin | None = None
    shared_with: list[CapabilityShare] = Field(
        default_factory=list, description="Peers this server was shared with, newest first"
    )
    id: UUID
    name: str
    url: str
    auth_type: UserMCPAuthType
    status: UserMCPServerStatus
    is_enabled: bool
    plugin_id: UUID | None = Field(
        default=None,
        description=(
            "Agent Plugins provenance (ADR-225). Non-null = installed by a "
            "plugin; individual deletion is refused (uninstall the plugin)."
        ),
    )
    domain_description: str | None = None
    timeout_seconds: int
    hitl_required: bool | None
    iterative_mode: bool = False
    react_expand_iterative: bool | None = None
    suspended_tool_choices: int = Field(
        default=0,
        ge=0,
        description=(
            "Tools whose « never ask » was chosen against a declaration the server has "
            "since changed: it does not apply until the person chooses again (spec "
            "2026-10-30 D6)"
        ),
    )
    disabled_tool_count: int = Field(
        default=0,
        ge=0,
        description="Tools of the last catalogue the person switched off (exact count)",
    )
    # The product icon (domains/user_mcp/icon_lookup): drawn in this order, else the glyph.
    icon: str | None = Field(
        default=None,
        description="The icon found for the current address, as a WebP data URI",
    )
    known_icon: str | None = Field(
        default=None,
        description="A known server's icon file, shipped with the page (public/mcp-icons)",
    )
    icon_due: bool = Field(
        default=False,
        description="Whether the page should ask for this server's icon lookup (once)",
    )
    platform_logo: str | None = Field(
        default=None,
        description="A platform's server: its item's logo at the platform, drawn as an image",
    )
    # A platform's server (domains/user_mcp/platforms, ADR-413); None on the person's own.
    managed_by: str | None = Field(
        default=None, description="The platform managing this server (composio), if any"
    )
    managed_item: str | None = Field(
        default=None, description="The platform's key for this server (a toolkit slug)"
    )
    platform_available: bool | None = Field(
        default=None,
        description="Whether its platform is usable now (its switch on, its connector active)",
    )
    # Non-sensitive credential metadata (extracted from encrypted blob)
    header_name: str | None = Field(
        default=None,
        description="Header name for API key auth (non-sensitive metadata)",
    )
    has_credentials: bool = Field(
        default=False,
        description="Whether encrypted credentials are stored for this server",
    )
    has_oauth_credentials: bool = Field(
        default=False,
        description="Whether OAuth client_id/client_secret are stored (for oauth2 auth type)",
    )
    oauth_scopes: str | None = Field(
        default=None,
        description="OAuth scopes configured for this server (space-separated)",
    )
    oauth_redirections: list[MCPOAuthRedirectionResponse] = Field(
        default_factory=list,
        description=(
            "The other hosts this server's OAuth authorization goes through: its "
            "authorization server answered on another host than the one it names, "
            "recorded when the authorization started"
        ),
    )
    tool_count: int = 0
    tools: list[MCPDiscoveredToolResponse] = Field(default_factory=list)
    last_connected_at: datetime | None
    last_used_at: datetime | None = Field(
        default=None,
        description=(
            "When LIA last called one of the server's tools and the server answered; null "
            "when it has not since this was recorded (the list's « last used » order)"
        ),
    )
    last_error: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserMCPServerIconResponse(BaseModel):
    """What one icon lookup found."""

    icon: str | None = Field(
        default=None,
        description="The icon this lookup found (WebP data URI); None: nothing, or not due",
    )


class UserMCPDefaults(BaseModel):
    """What a choice left open inherits — published so the page holds no copy.

    Spec 2026-10-30 D2/D9: the instance values are defaults, the account's strategy
    sits between them and the servers, and the page says what each « default »
    currently gives.
    """

    confirmation_instance: bool = Field(
        description="MCP_HITL_REQUIRED: true asks before every call by default"
    )
    confirmation_account: bool | None = Field(
        description="The account's strategy; null follows the instance default"
    )
    confirmation_effective: bool = Field(
        description="What a server left on « like my strategy » currently does"
    )
    react_direct_tools_default: bool = Field(
        description="REACT_MCP_EXPAND_ITERATIVE_ENABLED: true lets ReAct drive an iterative server's tools"
    )
    dedicated_agents_available: bool = Field(
        description="MCP_REACT_ENABLED: false means no server gets a dedicated agent"
    )


class MCPPlatformResponse(BaseModel):
    """One managed platform, as the listing tells it (ADR-413)."""

    platform: str = Field(description="The platform (composio)")
    label: str = Field(description="Its brand name")
    available: bool = Field(
        description="Whether its servers are usable now: its switch on, its connector active"
    )


class UserMCPServerListResponse(BaseModel):
    """Schema for listing user MCP servers."""

    servers: list[UserMCPServerResponse]
    total: int
    defaults: UserMCPDefaults = Field(
        description="What choices left open inherit (spec 2026-10-30 D2)"
    )
    platforms: list[MCPPlatformResponse] = Field(
        default_factory=list, description="Every managed platform and whether it is usable"
    )


class KnownMCPServerResponse(BaseModel):
    """One server of the known catalogue, as the create form prefills it."""

    model_config = ConfigDict(from_attributes=True)

    key: str = Field(description="Stable identifier; the screen's wording is keyed on it")
    name: str = Field(description="The brand's name, the server's default name once added")
    url: str = Field(description="The vendor's Streamable HTTP endpoint (HTTPS, public)")
    auth_type: UserMCPAuthType = Field(
        description=(
            "How the server authenticates: none, oauth2 at the vendor, or a key (api_key) "
            "or a token (bearer) the vendor issues to the person, who types it in the form"
        )
    )
    domain_description: str = Field(
        description="What the server is about, for the assistant's routing (English)"
    )
    icon: str = Field(
        description="The vendor's icon: a file name under the web application's /mcp-icons/"
    )
    header_name: str | None = Field(
        default=None,
        description="The header an api_key server reads its key from; null for other schemes",
    )
    oauth_scopes: str | None = Field(
        default=None,
        description="Scopes an oauth2 server must be asked for (space-separated), if any",
    )
    own_oauth_client: bool = Field(
        default=False,
        description=(
            "Whether the person brings their own OAuth application (the vendor registers "
            "no client for LIA)"
        ),
    )


class KnownMCPServerListResponse(BaseModel):
    """The known catalogue: what a person may add without typing an address."""

    servers: list[KnownMCPServerResponse] = Field(
        description="Every known server, in the order it is offered"
    )
    oauth_redirect_uri: str | None = Field(
        default=None,
        description=(
            "This instance's OAuth callback, which a person declares in the OAuth "
            "application they bring (own_oauth_client); null when OAuth is not configured"
        ),
    )


class UserMCPOAuthInitiateResponse(BaseModel):
    """Response for OAuth 2.1 authorization initiation."""

    authorization_url: str


class UserMCPTestConnectionResponse(BaseModel):
    """Response for testing an MCP server connection."""

    success: bool
    tool_count: int = 0
    tools: list[MCPDiscoveredToolResponse] = Field(default_factory=list)
    error: str | None = None
    error_code: UserMCPTestErrorCode | None = Field(
        default=None,
        description=(
            "Why the test did not succeed when the failure has a remedy the client states "
            "in the person's language (an OAuth server awaiting its authorization)"
        ),
    )
    domain_description: str | None = None


class UserMCPGenerateDescriptionResponse(BaseModel):
    """Response for force-generating a domain description."""

    domain_description: str
    tool_count: int


# ---------------------------------------------------------------------------
# Admin MCP schemas (evolution F2.5)
# ---------------------------------------------------------------------------


class AdminMCPToolInfo(BaseModel):
    """Tool info exposed by an admin MCP server (read-only)."""

    name: str
    description: str | None = None
    title: str | None = Field(
        default=None,
        description=(
            "Human-readable display name declared by the server, resolved through "
            "the spec precedence (title, then annotations.title). None means the "
            "client falls back to name."
        ),
    )


class AdminMCPServerResponse(BaseModel):
    """Response for listing admin MCP servers with their status."""

    model_config = ConfigDict(from_attributes=True)

    server_key: str = Field(
        description="Server key from MCP_SERVERS_CONFIG (e.g., 'google_flights')"
    )
    name: str = Field(description="Human-readable display name")
    description: str | None = Field(default=None, description="Domain description for routing")
    tools_count: int = Field(description="Number of discovered tools")
    tools: list[AdminMCPToolInfo] = Field(default_factory=list, description="Discovered tools")
    enabled_for_user: bool = Field(description="True if not in user's admin_mcp_disabled_servers")


class AdminMCPToggleResponse(BaseModel):
    """Response for toggling an admin MCP server for the current user."""

    server_key: str
    enabled_for_user: bool


# ---------------------------------------------------------------------------
# MCP Apps proxy schemas (evolution F2.5 — interactive widgets)
# ---------------------------------------------------------------------------


class McpAppCallToolRequest(BaseModel):
    """Request for proxying a tool call from an MCP App iframe."""

    tool_name: str = Field(..., min_length=1, max_length=200)
    arguments: dict[str, Any] = Field(default_factory=dict)


class McpAppCallToolResponse(BaseModel):
    """Response for a proxied MCP App tool call: the whole result, as the widget expects it."""

    success: bool
    result: str | None = Field(default=None, description="The result's words (or its JSON).")
    content: list[dict[str, Any]] | None = Field(
        default=None,
        description=(
            "The content blocks the server sent, in their wire form, when they fit a "
            "widget's budget; absent, the widget reads the words alone."
        ),
    )
    meta: dict[str, Any] | None = Field(
        default=None, description="The result's ``_meta``, when the server sent one."
    )
    error: str | None = None


def proxied_call_response(result: str) -> McpAppCallToolResponse:
    """A proxied call's answer: the words, and the content and ``_meta`` sent beside them.

    One answer for the admin and the personal proxies, held to the budget of the widget's
    own tool call (``MCP_APP_RESULT_CONTENT_MAX_BYTES``).

    Args:
        result: What the pool answered (an ``MCPResultText`` when it carried more).

    Returns:
        The successful response.
    """
    content, meta = widget_result_parts(result)
    return McpAppCallToolResponse(
        success=True, result=str(result), content=content, meta=meta or None
    )


class McpAppReadResourceRequest(BaseModel):
    """Request for proxying a resource read from an MCP App iframe."""

    uri: str = Field(..., min_length=1, max_length=2048)


class McpAppReadResourceResponse(BaseModel):
    """Response for a proxied MCP App resource read."""

    success: bool
    content: str | None = None
    mime_type: str | None = None
    error: str | None = None
