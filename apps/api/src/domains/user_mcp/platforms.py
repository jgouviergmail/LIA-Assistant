"""Managed platforms of personal MCP servers: declared once, held complete at boot (ADR-413).

A platform manages personal MCP servers on the person's behalf (Composio: one server per
toolkit, each a Composio session). It is reached through one connector of the person's,
which holds its key, and switched by one platform capability. A platform's server is
usable only while both are: otherwise it is inert — never offered to a run, said on the
page — and never deleted (the switch removes the capability, never the record, ADR-280).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import quote
from uuid import UUID

from src.core.constants import COMPOSIO_LOGO_URL_TEMPLATE
from src.domains.connectors.models import ConnectorStatus, ConnectorType
from src.domains.connectors.repository import ConnectorRepository
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.infrastructure.mcp.catalogue_fingerprint import canonical_fingerprint
from src.infrastructure.mcp.result_envelope import ResultEnvelope, answer_schema
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.startup.errors import StartupCompletenessError

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from src.domains.user_mcp.models import UserMCPServer


logger = get_logger(__name__)


class ManagedPlatform(StrEnum):
    """A platform that manages personal MCP servers (``user_mcp_servers.managed_by``)."""

    COMPOSIO = "composio"


@dataclass(frozen=True, slots=True)
class PlatformDeclaration:
    """How one platform is reached and switched.

    Attributes:
        connector_type: The person's connector holding the platform's key.
        capability: The platform capability switching it.
        header_name: The header the key travels in to the platform's MCP endpoints.
        label: The platform's brand name (the server cards' badge).
        logo_template: An item's logo at the platform (``{item}`` its identifier), drawn
            by the page in place of a looked-up icon: the server's address is the
            platform's session, whose own icon is the platform's, not the product's.
        result_envelope: How the platform wraps every tool's answer; the adapters read
            the answer out of it before anything reads the result (ADR-413 amendment
            2026-12-12). None for a platform sending its servers' answers as they are.
    """

    connector_type: ConnectorType
    capability: PlatformCapability
    header_name: str
    label: str
    logo_template: str
    result_envelope: ResultEnvelope | None


#: Every platform, declared once (held complete at boot).
PLATFORMS: Final[Mapping[ManagedPlatform, PlatformDeclaration]] = MappingProxyType(
    {
        ManagedPlatform.COMPOSIO: PlatformDeclaration(
            connector_type=ConnectorType.COMPOSIO,
            capability=PlatformCapability.COMPOSIO,
            header_name="x-api-key",
            label="Composio",
            logo_template=COMPOSIO_LOGO_URL_TEMPLATE,
            # Measured on the YouTube, AllTrails and LinkedIn answers (2026-12-11/12), and
            # what the vendor's catalogue declares (``output_parameters``): each answer is
            # ``{"successful", "data", "error", "log_id"}``, the toolkit's own under "data".
            result_envelope=ResultEnvelope(
                payload_key="data",
                verdict_key="successful",
                error_key="error",
                status_key="status_code",
                request_id_key="log_id",
            ),
        )
    }
)


def assert_platform_registry_completeness() -> None:
    """Refuse a platform the registry does not declare (ADR-085).

    Raises:
        StartupCompletenessError: Naming every undeclared platform.
    """
    missing = sorted(platform.value for platform in ManagedPlatform if platform not in PLATFORMS)
    if missing:
        raise StartupCompletenessError(f"managed platforms without a declaration: {missing}")


async def available_platforms(db: AsyncSession, user_id: UUID) -> frozenset[ManagedPlatform]:
    """The platforms whose servers this account can use now.

    Args:
        db: A session; nothing is written.
        user_id: The account.

    Returns:
        Each platform whose capability is on and whose connector is active.
    """
    repository = ConnectorRepository(db)
    available: set[ManagedPlatform] = set()
    for platform, declaration in PLATFORMS.items():
        if not await is_capability_enabled(declaration.capability):
            continue
        connector = await repository.get_by_user_and_type(user_id, declaration.connector_type)
        if connector is not None and connector.status == ConnectorStatus.ACTIVE:
            available.add(platform)
    return frozenset(available)


def selection_digest(chosen: Sequence[str]) -> str:
    """The identity of a platform server's chosen tools, whatever their order ("" for none).

    Part of the server's configuration identity: a person changing the exposed tools
    changes the configuration, so the catalogue that follows is never read as « the
    server changed its contract ».
    """
    return canonical_fingerprint(sorted(chosen)) if chosen else ""


def server_selection(server: UserMCPServer) -> str:
    """The digest of the tools a platform's server exposes (its ``managed_state``)."""
    state = server.managed_state if isinstance(server.managed_state, dict) else {}
    tools = state.get("tools")
    return selection_digest([str(t) for t in tools]) if isinstance(tools, list) else ""


