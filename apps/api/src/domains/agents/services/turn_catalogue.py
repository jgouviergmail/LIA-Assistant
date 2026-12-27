"""The tools one turn may be offered — built once, read by every execution mode.

The request snapshot (``request_tool_manifests_ctx``) is the authority on which
tools exist for a turn: the pipeline planner, the ReAct loop, the router's
ranking and the initiative all read it, and a delegated sub-agent holds
nothing it does not offer. Every reason a tool is withheld is
therefore applied HERE, in one place, so no mode can offer what another
withholds:

1. the global catalogue, minus the administrator's MCP servers the person
   disabled, plus the person's own MCP tools (``build_request_tool_manifests``);
2. minus the tools of a capability an administrator switched off — those its
   spec names (``CapabilitySpec.agents`` / ``tools`` / ``binding_units``); the ReAct loop used to
   bind them while only the pipeline planner dropped them. A switch that closes
   its routes alone (workboard, peers, MCP) names none;
3. minus the tools no connector of the account would run (RC2.1), the SMS tools whose
   live conditions do not hold, and the inbox analysis' reading while the person's analysis
   is off (``emails/inbox_analysis_availability``);
4. minus the application operations the account may not use;
5. minus the families a domain declares for administrators alone
   (``requires_admin``), for every other account — each of those tools still
   checks the privilege at its call (``tools/admin_gate``);
6. LAST, and only in a turn a ``read`` key of the person's own device started
   (``api/access_scope.reads_only``) or for a work that may only read (a proactive work,
   ``read_only=True``, 2026-12-26): minus every tool that acts and every third-party
   tool (:func:`is_offerable_read_only`). A ``standard`` or ``full`` key is not filtered
   here: its confirmations are the card's (external access, spec 2026-11-29).

Steps 3 to 5 are the PERSON's own conditions, and they have one door,
:func:`without_person_withdrawals`: a voice, which declares its tools outside any turn,
asks it too, so no surface offers a person what another withholds from them.

What it knows about a source it keeps is said there too: a category tool no
provider of the account serves is offered as a COPY carrying that category
(``ToolManifest.unserved_category``), which the planner's catalogue entry
publishes (ADR-390 qualification).
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING
from uuid import UUID

from src.domains.agents.api.access_scope import reads_only
from src.domains.agents.emails.inbox_analysis_availability import without_unanalysed_inbox
from src.domains.agents.sms.availability import without_unconsented_sms

if TYPE_CHECKING:
    from src.domains.agents.registry import AgentRegistry
    from src.domains.agents.registry.catalogue import ToolManifest


async def build_turn_catalogue(
    registry: AgentRegistry,
    user_id: UUID,
    active_connector_types: Collection[str] | None,
    *,
    read_only: bool = False,
) -> list[ToolManifest]:
    """The tools this turn may be offered, in catalogue order.

    Must be called AFTER the per-request MCP contexts are set
    (``admin_mcp_disabled_ctx``, ``user_mcp_tools_ctx``), like
    ``build_request_tool_manifests`` it starts from.

    Args:
        registry: The global agent registry.
        user_id: The account the turn serves.
        active_connector_types: The account's active connector types.
        read_only: The run may only read (a proactive work): the same last filter a
            ``read`` key's turn gets.

    Returns:
        The manifests offered to every reader of the turn.
    """
    # Resolved at call time, as the request path always resolved them: the
    # stream's characterization harness substitutes them on their own modules.
    from src.core.context import build_request_tool_manifests
    from src.domains.agents.services.planner_capability_filter import (
        without_disabled_capability_tools,
    )
    from src.domains.agents.tools.connector_requirements import unserved_category_tools

    offered = await without_disabled_capability_tools(
        build_request_tool_manifests(registry), registry
    )
    allowed = await without_person_withdrawals(offered, user_id, active_connector_types)
    # A category tool nothing of the account serves stays offered (its « no provider
    # is connected » is the honest answer); the turn's COPY says so, the registry's
    # manifest being every account's.
    unserved = unserved_category_tools(active_connector_types)
    catalogue = [
        (
            replace(manifest, unserved_category=unserved[manifest.name])
            if manifest.name in unserved
            else manifest
        )
        for manifest in allowed
    ]
    if read_only or reads_only():
        return [manifest for manifest in catalogue if is_offerable_read_only(manifest)]
    return catalogue


async def without_person_withdrawals(
    manifests: Sequence[ToolManifest],
    user_id: UUID,
    active_connector_types: Collection[str] | None,
) -> list[ToolManifest]:
    """A catalogue minus what THIS person's own conditions withhold (steps 3 to 5).

    The one door for whatever depends on the account rather than on the instance: an
    administrator's family, a connector the account lacks, the SMS conditions, the inbox
    analysis the person left off, an application operation the account may not use. A turn
    applies it to its catalogue; a voice applies it to the tools it would declare
    (``telephony/live_tools.available_live_tools``), so a condition added here reaches
    both. Each condition reads the account only when a tool it guards is on offer.

    Args:
        manifests: The tools on offer so far, in their order.
        user_id: The account they are offered to.
        active_connector_types: The account's active connector types; None when
            unknown — then no connector is claimed missing.

    Returns:
        The manifests the person's conditions leave, in the same order.
    """
    # Resolved at call time, like the rest of the turn's catalogue: the stream's
    # characterization harness substitutes them on their own modules.
    from src.domains.agents.application.discovery import filter_application_manifests
    from src.domains.agents.tools.admin_gate import without_admin_only_tools
    from src.domains.agents.tools.connector_requirements import without_unconnected_tools

    permitted = await without_admin_only_tools(manifests, user_id)
    connected = without_unconnected_tools(permitted, active_connector_types)
    consented = await without_unconsented_sms(connected, user_id, active_connector_types)
    analysed = await without_unanalysed_inbox(consented, user_id)
    return await filter_application_manifests(analysed, user_id)


def is_offerable_read_only(manifest: ToolManifest) -> bool:
    """Whether a tool may be offered to a turn a ``read`` key started.

    Args:
        manifest: A tool of the turn's catalogue.

    Returns:
        True for a native tool that changes nothing: its policy is ``read``, or none (a
        ``search`` tool, which may declare no acting policy, boot-checked).
    """
    from src.domains.agents.registry.catalogue import ACTING_POLICIES, is_third_party_tool

    return not is_third_party_tool(manifest) and manifest.mutation_policy not in ACTING_POLICIES
