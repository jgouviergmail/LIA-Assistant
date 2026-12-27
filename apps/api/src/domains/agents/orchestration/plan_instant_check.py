"""A plan's instants that must be ahead and have passed, found BEFORE execution (ADR-346).

A reminder's tool refuses an instant that has passed (``date_contract.require_ahead``), and
in the pipeline a refused step is a lost answer, met after the person approved it. The planner
writes such an instant when the request names another year for something else (« remind me
tomorrow at 9 to reread the minutes of 12 March 2025 »). A plan-caused failure is caught before
execution instead: the semantic validator reads this module, and the planner is run again with
the instant and the person's present. Which instant they meant is not the code's to guess, so
nothing is repaired; a second plan that still fires in the past meets the tool's refusal.

The rule reads a MEANING, never a tool's or a parameter's name. An instant only execution
knows (a reference, ``$item``) or nobody can read is the tool's to answer.
"""

from collections.abc import Mapping
from datetime import datetime
from typing import Final
from zoneinfo import ZoneInfo

from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.core.date_contract import PastMomentError, require_ahead
from src.core.time_utils import now_in_timezone, resolve_zone
from src.domains.agents.context.runtime_context import runtime_timezone
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan
from src.domains.agents.orchestration.validation_models import (
    CriticalityLevel,
    SemanticIssueType,
    SemanticValidationResult,
    programmatic_rejection,
)
from src.domains.agents.semantic.argument_values import semantic_argument_values
from src.domains.agents.semantic.core_types import TRIGGER_DATETIME
from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

#: What a parameter declares (``semantic_type``) when something fires at its instant.
FIRES_AT: Final = TRIGGER_DATETIME.name


def _refusal(written: object, zone: ZoneInfo) -> str | None:
    """Why an instant cannot fire, or None: it is ahead, or no plan can judge it.

    Read as its tool reads it (``normalize_user_datetime``): the hour written is the person's,
    whatever offset goes with it.
    """
    try:
        require_ahead(datetime.fromisoformat(str(written)).replace(tzinfo=zone), zone.key)
    except PastMomentError as passed:
        return str(passed)
    except ValueError:
        return None
    return None


def passed_instants(plan: ExecutionPlan, user_timezone: str) -> tuple[str, ...]:
    """Every instant ``plan`` wrote for something to fire at, already passed.

    Args:
        plan: The plan as the planner wrote it, before any interpolation.
        user_timezone: The person's IANA timezone.

    Returns:
        One finding per instant, in plan order: its step and path, the instant and the present.
    """
    zone = resolve_zone(user_timezone)
    findings = []
    for step in plan.steps:
        consumer = available_manifest(step.tool_name) if step.tool_name else None
        if consumer is None:
            continue
        for argument in semantic_argument_values(consumer, step.parameters):
            if argument.parameter.semantic_type == FIRES_AT:
                refusal = _refusal(argument.value, zone)
                if refusal is not None:
                    findings.append(f"{step.step_id}.{argument.path}: {refusal}")
    return tuple(findings)


def passed_instant_rejection(
    plan: ExecutionPlan, lines: Mapping[str, str], started_at: float
) -> SemanticValidationResult | None:
    """The deterministic verdict on a plan that fires in the past.

    Args:
        plan: The plan to check.
        lines: The semantic validator's verdict lines (``semantic_validator_lines``).
        started_at: ``time.time()`` at validation entry.

    Returns:
        A rejection routed to auto-replan, or None when every instant is ahead.
    """
    user_timezone = runtime_timezone(DEFAULT_USER_DISPLAY_TIMEZONE)
    findings = passed_instants(plan, user_timezone)
    if not findings:
        return None
    logger.warning(
        "semantic_validation_passed_instant",
        instant_count=len(findings),
        step_count=len(plan.steps),
    )
    return programmatic_rejection(
        SemanticIssueType.WRONG_PARAMETERS,
        lines["passed_instant_description"].format(findings="; ".join(findings)),
        lines["passed_instant_fix"].format(year=now_in_timezone(user_timezone).year),
        CriticalityLevel.HIGH,
        started_at,
    )