def managed_platform_of(server: UserMCPServer) -> ManagedPlatform | None:
    """The platform managing a server; None for the person's own — and for a value no
    platform answers to (retired by a later version, a downgrade), which leaves the
    server inert rather than breaking whoever reads it."""
    if not server.managed_by:
        return None
    try:
        return ManagedPlatform(server.managed_by)
    except ValueError:
        logger.warning("managed_platform_unknown", server_id=str(server.id))
        return None


def result_envelope_of(server: UserMCPServer) -> ResultEnvelope | None:
    """The envelope a server's answers come in: its platform's; None for the person's own.

    A server naming no platform LIA knows has none: its answers are read as sent.
    """
    platform = managed_platform_of(server)
    return PLATFORMS[platform].result_envelope if platform is not None else None


#: The ``managed_state`` key holding what a platform declares of its tools' answers, by tool
#: name (ADR-390 amendment 2026-12-12). Beside the chosen tools, never part of the
#: configuration's identity (``server_selection`` reads the tools alone).
DECLARED_ANSWERS_KEY = "answers"


def declared_output_schema(server: UserMCPServer, tool: Mapping[str, Any]) -> dict[str, Any] | None:
    """What describes a tool's answer: its server's declaration, else its platform's.

    The person's own server's ``outputSchema`` is kept as sent. A platform's server sends
    its answers in the platform's envelope, which the adapter opens: its own declaration
    is read through that envelope too, so the paths a plan passes are the answer's. One
    naming no field of the answer yields to what the platform's catalogue declared, kept
    with the server (``DECLARED_ANSWERS_KEY``). The person's own server never reads a
    platform's facts.

    Args:
        server: The tool's server.
        tool: The tool as the catalogue holds it (``name``, ``output_schema``).

    Returns:
        The answer's JSON Schema, or None when nothing declares it.
    """
    own = tool.get("output_schema")
    declared_own = own if isinstance(own, dict) and own else None
    platform = managed_platform_of(server)
    if platform is None:
        return declared_own
    envelope = PLATFORMS[platform].result_envelope
    if declared_own is not None:
        answer = declared_own if envelope is None else answer_schema(declared_own, envelope)
        if answer is not None:
            return answer
    state = server.managed_state if isinstance(server.managed_state, dict) else {}
    answers = state.get(DECLARED_ANSWERS_KEY)
    declared = answers.get(str(tool.get("name"))) if isinstance(answers, dict) else None
    return declared if isinstance(declared, dict) else None


def listed_in_lia(server: UserMCPServer) -> bool:
    """Whether a server is in LIA's list of servers.

    A platform's server switched off leaves it for its platform's catalogue, where it
    stays, switched off, until connected again or disconnected (ADR-413).
    """
    return not server.managed_by or server.is_enabled


def platform_logo(server: UserMCPServer) -> str | None:
    """The platform's logo of a server's item; None for the person's own server.

    Args:
        server: The server.

    Returns:
        The logo's address (the item one path segment, whatever it holds), or None.
    """
    platform = managed_platform_of(server)
    if platform is None or not server.managed_item:
        return None
    return PLATFORMS[platform].logo_template.format(item=quote(server.managed_item, safe=""))


def platform_usable(server: UserMCPServer, available: frozenset[ManagedPlatform]) -> bool | None:
    """Whether a platform's server is usable now; None for the person's own server.

    A server naming an unknown platform is not usable (False).
    """
    if not server.managed_by:
        return None
    platform = managed_platform_of(server)
    return platform is not None and platform in available


async def usable_servers(
    db: AsyncSession, user_id: UUID, servers: Sequence[UserMCPServer]
) -> list[UserMCPServer]:
    """The servers a run may use: the person's own, and a platform's while it is available.

    Args:
        db: A session; nothing is written.
        user_id: The account.
        servers: Its enabled and active servers.

    Returns:
        The servers, in order, without a platform's whose platform is unavailable
        (inert, never deleted). No platform is asked about when none is managed.
    """
    if not any(server.managed_by for server in servers):
        return list(servers)
    available = await available_platforms(db, user_id)
    return [server for server in servers if platform_usable(server, available) is not False]


__all__ = [
    "DECLARED_ANSWERS_KEY",
    "PLATFORMS",
    "ManagedPlatform",
    "PlatformDeclaration",
    "assert_platform_registry_completeness",
    "available_platforms",
    "declared_output_schema",
    "managed_platform_of",
    "platform_usable",
    "result_envelope_of",
    "selection_digest",
    "server_selection",
    "usable_servers",
]
