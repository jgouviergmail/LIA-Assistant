"""
User MCP Server domain models.

Stores per-user MCP server configurations with encrypted credentials.
Each user can declare their own MCP servers (streamable_http only)
with independent authentication (none, API key, Bearer, OAuth 2.1).

Phase: evolution F2.1 — MCP Per-User
Created: 2026-02-28
"""

from datetime import datetime
from enum import Enum
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.core.constants import MCP_DEFAULT_TIMEOUT_SECONDS
from src.infrastructure.database.models import BaseModel

#: Mirrored EXACTLY by the migration (the replay check compares the comments).
MANAGED_BY_COMMENT = "The platform managing this server (composio); NULL: the person's own."
MANAGED_ITEM_COMMENT = "The platform's key for this server (a Composio toolkit slug)."
MANAGED_STATE_COMMENT = "The platform's own facts about this server (its session, its account)."
#: A platform's server names its item and authenticates through it; only it does.
MANAGED_TOGETHER = (
    "(managed_by IS NULL AND managed_item IS NULL AND auth_type <> 'managed') OR "
    "(managed_by IS NOT NULL AND managed_item IS NOT NULL AND auth_type = 'managed')"
)


class UserMCPAuthType(str, Enum):
    """Authentication type for a user MCP server."""

    NONE = "none"
    API_KEY = "api_key"
    BEARER = "bearer"
    OAUTH2 = "oauth2"
    #: Through a managed platform (``managed_by``): the platform's key, held by its
    #: connector, never in this server's credentials (ADR-413).
    MANAGED = "managed"


class UserMCPServerStatus(str, Enum):
    """Connection/auth status of a user MCP server."""

    ACTIVE = "active"  # Connected and operational
    INACTIVE = "inactive"  # Manually disabled by user
    AUTH_REQUIRED = "auth_required"  # OAuth token expired/revoked
    ERROR = "error"  # Connection or protocol error


class UserMCPTestErrorCode(str, Enum):
    """Why a connection test did not succeed, for every client to state in its own language."""

    # An OAuth server holds no usable token: the remedy is an authorization, not a retry.
    OAUTH_AUTHORIZATION_REQUIRED = "oauth_authorization_required"


