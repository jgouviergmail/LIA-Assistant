"""Typed personal MCP metadata port; consumers never import its business owner."""

from typing import Literal, Protocol
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.infrastructure.mcp.confirmation import ToolChoice


class PersonalMCPToolItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tool_name: str
    description: str
    title: str | None
    # The person's own choice that applies, and a « never » suspended by a new
    # declaration — what the assistant describes (spec 2026-10-30 D6, D7).
    choice: ToolChoice | None
    choice_suspended: bool
    # False: switched off by the person, offered to no run. Defaulted: a payload stored
    # before per-tool states existed (a draft, a checkpoint) still reads.
    enabled: bool = Field(
        default=True,
        json_schema_extra={
            "x-semantic-disposition": {
                "category": "description",
                "reason": "Whether the person left this tool on for LIA",
            }
        },
    )


class PersonalMCPRedirectionItem(BaseModel):
    """Another host a server's OAuth authorization goes through (hosts only, no address)."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    asked_host: str
    contacted_host: str


class PersonalMCPReadItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: UUID
    name: str
    endpoint_host: str | None
    auth_type: Literal["none", "api_key", "bearer", "oauth2", "managed"] = Field(
        json_schema_extra={
            "x-semantic-disposition": {
                "category": "description",
                "reason": "How LIA authenticates to the server (managed: through a platform)",
            }
        }
    )
    status: Literal["active", "inactive", "auth_required", "error"]
    is_enabled: bool
    plugin_id: UUID | None
    domain_description: str | None
    timeout_seconds: int
    hitl_required: bool | None
    iterative_mode: bool
    react_expand_iterative: bool | None
    suspended_tool_choices: int
    header_name: str | None
    has_credentials: bool
    has_oauth_credentials: bool
    oauth_scopes: str | None
    # What the settings card states too: the authorization server answered elsewhere.
    oauth_redirections: tuple[PersonalMCPRedirectionItem, ...]
    tool_count: int
    # Defaulted for the same reason: a stored payload without it reads as « none off ».
    disabled_tool_count: int = Field(
        default=0,
        json_schema_extra={
            "x-semantic-disposition": {
                "category": "description",
                "reason": "How many tools of the last catalogue the person switched off",
            }
        },
    )
    # A platform's server (ADR-413); defaulted, a stored payload without them is the
    # person's own server.
    managed_by: str | None = Field(
        default=None,
        json_schema_extra={
            "x-semantic-disposition": {
                "category": "description",
                "reason": "The platform managing the server (composio), if any",
            }
        },
    )
    managed_item: str | None = Field(
        default=None,
        json_schema_extra={
            "x-semantic-disposition": {
                "category": "description",
                "reason": "The platform's key for the server (a toolkit slug)",
            }
        },
    )
    platform_available: bool | None = Field(
        default=None,
        json_schema_extra={
            "x-semantic-disposition": {
                "category": "description",
                "reason": "Whether its platform is usable now (its switch and connector on)",
            }
        },
    )
    tools: tuple[PersonalMCPToolItem, ...]
    next_tool_offset: int | None
    last_connected_at: AwareDatetime | None
    # When LIA last called one of its tools and the server answered (owner request
    # 2026-12-18); defaulted, a stored payload without it was never used since recorded.
    # Typed from birth: an instant, never added to the semantic debt.
    last_used_at: AwareDatetime | None = Field(
        default=None, json_schema_extra={"x-semantic-type": "datetime"}
    )
    has_connection_error: bool
    created_at: AwareDatetime
    updated_at: AwareDatetime


class PersonalMCPMetadataReader(Protocol):
    async def __call__(
        self,
        db: AsyncSession,
        owner_id: UUID,
        *,
        server_id: UUID | None,
        offset: int,
        limit: int,
        tools_offset: int,
        tools_limit: int,
    ) -> tuple[tuple[PersonalMCPReadItem, ...], int]: ...
