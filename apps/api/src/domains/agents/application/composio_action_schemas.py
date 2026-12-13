"""The assistant's Composio acts (ADR-413): what each asks, what its card shows.

A draft seals what the person was shown (a toolkit's facts, or one of their Composio
servers and the tools it exposes), and its execution refuses a draft that no longer
says what it was built from. The vendor's names are untrusted display data.
"""

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints

from src.core.constants import MCP_TOOL_CHOICE_NAME_MAX_LENGTH
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.infrastructure.mcp.composio_contract import ToolkitConnectionKind, ToolkitState

#: The most tools one choice names (the server's cap is enforced by the settings' flow).
COMPOSIO_TOOLS_CHOICE_MAX = 200

_Slug = Annotated[str, StringConstraints(min_length=1, max_length=100, pattern=r"^[a-z0-9_\-]+$")]
_ToolName = Annotated[
    str,
    StringConstraints(min_length=1, max_length=MCP_TOOL_CHOICE_NAME_MAX_LENGTH),
    SemanticDisposition("control", "One tool of the app, by its exact slug"),
]


class ComposioField(StrEnum):
    """The fields a Composio act may change, as the page's invalidations name them."""

    CONNECT = "composio_connect"
    DISCONNECT = "composio_disconnect"
    TOOLS = "composio_tools"


class ComposioToolkitSnapshot(BaseModel):
    """A toolkit as the person was shown it."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    slug: str
    name: str
    connection: ToolkitConnectionKind
    state: ToolkitState
    tools_count: int = Field(ge=0)


class ComposioServerSnapshot(BaseModel):
    """One of the person's Composio servers as they were shown it."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    server_id: UUID
    name: str
    toolkit: str
    status: str
    is_enabled: bool


_APP = SemanticDisposition("control", "The app's identifier, from the catalogue read")
_SERVER_ID = SemanticDisposition("control", "The person's Composio server, from the catalogue read")
_TOOL_SLUGS = SemanticDisposition("control", "Exactly the tools the server should expose")


def _said(disposition: SemanticDisposition) -> dict[str, JsonValue]:
    return {
        "x-semantic-disposition": {
            "category": disposition.category,
            "reason": disposition.reason,
        }
    }


class ComposioConnectInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_extra=_said(SemanticDisposition("control", "The app to connect")),
    )
    slug: Annotated[_Slug, _APP] = Field(
        description="The toolkit's exact slug, from the catalogue read"
    )


class ComposioConnectObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    request: ComposioConnectInput
    expected: ComposioToolkitSnapshot


class ComposioConnectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    composio_connect: ComposioConnectObservation


class ComposioDisconnectInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_extra=_said(SemanticDisposition("control", "The server to disconnect")),
    )
    server_id: Annotated[UUID, _SERVER_ID] = Field(
        description="The person's Composio server, from the catalogue read"
    )


class ComposioDisconnectObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    request: ComposioDisconnectInput
    expected: ComposioServerSnapshot


class ComposioDisconnectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    composio_disconnect: ComposioDisconnectObservation


class ComposioToolsInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_extra=_said(SemanticDisposition("control", "A server and its chosen tools")),
    )
    server_id: Annotated[UUID, _SERVER_ID] = Field(
        description="The person's Composio server, from the catalogue read"
    )
    tools: Annotated[tuple[_ToolName, ...], _TOOL_SLUGS] = Field(
        min_length=1,
        max_length=COMPOSIO_TOOLS_CHOICE_MAX,
        description="Exactly the tools the server should expose (tool slugs)",
    )


class ComposioToolsObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    request: ComposioToolsInput
    expected: ComposioServerSnapshot
    exposed: tuple[str, ...]


class ComposioToolsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    composio_tools: ComposioToolsObservation


def toolkit_target(toolkit: ComposioToolkitSnapshot) -> dict[str, JsonValue]:
    """What a connection's card shows of its toolkit."""
    return {
        "name": toolkit.name,
        "slug": toolkit.slug,
        "connection": toolkit.connection,
        "tools_count": toolkit.tools_count,
    }


def server_target(server: ComposioServerSnapshot) -> dict[str, JsonValue]:
    """What a card shows of one of the person's Composio servers."""
    return {
        "id": str(server.server_id),
        "name": server.name,
        "toolkit": server.toolkit,
        "is_enabled": server.is_enabled,
    }


def tools_target(server: ComposioServerSnapshot, tools: tuple[str, ...]) -> dict[str, JsonValue]:
    """A server and the tools it exposes."""
    return {**server_target(server), "tools": list(tools), "tool_count": len(tools)}


def canonical_composio_connect(draft: ApplicationActionDraftContent) -> bool:
    """Whether a connection's draft says exactly what it was built from."""
    selected = ComposioConnectPatch.model_validate(draft.intent).composio_connect
    target = {"composio_connect": toolkit_target(selected.expected)}
    return (
        selected.request.slug == selected.expected.slug
        and draft.before == target
        and draft.after == target
    )


def canonical_composio_disconnect(draft: ApplicationActionDraftContent) -> bool:
    """Whether a disconnection's draft says exactly what it was built from."""
    selected = ComposioDisconnectPatch.model_validate(draft.intent).composio_disconnect
    return (
        selected.request.server_id == selected.expected.server_id
        and draft.before == {"composio_disconnect": server_target(selected.expected)}
        and draft.after == {"composio_disconnect": None}
    )


def canonical_composio_tools(draft: ApplicationActionDraftContent) -> bool:
    """Whether a choice of tools' draft says exactly what it was built from."""
    selected = ComposioToolsPatch.model_validate(draft.intent).composio_tools
    return (
        selected.request.server_id == selected.expected.server_id
        and draft.before == {"composio_tools": tools_target(selected.expected, selected.exposed)}
        and draft.after
        == {"composio_tools": tools_target(selected.expected, selected.request.tools)}
    )
