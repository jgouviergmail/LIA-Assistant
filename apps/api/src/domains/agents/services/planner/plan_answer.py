"""What the planner's model answered, and what may follow a call that brought nothing back.

The planner's model is asked in four places: the strategy of each scope, one domain or several,
and the service's own function for the same scope, which plans once more with the wider
catalogue. They read its answer and close its failures here, so that a rule holds in the four.

The second planning is ANOTHER request (ADR-221 amendment 2026-10-28): it may follow an answer
nobody could use, which is a known outcome, and never a call that may have run, nor one its
client already sent again as often as it may. The strategies said every failure in the same
words, and the service, which could not tell them apart, asked again after each of them until
2026-12-22.
"""

from __future__ import annotations

from typing import Any

from src.domains.agents.services.planner.planning_result import PlanningResult
from src.domains.agents.utils.json_parser import JSONParseResult, extract_json_from_llm_response
from src.infrastructure.llm.answer_text import parsable_text
from src.infrastructure.llm.client_retries import may_send_in_another_form


def read_plan(response: Any) -> JSONParseResult:
    """The plan the model wrote as a JSON, with its steps.

    Args:
        response: The raw ``AIMessage`` of the planner's model.

    Returns:
        The parsed object, or why there is none: a plan its provider declined is not read,
        however well it parses, and a cut one parses only if it was whole.
    """
    return extract_json_from_llm_response(
        response_text=parsable_text(response).strip(),
        expected_type=dict,
        required_fields=["steps"],
    )


def failed_planning(llm: Any, failure: Exception, error: str) -> PlanningResult:
    """A planning that ended on an exception, and whether the wider catalogue may be tried.

    Args:
        llm: The planner's model.
        failure: What the call raised, or what building the plan from its answer did.
        error: The failure as the planner says it.

    Returns:
        A failed result; its ``may_widen`` is False when the provider may already have
        generated the plan, or its client has no relaunch left.
    """
    return PlanningResult(
        plan=None,
        success=False,
        error=error,
        may_widen=may_send_in_another_form(llm, failure),
    )


__all__ = ["failed_planning", "read_plan"]
