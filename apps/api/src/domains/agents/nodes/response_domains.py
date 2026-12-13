"""The turn's result domains, as the response node counts them.

Extracted unchanged from ``response_node`` (2026-12-12, the file-size ratchet): the domains
come from the current turn's registry, they feed the domain-detection and multi-domain
composition counters, and the node logs them.
"""

from __future__ import annotations

from contextlib import suppress
from typing import Any

from src.core.i18n_api_messages import NO_EXTERNAL_AGENT_MESSAGES
from src.domains.agents.utils.turn_type import is_conversational_turn, is_reference_turn
from src.domains.agents.utils.type_domain_mapping import get_result_key_from_type
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


def result_domains_of(data_registry: dict[str, Any] | None) -> set[str]:
    """The result keys a registry holds, an unknown type counted as « other ».

    Args:
        data_registry: Registry dict with items (id → RegistryItem, or its dict).

    Returns:
        The result keys found (e.g. ``{"contacts"}``, ``{"contacts", "emails"}``).
    """
    if not data_registry:
        return set()
    domains = set()
    for item in data_registry.values():
        # Both dicts and Pydantic RegistryItem objects.
        if hasattr(item, "type"):
            item_type = item.type.value if hasattr(item.type, "value") else str(item.type)
        else:
            item_type = item.get("type", "")
        domains.add(get_result_key_from_type(item_type) or "other")
    return domains


def detect_response_result_domains(
    *,
    turn_type: Any,
    agent_results_summary: str,
    current_turn_registry: dict[str, Any] | None,
    agent_results_raw: dict[str, Any],
    run_id: str,
) -> set[str]:
    """Detect the current turn's result domains, and count and log mono/multi-domain turns.

    Args:
        turn_type: The turn's type from context resolution (lowercase constants or the
            UPPERCASE composite values QueryIntelligence emits).
        agent_results_summary: The agents' results summary, empty on a conversational turn.
        current_turn_registry: The filtered current-turn registry.
        agent_results_raw: The raw agent results, whose keys are logged.
        run_id: The run, for the log.

    Returns:
        The turn's result domains.
    """
    is_reference = is_reference_turn(turn_type)
    is_conversational = (
        is_conversational_turn(turn_type)
        or (agent_results_summary in NO_EXTERNAL_AGENT_MESSAGES and not is_reference)
        or (not agent_results_summary.strip() and not is_reference)
    )
    # BugFix 2025-12-19: the current turn's (filtered) registry, never the full one.
    result_domains = result_domains_of(current_turn_registry)
    is_mono_domain = len(result_domains) == 1 and "other" not in result_domains
    # Prometheus: domain detection + multi-domain composition (dashboard 15); a metrics
    # failure never breaks the turn.
    with suppress(Exception):
        from src.infrastructure.observability.metrics_agents import (
            domain_detection_total,
            multi_domain_composition_total,
        )

        for domain in result_domains:
            domain_detection_total.labels(
                domain=domain, detected=str(not is_mono_domain).lower()
            ).inc()
        if len(result_domains) >= 2:
            multi_domain_composition_total.labels(
                composition_mode="sequential",
                domain_count=str(len(result_domains)),
            ).inc()
    logger.info(
        "response_node_domain_detection",
        run_id=run_id,
        agent_results_summary_length=len(agent_results_summary),
        is_conversational_turn=is_conversational,
        result_domains=list(result_domains),
        is_mono_domain=is_mono_domain,
        agent_results_keys=list(agent_results_raw.keys()),
    )
    return result_domains
