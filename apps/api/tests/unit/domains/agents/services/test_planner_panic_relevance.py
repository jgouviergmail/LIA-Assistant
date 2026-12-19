"""The panic retry seats its expanded catalogue by the turn's own relevance.

ADR-293 amendment 2026-11-15: the panic strategy orders each domain's tools by the router's
scores under the panic cap. Native semantics lot 6 found the retry never handed it those
scores: ``_retry_with_panic_mode`` asked for the panic catalogue without the turn's
``tool_selection_result``, so every production panic was seated as if nobody had scored the
turn. The retry now receives the scores the first attempt was filtered with.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.runnables import RunnableConfig

from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan
from src.domains.agents.services.planner.planning_result import PlanningResult
from src.domains.agents.services.smart_catalogue_service import FilteredCatalogue
from src.domains.agents.services.smart_planner_service import SmartPlannerService

pytestmark = pytest.mark.unit


def _intelligence() -> QueryIntelligence:
    return QueryIntelligence(
        original_query="Send the agenda to Paul",
        english_query="Send the agenda to Paul",
        immediate_intent="send",
        immediate_confidence=1.0,
        user_goal=UserGoal.TAKE_ACTION,
        goal_reasoning="Panic relevance oracle",
        domains=["email", "contact"],
    )


class _FailingStrategy:
    """An LLM strategy whose first plan fails, so the planner reaches its panic retry."""

    requires_catalogue = True

    async def can_handle(
        self, intelligence: QueryIntelligence, catalogue: FilteredCatalogue | None = None
    ) -> bool:
        return True

    async def plan(
        self,
        intelligence: QueryIntelligence,
        config: RunnableConfig,
        catalogue: FilteredCatalogue | None = None,
        validation_feedback: str | None = None,
        clarification_response: str | None = None,
        clarification_field: str | None = None,
        existing_plan: ExecutionPlan | None = None,
        journal_context: str = "",
    ) -> PlanningResult:
        return PlanningResult(plan=None, success=False, error="no runnable plan")


async def test_the_panic_catalogue_is_seated_by_the_turn_s_scores() -> None:
    selection = {"all_scores": {"send_email_tool": 0.91, "get_contacts_tool": 0.42}}
    service = SmartPlannerService.__new__(SmartPlannerService)
    service.catalogue_service = MagicMock()
    service.strategies = [_FailingStrategy()]
    service._plan_with_catalogue = AsyncMock(  # type: ignore[method-assign]
        return_value=PlanningResult(plan=None, success=False, error="still none")
    )
    with patch(
        "src.domains.agents.services.planner.jev_consultation.try_consultation_plan",
        AsyncMock(return_value=(None, None)),
    ):
        await service.plan(_intelligence(), {}, tool_selection_result=selection)

    panic_calls = [
        call
        for call in service.catalogue_service.filter_for_intelligence.call_args_list
        if call.kwargs.get("panic_mode")
    ]
    assert len(panic_calls) == 1
    assert panic_calls[0].kwargs.get("tool_selection_result") is selection
