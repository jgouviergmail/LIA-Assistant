"""
Planning Result - Shared dataclass for planning strategies.

This module contains the PlanningResult dataclass used by all planning strategies
to return plan generation results with metadata.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.domains.agents.orchestration.plan_schemas import ExecutionPlan
    from src.domains.agents.services.smart_catalogue_service import FilteredCatalogue


@dataclass
class PlanningResult:
    """
    Result of smart planning.

    Attributes:
        plan: Generated execution plan (None if planning failed)
        success: Whether planning succeeded
        error: Error message if planning failed
        tokens_used: Estimated tokens used in planning
        tokens_saved: Estimated tokens saved vs full catalogue
        used_template: Whether template-based planning was used
        used_panic_mode: Whether panic mode (expanded catalogue) was used
        used_generative: Whether generative multi-domain planning was used
        filtered_catalogue: Filtered catalogue used (for debug panel)
        may_widen: Whether a failed planning may be tried once more with the wider catalogue;
            never after a call the provider may have run (``plan_answer.failed_planning``)
    """

    plan: ExecutionPlan | None
    success: bool
    error: str | None = None
    tokens_used: int = 0
    tokens_saved: int = 0  # Compared to full catalogue
    used_template: bool = False
    used_panic_mode: bool = False
    used_generative: bool = False
    filtered_catalogue: FilteredCatalogue | None = None  # For debug panel
    may_widen: bool = True

    @property
    def calls_for_widening(self) -> bool:
        """Whether this is a failure the wider catalogue may be tried on.

        The one question the planner asks before its second attempt: a plan
        never widens, and neither does a failure whose call may have run.
        """
        return not self.success and self.may_widen


__all__ = [
    "PlanningResult",
]
