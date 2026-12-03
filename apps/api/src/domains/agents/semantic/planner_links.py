"""What a Pipeline planner is told of its tools' links, and of an existing plan's sources.

The dependency section names only the tools of the catalogue the planner receives (plan
lot 6, review 2026-11-25 §9): a tool cited there but absent from the menu invites a step
the plan cannot hold. ReAct already writes it from the tools it binds.
"""

from __future__ import annotations

import json
from collections.abc import Collection
from typing import TYPE_CHECKING

from src.core.config import get_settings
from src.core.context import get_request_tool_manifests
from src.domains.agents.semantic.expansion_service import (
    generate_linking_hints_for_plan,
    generate_semantic_dependencies_for_prompt,
)

if TYPE_CHECKING:
    from src.domains.agents.orchestration.plan_schemas import ExecutionPlan


def dependencies_with_plan_sources(section: str, plan: ExecutionPlan | None) -> str:
    """Append available, shape-compatible references without changing user values."""
    if plan is None or not get_settings().semantic_linking_enabled:
        return section
    hints = generate_linking_hints_for_plan(
        [
            {
                "step_id": step.step_id,
                "tool_name": step.tool_name or "",
                "parameters": step.parameters,
            }
            for step in plan.steps
        ],
        max_suggestions_per_param=get_settings().semantic_linking_max_suggestions,
    )
    if not hints:
        return section
    return "\n".join(
        part for part in (section, json.dumps({"plan_parameter_sources": hints})) if part
    )


def catalogue_dependencies(
    domains: list[str],
    offered_names: Collection[str],
    *,
    wanted: bool,
    existing_plan: ExecutionPlan | None,
) -> str:
    """The dependency section of a Pipeline prompt, scoped to the planner's own catalogue.

    Args:
        domains: The turn's domains, as the analyzer detected them.
        offered_names: The tools of the catalogue this planner call receives, its
            revisions included: a section is never wider than its menu.
        wanted: Whether the turn needs the section (multi-domain or mutation).
        existing_plan: The plan a revision starts from, whose own sources are appended.

    Returns:
        The section, possibly empty, followed by the plan's parameter sources.
    """
    section = ""
    if wanted:
        menu = [m for m in get_request_tool_manifests() if m.name in offered_names]
        section = generate_semantic_dependencies_for_prompt(domains, manifests=menu)
    return dependencies_with_plan_sources(section, existing_plan)
