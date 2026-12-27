"""What a step whose input did not resolve says: its log line, its words and its code.

Three causes, told apart (ADR-303: a failure is said, never guessed):

- the producer the step reads FAILED (``StepDependencyError``): its own failure is passed on as
  ``DEPENDENCY_ERROR``, at INFO, since it was logged where it happened;
- the producer found NOTHING to pick (``ReferenceTargetAbsent``): the data's answer, ``NOT_FOUND``,
  at INFO. Production, 2026-12-26: a search that found no file, read by ``files[0]``, was logged
  at ERROR as a defect of the plan;
- the reference does not fit the result (a field no producer writes, a path its shape refuses):
  a defect of the plan, ``INVALID_INPUT``, at ERROR.

The words are technical English for the response model (ADR-256); neither the reference's text
nor a value of the plan reaches a log line (ADR-317).
"""

from __future__ import annotations

import structlog

from src.domains.agents.orchestration.condition_evaluator import (
    ReferenceTargetAbsent,
    StepDependencyError,
)
from src.domains.agents.tools.common import ToolErrorCode

logger = structlog.get_logger(__name__)

#: What the response model reads of the step (technical English, ADR-256).
_NOTHING_FOUND = "The step this one reads returned no item to pick: nothing was found."
_UNRESOLVED = "Failed to resolve the selected input reference. Read the source before retrying."


def unresolved_input(
    step_id: str, tool_name: str | None, argument_count: int, error: Exception
) -> tuple[str, ToolErrorCode]:
    """Log why a step's input did not resolve, and return what the step's result says.

    Args:
        step_id: The step whose input did not resolve.
        tool_name: The tool the step would have called.
        argument_count: How many arguments the step declares.
        error: What stopped the resolution.

    Returns:
        The words of the step's failure, and its error code.
    """
    if isinstance(error, StepDependencyError):
        logger.info(
            "step_dependency_failed",
            step_id=step_id,
            tool=tool_name,
            dependency_step_id=error.step_id,
            error_code=error.error_code,
        )
        return str(error), ToolErrorCode.DEPENDENCY_ERROR
    if isinstance(error, ReferenceTargetAbsent):
        logger.info(
            "reference_target_absent",
            step_id=step_id,
            tool=tool_name,
            error_code=ToolErrorCode.NOT_FOUND.value,
        )
        return _NOTHING_FOUND, ToolErrorCode.NOT_FOUND
    logger.error(
        "reference_resolution_failed",
        step_id=step_id,
        tool=tool_name,
        argument_count=argument_count,
        error_type=type(error).__name__,
        error_code=ToolErrorCode.INVALID_INPUT.value,
    )
    return _UNRESOLVED, ToolErrorCode.INVALID_INPUT


__all__ = ["unresolved_input"]
