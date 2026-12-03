"""Passive guidance for personal MCP tools, without invoking a tool by its name.

Handshake instructions and a previously stored reference for the same catalogue
remain available. Neither discovery nor planner preparation calls or refreshes
``read_me``. It is an ordinary tool in both engines, subject to the same owner
authority and effect gate as every other MCP tool (ADR-255/ADR-368).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from src.core.context import user_mcp_tools_ctx
from src.infrastructure.mcp.catalogue_snapshot import (
    CatalogueSnapshot,
    ValidSnapshot,
    parse_catalogue_snapshot,
)
from src.infrastructure.mcp.user_pool import PoolEntry

if TYPE_CHECKING:
    from src.domains.user_mcp.models import UserMCPServer


@dataclass(frozen=True)
class ReferenceSource:
    """What the pipeline planner may read about one standard personal server.

    Attributes:
        user_id: The account owning the server.
        server_id: The server.
        domain: The exact domain slug the registration allocated to it.
        timeout_seconds: The server's own tool timeout.
        entry: The pool entry — this worker's copy of the fetched reference.
        snapshot: The persisted snapshot, only when it describes this very
            catalogue and configuration.
    """

    user_id: UUID
    server_id: UUID
    domain: str
    timeout_seconds: int
    entry: PoolEntry
    snapshot: CatalogueSnapshot | None


def reference_source(
    server: UserMCPServer, entry: PoolEntry, *, user_id: UUID, domain: str
) -> ReferenceSource | None:
    """The source of a standard server registered for this turn.

    Args:
        server: The server row read for this turn.
        entry: What the pool holds for it.
        user_id: The account.
        domain: Its exact domain slug.

    Returns:
        The source, or None when the server offers neither ``read_me`` nor instructions.
    """
    if not (entry.has_reference_tool or entry.server_instructions):
        return None
    read = parse_catalogue_snapshot(server.discovered_tools_cache)
    snapshot = (
        read.snapshot
        if isinstance(read, ValidSnapshot) and _describes(read.snapshot, entry)
        else None
    )
    return ReferenceSource(
        user_id=user_id,
        server_id=server.id,
        domain=domain,
        timeout_seconds=server.timeout_seconds,
        entry=entry,
        snapshot=snapshot,
    )


def _describes(snapshot: CatalogueSnapshot, entry: PoolEntry) -> bool:
    """A stored reference documents THIS catalogue: a catalogue change clears it."""
    return (
        snapshot.catalogue_fingerprint == entry.catalogue_fingerprint
        and snapshot.configuration_fingerprint == entry.configuration_fingerprint
    )


async def collect_user_references(
    selected_domains: Sequence[str], *, now: datetime
) -> dict[str, str]:
    """The guidance of every standard personal server whose domain was selected.

    Args:
        selected_domains: The router-selected domain slugs.
        now: The turn's instant (UTC), retained for caller compatibility.

    Returns:
        Server name → its instructions then its reference; servers with neither
        are absent. This reader performs no I/O.
    """
    ctx = user_mcp_tools_ctx.get()
    if ctx is None:
        return {}
    selected = set(selected_domains)
    chosen = [
        (name, source)
        for name, source in ctx.server_reference_sources.items()
        if source.domain in selected
    ]
    texts = [_guidance(source) for _name, source in chosen]
    return {name: text for (name, _source), text in zip(chosen, texts, strict=True) if text}


def _guidance(source: ReferenceSource) -> str:
    reference, _fetched_at = _stored(source)
    return "\n\n".join(part for part in (source.entry.server_instructions, reference) if part)


def _stored(source: ReferenceSource) -> tuple[str | None, datetime | None]:
    """The most recent successful fetch: this worker's, or the persisted one."""
    held: list[tuple[str | None, datetime]] = []
    if source.entry.reference_fetched_at is not None:
        held.append((source.entry.reference_content, source.entry.reference_fetched_at))
    snapshot = source.snapshot
    if snapshot is not None and snapshot.reference_fetched_at is not None:
        held.append((snapshot.reference_content, snapshot.reference_fetched_at))
    if not held:
        return None, None
    return max(held, key=lambda pair: pair[1])


__all__ = [
    "ReferenceSource",
    "collect_user_references",
    "reference_source",
]
