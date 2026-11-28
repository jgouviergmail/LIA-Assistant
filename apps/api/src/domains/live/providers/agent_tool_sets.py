"""The tool sets of an agent-bound live provider, as the connector remembers them.

A provider whose sessions run on an AGENT of the person's (ElevenLabs Agents,
Fish Audio Agents) cannot name its tools per session: LIA creates them in the
person's workspace and attaches them to the agent (``AgentSyncing``). What a
session declares is ONE set of ONE kind — the delegation function, or the
read-only tools of a direct session — recorded on the connector's metadata by
the fingerprint of the bodies LIA sends, so a start is idempotent and a changed
byte names another set.

Everything here is the bookkeeping both vendors share; the vendor's own calls
stay in its provider. The metadata is never mutated: every function answers
new values (the JSONB rule).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any, Literal

from src.core.constants import (
    LIVE_DELEGATION_TOOL_NAME,
    TELEPHONY_LIVE_TOOL_PROVISIONING_CONCURRENCY,
)
from src.domains.live.providers.protocol import LiveSetupInputs
from src.domains.voice_sessions.tool_sets import ToolRelease

#: The two kinds of set a session may declare.
SetKind = Literal["delegation", "direct"]


def declarations_of(inputs: LiveSetupInputs) -> list[dict[str, Any]]:
    """The function declarations a setup carries: the delegation one, or the direct tools."""
    if inputs.tool_declaration is not None:
        return [inputs.tool_declaration]
    return list(inputs.direct_tools)


def set_kind_of(inputs: LiveSetupInputs) -> SetKind:
    """Which KIND of set a setup declares: the delegation function, or the direct tools."""
    return "delegation" if inputs.tool_declaration is not None else "direct"


def tools_fingerprint(bodies: list[dict[str, Any]]) -> str:
    """One digest of everything the workspace must hold for a set, in its order.

    Read on the BODIES the workspace is sent, as the phone does: a changed
    description, a parameter, a timeout an operator raised — any byte LIA sends —
    names another set, which is created and replaces the old one.
    """
    canonical = json.dumps(bodies, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def held_sets(
    metadata: dict[str, Any], *, tools_key: str, kinds_key: str
) -> tuple[dict[str, list[str]], dict[str, str]]:
    """The tool sets LIA holds on the connector, by fingerprint, and which one each kind holds."""
    held = {
        str(fingerprint): [str(tool_id) for tool_id in ids]
        for fingerprint, ids in (metadata.get(tools_key) or {}).items()
        if isinstance(ids, list)
    }
    kinds = {str(kind): str(value) for kind, value in (metadata.get(kinds_key) or {}).items()}
    return held, kinds


def recorded_tool_ids(metadata: dict[str, Any], *, tools_key: str) -> set[str]:
    """Every workspace tool id LIA created for the connector, across fingerprints."""
    held = metadata.get(tools_key) or {}
    return {str(tool_id) for ids in held.values() if isinstance(ids, list) for tool_id in ids}


def retire_previous(
    held: dict[str, list[str]], kinds: dict[str, str], kind: str, fingerprint: str
) -> list[str]:
    """Make ``fingerprint`` the set of ``kind``; the ids of the set it held before, if another.

    A set the metadata holds under a bare fingerprint (the shape before the
    kinds were recorded) is simply adopted the first time its kind names it.
    """
    previous = kinds.get(kind)
    kinds[kind] = fingerprint
    if not previous or previous == fingerprint:
        return []
    return held.pop(previous, [])


def lia_tool_names() -> frozenset[str]:
    """The names LIA gives the client tools it creates: the delegation, every live lookup."""
    from src.domains.agents.telephony.live_tools import live_tool_specs

    return frozenset({LIVE_DELEGATION_TOOL_NAME, *(spec.name for spec in live_tool_specs())})


async def release_all(
    release: Callable[[str], Awaitable[ToolRelease]], tool_ids: list[str]
) -> list[ToolRelease]:
    """Release each tool, concurrently under the provisioning bound, outcomes in order.

    Args:
        release: The vendor's release of ONE tool, which never raises.
        tool_ids: The tools to release.
    """
    outcomes: dict[int, ToolRelease] = {}
    gate = asyncio.Semaphore(TELEPHONY_LIVE_TOOL_PROVISIONING_CONCURRENCY)

    async def _release(index: int, tool_id: str) -> None:
        async with gate:
            outcomes[index] = await release(tool_id)

    async with asyncio.TaskGroup() as group:
        for index, tool_id in enumerate(tool_ids):
            group.create_task(_release(index, tool_id))
    return [outcomes[index] for index in range(len(tool_ids))]


__all__ = [
    "SetKind",
    "declarations_of",
    "held_sets",
    "lia_tool_names",
    "recorded_tool_ids",
    "release_all",
    "retire_previous",
    "set_kind_of",
    "tools_fingerprint",
]
