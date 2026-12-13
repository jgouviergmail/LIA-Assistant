"""Steps whose tools share an exclusive scope never run in the same wave.

A manifest's ``exclusive_scope`` names a resource two calls cannot share at once — the
conversation's browser session, whose one page two browser tasks would drive in turn and
both lose (measured 2026-12-06: ``net::ERR_ABORTED`` and « frame was detached » for both
tasks of one wave). The ReAct loop already ran such a tool alone. A pipeline wave now keeps
ONE step per scope; the others stay ready and run in the next wave, once it is done. Every
step without a scope, and steps of different scopes, still run side by side.

Deferring a step, rather than holding it on a lock inside the wave, starts its wall-clock
bound only when it runs.
"""

from __future__ import annotations

from src.domains.agents.orchestration.plan_schemas import ExecutionStep, StepType
from src.domains.agents.registry.manifest_resolution import resolve_tool_manifest_named


def exclusive_scope_of(step: ExecutionStep) -> str | None:
    """The exclusive scope a step's tool declares, if any.

    Args:
        step: A plan step.

    Returns:
        The scope's name, or None for a step that may run beside any other.
    """
    if step.step_type != StepType.TOOL or not step.tool_name:
        return None
    manifest, _ = resolve_tool_manifest_named(step.tool_name)
    return manifest.exclusive_scope if manifest is not None else None


def one_per_scope(wave: set[str], steps_by_id: dict[str, ExecutionStep]) -> set[str]:
    """The steps of a wave that may run together: one per exclusive scope, the rest as is.

    Args:
        wave: The ready steps' ids.
        steps_by_id: Every step of the plan, by id.

    Returns:
        The wave to run now; a deferred step is still ready for the next one. Of two steps
        sharing a scope, the first in id order runs first, as waves run in id order.
    """
    taken: set[str] = set()
    kept: set[str] = set()
    for step_id in sorted(wave):
        scope = exclusive_scope_of(steps_by_id[step_id])
        if scope is not None:
            if scope in taken:
                continue
            taken.add(scope)
        kept.add(step_id)
    return kept


__all__ = ["exclusive_scope_of", "one_per_scope"]
