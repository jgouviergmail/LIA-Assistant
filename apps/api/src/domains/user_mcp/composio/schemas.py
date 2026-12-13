"""What the Composio routes answer and accept (ADR-413)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr, StringConstraints

from src.core.constants import (
    COMPOSIO_SETUP_FIELD_NAME_PATTERN,
    COMPOSIO_SETUP_FIELDS_MAX,
    COMPOSIO_SETUP_VALUE_MAX_CHARS,
    COMPOSIO_TOOLS_PAGE_LIMIT,
    MCP_TOOL_CHOICE_NAME_MAX_LENGTH,
)

# The vocabularies are the port's (the assistant's operations read them there, ADR-413).
from src.infrastructure.mcp.composio_contract import (
    ConnectStatus,
    ToolkitConnectionKind,
    ToolkitState,
)

_ToolSlug = Annotated[
    str, StringConstraints(min_length=1, max_length=MCP_TOOL_CHOICE_NAME_MAX_LENGTH)
]


class ComposioToolkitItem(BaseModel):
    """One toolkit of the catalogue, and where the person stands with it."""

    slug: str = Field(description="The toolkit's stable identifier (gmail, slack…)")
    name: str = Field(description="Its display name")
    description: str = Field(description="What it does, in the vendor's words (English)")
    logo: str | None = Field(description="Its logo on the vendor's logo host, if any")
    tools_count: int = Field(ge=0, description="How many tools it offers")
    categories: list[str] = Field(description="The vendor's categories")
    connection: ToolkitConnectionKind = Field(
        description="none, managed (Composio's app), oauth, credentials, or setup required"
    )
    state: ToolkitState = Field(description="Where the person stands with it")
    server_id: UUID | None = Field(description="The person's server for it, if any")


class ComposioCategoryCount(BaseModel):
    """One category of the whole catalogue and how many toolkits it holds."""

    name: str = Field(description="The category")
    count: int = Field(ge=0, description="Its toolkits, over the whole catalogue")


class ComposioCataloguePage(BaseModel):
    """One page of the catalogue, with its exact total and the categories' counts."""

    items: list[ComposioToolkitItem] = Field(description="The page")
    total: int = Field(ge=0, description="Every toolkit the filters keep (exact)")
    offset: int = Field(ge=0, description="Where the page starts")
    limit: int = Field(ge=1, description="The page's size")
    categories: list[ComposioCategoryCount] = Field(
        description="Every category of the whole catalogue, counted"
    )


class ComposioConnectResponse(BaseModel):
    """What a connection started: done, or a page to authorize it on."""

    server_id: UUID = Field(description="The person's server for the toolkit")
    status: ConnectStatus = Field(
        description=(
            "connected: usable now; authorize: open redirect_url to finish; pending: "
            "being prepared elsewhere (another tab), read the list again"
        )
    )
    redirect_url: str | None = Field(
        default=None, description="The vendor's page to authorize the toolkit on"
    )


class ComposioDisconnectResponse(BaseModel):
    """What a disconnection removed."""

    vendor_cleared: bool = Field(
        description=(
            "Whether the vendor's session and accounts were removed too (false: the "
            "person's Composio connector is off, the server alone was removed)"
        )
    )


class ComposioToolItem(BaseModel):
    """One tool of a toolkit, as the picker shows it."""

    slug: str = Field(description="The tool's identifier (its MCP name)")
    name: str = Field(description="Its display name")
    description: str = Field(description="What it does, in the vendor's words (English)")
    read_only: bool = Field(description="Whether the vendor declares it read-only")
    exposed: bool = Field(description="Whether the server exposes it now")


class ComposioToolsResponse(BaseModel):
    """A server's toolkit tools and which it exposes."""

    tools: list[ComposioToolItem] = Field(description="Every tool of the toolkit")
    cap: int = Field(ge=1, description="The most tools one server exposes")


class ComposioToolsRequest(BaseModel):
    """The tools a server should expose, in the picker's order (the toolkit and the
    per-server cap are checked by the service)."""

    tools: list[_ToolSlug] = Field(
        min_length=1,
        max_length=COMPOSIO_TOOLS_PAGE_LIMIT,
        description="The tool slugs to expose",
        json_schema_extra={"uniqueItems": True},
    )


class ComposioSetupField(BaseModel):
    """One value a toolkit's project auth config asks for."""

    name: str = Field(description="Its key in the config's credentials")
    label: str = Field(description="Its display name, in the vendor's words (English)")
    description: str = Field(description="What it is, in the vendor's words (English)")
    required: bool = Field(description="Whether the config cannot be created without it")
    secret: bool = Field(description="Whether it is a secret, typed hidden")
    default: str | None = Field(
        description="What the vendor uses when none is given (never for a secret)"
    )


class ComposioSetupScheme(BaseModel):
    """One way the toolkit can authenticate, and what its config asks for."""

    mode: str = Field(description="The scheme (OAUTH2, S2S_OAUTH2…)")
    redirect_uri: str | None = Field(
        description="The address to register in the person's own OAuth app, if it has one"
    )
    fields: list[ComposioSetupField] = Field(description="The values asked, required first")


class ComposioSetupForm(BaseModel):
    """What creating a toolkit's project auth config from LIA asks (ADR-413)."""

    slug: str = Field(description="The toolkit's identifier")
    name: str = Field(description="Its display name")
    configured: bool = Field(description="Whether the person's project already holds one")
    schemes: list[ComposioSetupScheme] = Field(description="The schemes the config may use")


_SetupFieldName = Annotated[str, StringConstraints(pattern=COMPOSIO_SETUP_FIELD_NAME_PATTERN)]
_SetupValue = Annotated[SecretStr, Field(max_length=COMPOSIO_SETUP_VALUE_MAX_CHARS)]


class ComposioSetupRequest(BaseModel):
    """The person's values for a toolkit's project auth config: sent once, kept nowhere."""

    mode: str = Field(min_length=1, max_length=64, description="The scheme chosen")
    values: dict[_SetupFieldName, _SetupValue] = Field(
        max_length=COMPOSIO_SETUP_FIELDS_MAX,
        description="The values, keyed by field name; never logged, stored or answered",
    )


class ComposioSetupResult(BaseModel):
    """A project auth config was created: the toolkit's connection may proceed."""

    configured: bool = Field(description="Always true once the config exists")
