"""LIA's tools in the person's ElevenLabs workspace: created whole, verified, repaired in place.

ONE door for both voice surfaces that put LIA's tools on an ElevenLabs agent —
the phone's WEBHOOK tools (ADR-290) and the live session's CLIENT tools
(ADR-300, ADR-373). Before a conversation opens on an agent, what the workspace
serves is read and held against what LIA would send today: a tool someone
edited on the portal is rewritten in place, a tool the workspace lost is
re-created in its position, and a set that cannot be made exact refuses the
conversation (owner decision 2026-11-11: never an agent with tools out of date
or incomplete).

Measured 2026-11-11 on a throwaway agent and throwaway tools (dev workspace):

- the workspace serves back every field LIA sent, unchanged — enums in their
  order, the webhook's header in clear — and ADDS its own defaults (execution
  mode, interruption settings, per-parameter metadata), so a tool holds LIA's
  body when everything LIA sent is served as sent (:func:`holds`);
- ``PATCH /tools/{id}`` REPLACES the tool's config under the same id, a field
  set by hand falling back to the vendor's default;
- a tool deleted with force is taken off every agent silently, and naming it in
  an agent PATCH answers 404.

The algorithm itself is every vendor's (``voice_sessions/tool_sets``): this
module is its ElevenLabs binding — the workspace's own listing, the envelope a
body travels in, what the vendor fails with, and the count of its repairs. It
lives in ``telephony`` beside the client both surfaces already share; ``live``
imports it, ``telephony`` never imports ``live``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final

import httpx
import structlog

from src.domains.telephony.client import ElevenLabsAgentsError
from src.domains.voice_sessions import tool_sets
from src.domains.voice_sessions.tool_sets import RepairSurface, SetRepair, ToolSetVendor, holds
from src.infrastructure.observability.metrics_live import live_agent_tools_repaired_total

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from src.domains.telephony.client import ElevenLabsAgentsClient, ToolKind

logger = structlog.get_logger(__name__)

#: What a vendor operation may fail with: a refusal, or a request that never got an answer.
VENDOR_FAILURES: tuple[type[Exception], ...] = (ElevenLabsAgentsError, httpx.RequestError)
#: How ElevenLabs' tool sets read: a body travels in a ``tool_config`` envelope,
#: and the workspace serves that config back.
_VENDOR: Final = ToolSetVendor(
    failures=VENDOR_FAILURES, sent_config=lambda body: body["tool_config"]
)


def agent_tool_ids(agent: dict[str, Any]) -> list[str]:
    """The tool ids an agent carries, as the vendor serves them (``prompt.tool_ids``).

    Args:
        agent: The agent as ``GET /agents/{id}`` returns it.

    Returns:
        The ids, in the vendor's order; empty when it names none.
    """
    config = agent.get("conversation_config")
    agent_block = config.get("agent") if isinstance(config, dict) else None
    prompt = agent_block.get("prompt") if isinstance(agent_block, dict) else None
    ids = prompt.get("tool_ids") if isinstance(prompt, dict) else None
    return [str(tool_id) for tool_id in ids or [] if isinstance(tool_id, str)]


async def read_workspace_tools(
    client: ElevenLabsAgentsClient, kind: ToolKind
) -> dict[str, dict[str, Any]]:
    """The workspace's tools of one kind, as the vendor serves them, by id.

    Args:
        client: The vendor client on the person's key.
        kind: The kind of tools to read.

    Returns:
        ``{tool id: tool_config}``.

    Raises:
        ElevenLabsAgentsError: On a vendor refusal.
        httpx.RequestError: When the listing got no answer.
    """
    return {
        str(tool["id"]): config
        for tool in await client.list_tools(kind)
        if isinstance(config := tool.get("tool_config"), dict)
    }


async def create_tools(
    client: ElevenLabsAgentsClient, bodies: Sequence[dict[str, Any]]
) -> list[str]:
    """Create every tool, concurrently under the bound, all or nothing.

    Never leaves half a set behind: on a failure, what was created is removed
    (forced) before the failure is raised — a tool the caller never recorded
    would be orphaned in the person's workspace.

    Args:
        client: The vendor client on the person's key.
        bodies: The ``POST /tools`` bodies, in the set's order.

    Returns:
        The vendor ids, in the bodies' order.

    Raises:
        ElevenLabsAgentsError: The first refusal, once everything created was removed.
        httpx.RequestError: The first request that got no answer, likewise.
    """
    return await tool_sets.create_tools(client, bodies, vendor=_VENDOR)


def carries(
    attached: Sequence[str],
    bodies: Sequence[dict[str, Any]],
    served: Mapping[str, dict[str, Any]],
) -> bool:
    """Whether the tools an agent already carries ARE the set LIA would send today.

    The ElevenLabs reading of :func:`tool_sets.carries`: a sibling connector on
    the same workspace created the very bodies this one would, and its tools
    are adopted rather than copied.

    Args:
        attached: The tool ids the agent carries, in its order.
        bodies: What LIA sends for each tool today, in the set's order.
        served: The workspace's tools of the set's kind (:func:`read_workspace_tools`).
    """
    return tool_sets.carries(attached, bodies, served, vendor=_VENDOR)


def _count_repair(surface: RepairSurface, repair: SetRepair) -> None:
    """Count and log what a repair did; nothing for a set that held."""
    lost, drifted = len(repair.recreated), len(repair.rewritten)
    if not (lost or drifted):
        return
    live_agent_tools_repaired_total.labels(surface=surface, reason="lost").inc(lost)
    live_agent_tools_repaired_total.labels(surface=surface, reason="drifted").inc(drifted)
    logger.info(
        "elevenlabs_tool_set_repaired",
        surface=surface,
        recreated=lost,
        rewritten=drifted,
        tool_count=len(repair.ids),
    )


async def repair_set(
    client: ElevenLabsAgentsClient,
    ids: Sequence[str],
    bodies: Sequence[dict[str, Any]],
    served: Mapping[str, dict[str, Any]],
    *,
    surface: RepairSurface,
) -> SetRepair:
    """Make every tool of a set hold exactly LIA's body, before an agent is handed it.

    A tool the workspace no longer serves is re-created in its position; a tool
    that no longer holds what LIA sends (edited on the portal, or a body LIA
    changed without a new set) is rewritten in place, under its id. Nothing is
    written for a tool that holds. All or nothing: on a failure the tools this
    repair created are removed before the failure is raised — the caller records
    the repaired ids only once this returned.

    Args:
        client: The vendor client on the person's key.
        ids: The set's recorded tool ids, aligned with ``bodies``.
        bodies: What LIA sends for each tool today.
        served: The workspace's tools of the set's kind (:func:`read_workspace_tools`).
        surface: The voice surface the set serves, for the count.

    Returns:
        The repaired set.

    Raises:
        ValueError: When ``ids`` and ``bodies`` are not aligned.
        ElevenLabsAgentsError: The first refusal, once the re-created tools were removed.
        httpx.RequestError: The first request that got no answer, likewise.
    """
    repair = await tool_sets.repair_set(client, ids, bodies, served, vendor=_VENDOR)
    _count_repair(surface, repair)
    return repair


__all__ = [
    "VENDOR_FAILURES",
    "RepairSurface",
    "SetRepair",
    "agent_tool_ids",
    "carries",
    "create_tools",
    "holds",
    "read_workspace_tools",
    "repair_set",
]