class UserMCPServer(BaseModel):
    """
    Per-user MCP server configuration.

    Stores server URL, authentication credentials (Fernet-encrypted),
    discovered tools cache, and connection status. Only streamable_http
    transport is allowed for security (no stdio).

    Credential formats (encrypted JSON in credentials_encrypted):
    - API_KEY:  {"header_name": "X-API-Key", "api_key": "sk-..."}
    - BEARER:   {"token": "eyJ..."}
    - OAUTH2:   {"access_token": "...", "refresh_token": "...",
                  "expires_at": "ISO8601", "token_type": "Bearer", "scope": "..."}
    """

    __tablename__ = "user_mcp_servers"

    # Foreign key to user
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Server identity
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        doc="User-facing server name (unique per user)",
    )
    url: Mapped[str] = mapped_column(
        String(2048),
        nullable=False,
        doc="Streamable HTTP endpoint URL",
    )
    domain_description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        doc="User-provided domain description for query routing (shown to LLM)",
    )

    # Authentication
    auth_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=UserMCPAuthType.NONE.value,
        server_default="none",
        doc="Authentication type: none, api_key, bearer, oauth2, managed",
    )
    credentials_encrypted: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        doc="Fernet-encrypted JSON credentials (NEVER exposed via API)",
    )

    # OAuth 2.1 metadata (cached discovery results)
    required_header_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        doc="Non-secret authentication requirement for an offline shared installation.",
    )
    oauth_metadata: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
        doc="Cached OAuth authorization server metadata (RFC 8414/9728)",
    )

    # Status
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=UserMCPServerStatus.ACTIVE.value,
        server_default="active",
        doc="Server connection status",
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
        doc="User toggle for enabling/disabling this server",
    )

    # Provenance (ADR-225)
    plugin_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("user_plugins.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Agent Plugins provenance (ADR-225); NULL = manually declared",
        doc=(
            "Provenance link to the Agent Plugins package that installed this "
            "server (ADR-225). NULL = manually declared. SET NULL on raw plugin "
            "deletion turns it back into an ordinary user server; the clean "
            "group uninstall is service-driven."
        ),
    )
    extra_headers: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "Fixed non-secret HTTP headers from a plugin's mcp.json "
            "(agent-plugins.org §7.2.1); auth headers keep precedence"
        ),
        doc=(
            "Fixed non-secret HTTP headers from a plugin's mcp.json (§7.2.1, "
            "ADR-225 arbitrage C). Applied as httpx client default headers; "
            "auth-generated headers keep precedence on name collision. The "
            "spec forbids plugins from shipping secrets here — secrets belong "
            "in credentials_encrypted via auth_type."
        ),
    )

    # Configuration
    timeout_seconds: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=MCP_DEFAULT_TIMEOUT_SECONDS,
        server_default=str(MCP_DEFAULT_TIMEOUT_SECONDS),
        doc="Timeout for tool calls on this server (seconds)",
    )
    hitl_required: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
        doc=(
            "Per-server confirmation: true = always ask, false = follow the server's "
            "declarations; None = the account's strategy, else MCP_HITL_REQUIRED "
            "(infrastructure/mcp/confirmation.py)."
        ),
    )
    iterative_mode: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
        doc=(
            "Enable ReAct iterative mode for this server. When true, the planner "
            "delegates to a ReAct sub-agent that interacts with the server's tools "
            "iteratively. Incurs additional LLM costs (multiple tool calls per request)."
        ),
    )
    react_expand_iterative: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
        comment=(
            "ReAct shape of an iterative server: true = the loop drives its tools, "
            "false = its dedicated agent; NULL = instance default."
        ),
    )

    # Tool discovery cache
    discovered_tools_cache: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
        doc=(
            "The server's catalogue snapshot: a version-2 envelope (tools in canonical order, "
            "discovery date, configuration fingerprint, generation, read_me reference, the "
            "server's ttlMs/cacheScope and instructions — infrastructure/mcp/catalogue_snapshot), "
            "or a legacy list/dict written before 2026-10-28, read forever, never routed"
        ),
    )
    # Deferred by the model, and refused when touched unloaded: megabytes of JSON per
    # server (187 MB for one production account), decoded on the event loop by every
    # row read that did not exclude it — 4.15 s on average per settings list
    # (ADR-283 amendment 2026-12-13). Read alone: get_tool_embeddings_cache.
    tool_embeddings_cache: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
        deferred=True,
        deferred_raiseload=True,
        doc=(
            "Tool vectors by raw tool name, with the embedding model and each vector's "
            "identity (the texts it embeds) — reused per tool, refreshed on the turn path"
        ),
    )

    # Connection tracking
    last_connected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        doc="Last successful connection timestamp",
    )
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        doc=(
            "When LIA last called one of the server's tools and the server answered "
            "(owner request 2026-12-18): what the list sorts by « last used ». Stamped "
            "after the call, in a transaction of its own (`user_mcp/use_stamp.py`)."
        ),
    )
    last_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        doc="Last connection/execution error message",
    )

    # A server a platform manages (domains/user_mcp/platforms, ADR-413): the platform, its
    # catalogue's key for the server (a Composio toolkit), and the platform's own facts.
    managed_by: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment=MANAGED_BY_COMMENT
    )
    managed_item: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment=MANAGED_ITEM_COMMENT
    )
    managed_state: Mapped[dict | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True, comment=MANAGED_STATE_COMMENT
    )

    # NOTE: No ORM relationship to User — user_id FK is sufficient.
    # The User object is never needed when querying MCP servers.
    # A bidirectional relationship would force importing User before
    # mapper configuration, creating fragile import-order dependencies.

    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_user_mcp_server_name"),
        Index(
            "ix_user_mcp_servers_user_enabled",
            "user_id",
            postgresql_where="is_enabled = true AND status = 'active'",
        ),
        CheckConstraint(MANAGED_TOGETHER, name="ck_user_mcp_servers_managed_together"),
        Index(
            "uq_user_mcp_servers_managed_item",
            "user_id",
            "managed_by",
            "managed_item",
            unique=True,
            postgresql_where="managed_by IS NOT NULL",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<UserMCPServer(id={self.id}, name='{self.name}', "
            f"auth_type={self.auth_type}, status={self.status})>"
        )
