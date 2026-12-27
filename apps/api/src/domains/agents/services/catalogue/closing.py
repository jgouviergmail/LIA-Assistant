"""Close a planner catalogue: the source of every required handle stays offered.

A catalogue that respects its cap but offers no runnable plan is worth nothing
(production incident 2026-07-30: ``reply_email_tool`` offered, ``get_emails_tool``,
the only source of its message id, cut at a score of 0.010). ``closure.py`` decides
which providers a set of tools needs; this module applies that decision to a seated
catalogue: a provider takes the seat of a filler, and one of its own past the cap when
no seated tool may leave (ADR-183 amendment 2026-12-24). The cap filters by relevance,
and a source has none of its own: it is what makes a relevant tool usable. Dropped for
want of a seat, the listing of a person's documents left a real plan a transcription
nothing could feed, behind eight tools scored 0.010 or under.

Both strategies close their catalogue here (native semantics lot 6): the panic
catalogue applied no closure until then, and four unscored panic menus of the lot 6
corpus offered a mail writer without the reader of its message id.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from src.domains.agents.services.catalogue.closure import (
    catalogue_source_gaps,
    resolve_closure_additions,
)
from src.infrastructure.observability.logging import get_logger

if TYPE_CHECKING:
    from src.domains.agents.registry.catalogue import ToolManifest
    from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService

logger = get_logger(__name__)


def close_catalogue(
    service: SmartCatalogueService,
    filtered_tools: list[dict[str, Any]],
    all_manifests: Sequence[ToolManifest],
    domains: Sequence[str],
    tool_scores: Mapping[str, float],
    protected: set[str],
    *,
    max_tools: int,
) -> list[dict[str, Any]]:
    """Add the providers a valid plan needs, each in a filler's seat when one may leave.

    The menu grows past the cap only by the providers no seated tool could make room
    for, so by the closure's own additions at most; the excess is logged.

    Args:
        service: The catalogue service (placement and rendering of a manifest).
        filtered_tools: Tool dicts the strategy seated (mutated).
        all_manifests: Every manifest available for this request.
        domains: The catalogue's domains, which decide where a provider may come from.
        tool_scores: The router's scores per tool name; empty for an unscored turn.
        protected: Tools the strategy itself protects from eviction.
        max_tools: The cap the seats were taken under.

    Returns:
        The catalogue, holding every provider the closure resolved.
    """
    by_name = {manifest.name: manifest for manifest in all_manifests}
    kept = [by_name[tool["name"]] for tool in filtered_tools if tool["name"] in by_name]
    candidates = [
        manifest
        for manifest in all_manifests
        if service.placement_domain(manifest, domains) is not None
    ]
    try:
        result = resolve_closure_additions(kept, candidates, tool_scores)
    except Exception as exc:
        # Fail-safe: an incomplete manifest must degrade the catalogue, never fail
        # the whole request.
        logger.warning(
            "catalogue_closure_failed",
            error=str(exc),
            error_type=type(exc).__name__,
            domains=list(domains),
        )
        return filtered_tools
    if not result:
        return _annotate_source_gaps(filtered_tools, by_name, candidates)

    untouchable = protected | result.consumers | set(result.additions)
    # Placement domain, not home domain: eviction reasons about which bucket a
    # tool actually occupies in THIS catalogue, and a cross-domain tool sits in
    # the bucket that made it reachable (ADR-191). Keying on the home domain
    # would count it as the sole tenant of an absent bucket and make it wrongly
    # un-evictable.
    domain_of = _placement_index(service, all_manifests, domains)
    for name in result.additions:
        if len(filtered_tools) >= max_tools:
            _evict_lowest(filtered_tools, untouchable, tool_scores, domain_of)
        filtered_tools.append(service._manifest_to_dict(by_name[name]))

    logger.info(
        "catalogue_closure_applied",
        added=list(result.additions),
        over_cap=max(0, len(filtered_tools) - max_tools),
        required_by=sorted(result.consumers),
        domains=list(domains),
    )
    return _annotate_source_gaps(filtered_tools, by_name, candidates)


def _annotate_source_gaps(
    tools: list[dict[str, Any]],
    by_name: Mapping[str, ToolManifest],
    candidates: Sequence[ToolManifest],
) -> list[dict[str, Any]]:
    """Expose unavailable source paths, cycles included."""
    kept = [
        by_name[name]
        for tool in tools
        if isinstance(name := tool.get("name"), str) and name in by_name
    ]
    gaps = catalogue_source_gaps(kept, candidates)
    for tool in tools:
        if missing := gaps.get(str(tool["name"])):
            tool["semantic_source_gaps"] = sorted(missing)
        else:
            tool.pop("semantic_source_gaps", None)
    if gaps:
        # A type-level fact the planner is told on the tool itself (``semantic_source_gaps``):
        # no OFFERED tool produces that input, which the person usually states in words — an
        # address, a page, a name. A normal state of a turn, never an operator's warning.
        logger.info(
            "catalogue_source_gaps",
            unresolved={name: sorted(types) for name, types in gaps.items()},
        )
    return tools


def _placement_index(
    service: SmartCatalogueService, manifests: Sequence[ToolManifest], domains: Sequence[str]
) -> dict[str, str]:
    """Tool name -> the bucket it occupies in THIS catalogue ("" when none).

    Args:
        service: The catalogue service (its placement rule, ADR-191).
        manifests: Every manifest available for this request.
        domains: The catalogue's domains, which define the buckets.

    Returns:
        Mapping usable by the occupancy count in :func:`_evict_lowest`.
    """
    return {
        manifest.name: service.placement_domain(manifest, domains) or "" for manifest in manifests
    }


def _evict_lowest(
    filtered_tools: list[dict[str, Any]],
    untouchable: set[str],
    tool_scores: Mapping[str, float],
    domain_of: Mapping[str, str],
) -> None:
    """Free one seat by dropping the lowest-scoring expendable tool, if there is one.

    The sole representative of a domain is never expendable: evicting it would
    silently break the cross-domain coverage the seats exist to guarantee,
    trading one broken invariant for another. Among equal scores (an unscored
    turn) the name decides, so the choice is reproducible.

    Args:
        filtered_tools: Catalogue being built, left as it is when no tool may leave.
        untouchable: Tools that may never be evicted.
        tool_scores: Semantic scores per tool name.
        domain_of: Tool name -> the bucket it occupies.
    """
    occupancy: dict[str, int] = {}
    for tool in filtered_tools:
        domain = domain_of.get(tool["name"], "")
        occupancy[domain] = occupancy.get(domain, 0) + 1

    expendable = [
        tool
        for tool in filtered_tools
        if tool["name"] not in untouchable and occupancy.get(domain_of.get(tool["name"], ""), 0) > 1
    ]
    if expendable:
        filtered_tools.remove(
            min(expendable, key=lambda tool: (tool_scores.get(tool["name"], 0.0), tool["name"]))
        )


__all__ = ["close_catalogue"]
