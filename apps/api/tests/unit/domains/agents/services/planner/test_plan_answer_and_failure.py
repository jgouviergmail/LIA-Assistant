"""What the planner does with its model's answer, and with a call that brought none back.

A failed planning is tried once more with a wider catalogue (« panic mode »): another request,
which may follow an answer nobody can use, never a call that may already have run. The
strategies handed every failure over as a text, so a plan lost once it was sent was bought a
second time, past the owner's rule (ADR-221 amendment 2026-10-28, extended 2026-12-22).

The real service and the real strategies, on a model that answers what each test gives it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage

from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
from src.domains.agents.services.planner.planning_result import PlanningResult
from src.domains.agents.services.planner.strategies.multi_domain import MultiDomainStrategy
from src.domains.agents.services.planner.strategies.single_domain import SingleDomainStrategy
from src.domains.agents.services.smart_catalogue_service import (
    CatalogueMetrics,
    FilteredCatalogue,
)
from src.domains.agents.services.smart_planner_service import SmartPlannerService
from tests.helpers.model_answers import cut, declined, in_blocks, wordless

pytestmark = pytest.mark.unit

_PLAN = (
    '{"steps": [{"id": "step_1", "agent_name": "contact_agent",'
    ' "tool_name": "get_contacts_tool", "parameters": {"query": "Paul"}}]}'
)
_REQUEST = httpx.Request("POST", "https://provider.test/v1/chat")
#: One domain and several: each has its strategy, then its own function in the retry.
_SCOPES = pytest.mark.parametrize("domains", [["contact"], ["contact", "event"]], ids=len)


class _Model:
    """The planner's model: each request takes the next of what it was given."""

    max_retries = 2  # the client owns its retries: what it raises, it has given up on

    def __init__(self, *outcomes: AIMessage | Exception) -> None:
        self._outcomes = list(outcomes)
        self.asked = 0

    def _next(self) -> AIMessage:
        self.asked += 1
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def ainvoke(self, _messages: Any, **_kw: Any) -> AIMessage:
        return self._next()

    async def astream_events(self, _messages: Any, **_kw: Any) -> AsyncIterator[dict[str, Any]]:
        reply = self._next()
        yield {"event": "on_chat_model_end", "data": {"output": reply}, "parent_ids": []}


class _Catalogue:
    """One tool, no registry; the wider catalogue is asked for by the same door."""

    def reset_panic_mode(self) -> None:
        return None

    def filter_for_intelligence(self, *_args: Any, **_kw: Any) -> FilteredCatalogue:
        return FilteredCatalogue(
            tools=[{"name": "get_contacts_tool", "description": "Finds a contact."}],
            tool_count=1,
            token_estimate=50,
            domains_included=["contact"],
            categories_included=[],
        )

    def get_metrics(self) -> CatalogueMetrics:
        return CatalogueMetrics()


@pytest.fixture(autouse=True)
def _prompt_of_one_line() -> Iterator[None]:
    """The prompt's own sections are another bench's subject; no store is read for them."""
    nothing = AsyncMock(return_value="")
    with (
        patch(
            "src.domains.agents.services.planner.jev_consultation.try_consultation_plan",
            AsyncMock(return_value=(None, None)),
        ),
        patch.object(SmartPlannerService, "_build_prompt", nothing),
        patch.object(SmartPlannerService, "_build_multi_domain_prompt", nothing),
    ):
        yield


async def _planned(model: _Model, domains: list[str]) -> PlanningResult:
    service = SmartPlannerService()
    service.catalogue_service = _Catalogue()  # type: ignore[assignment]
    service.strategies = [SingleDomainStrategy(service), MultiDomainStrategy(service)]
    intelligence = QueryIntelligence(
        original_query="Find Paul",
        english_query="Find Paul",
        immediate_intent="search",
        immediate_confidence=0.9,
        user_goal=UserGoal.FIND_INFORMATION,
        goal_reasoning="test",
        domains=domains,
        primary_domain=domains[0],
    )
    with patch("src.infrastructure.llm.get_llm", return_value=model):
        return await service.plan(intelligence, {"configurable": {}})


def _tools(result: PlanningResult) -> list[str | None]:
    return [step.tool_name for step in result.plan.steps] if result.plan else []


def _status(code: int) -> Exception:
    response = httpx.Response(code, request=_REQUEST, json={"error": {"code": code}})
    return openai.APIStatusError(f"HTTP {code}", response=response, body=None)


def _lost_once_sent() -> Exception:
    error = openai.APITimeoutError(request=_REQUEST)
    error.__cause__ = httpx.ReadTimeout("slow", request=_REQUEST)
    return error


@_SCOPES
@pytest.mark.parametrize(
    "reply", [in_blocks(_PLAN), cut(_PLAN)], ids=["finished", "whole-at-the-edge-of-its-budget"]
)
async def test_a_whole_plan_is_the_plan(reply: AIMessage, domains: list[str]) -> None:
    model = _Model(reply)

    result = await _planned(model, domains)

    assert (result.success, _tools(result), model.asked) == (True, ["get_contacts_tool"], 1)


@_SCOPES
@pytest.mark.parametrize(
    "reply",
    [declined(_PLAN), cut(_PLAN[:-3]), wordless(), in_blocks("I would look Paul up.")],
    ids=["declined", "cut", "wordless", "prose"],
)
async def test_what_is_no_plan_is_never_run_by_either_attempt(
    reply: AIMessage, domains: list[str]
) -> None:
    """A plan its provider declined parsed like any other, and its steps ran (ADR-285
    amendment 2026-12-22)."""
    model = _Model(reply, reply)

    result = await _planned(model, domains)

    assert (result.success, result.plan, model.asked) == (False, None, 2)


@_SCOPES
@pytest.mark.parametrize(
    "first",
    [cut(_PLAN[:-3]), in_blocks("I would look Paul up."), _status(400)],
    ids=["cut", "prose", "request-refused"],
)
async def test_the_wider_catalogue_follows_what_is_known_to_have_failed(
    first: AIMessage | Exception, domains: list[str]
) -> None:
    """Measured on 2026-12-06: a plan that ran away to its 100,000-token limit was planned in
    two seconds by this second request."""
    model = _Model(first, in_blocks(_PLAN))

    result = await _planned(model, domains)

    assert (_tools(result), result.used_panic_mode, model.asked) == (["get_contacts_tool"], True, 2)


@_SCOPES
@pytest.mark.parametrize(
    "failure",
    [_lost_once_sent(), _status(429), _status(503)],
    ids=["lost-once-sent", "rate-limited", "server-error"],
)
async def test_a_plan_that_may_have_been_generated_is_never_asked_for_again(
    failure: Exception, domains: list[str]
) -> None:
    """Nor is one its client already sent again as often as it may (Q3 (a))."""
    model = _Model(failure, in_blocks(_PLAN))

    result = await _planned(model, domains)

    assert (result.success, result.plan, model.asked) == (False, None, 1)


@pytest.mark.parametrize(
    ("success", "may_widen", "expected"),
    [(False, True, True), (False, False, False), (True, True, False), (True, False, False)],
    ids=["known-failure", "unknown-outcome", "a-plan", "a-plan-flagged"],
)
def test_only_a_failure_whose_outcome_is_known_calls_for_the_wider_catalogue(
    success: bool, may_widen: bool, expected: bool
) -> None:
    """The planner asks one question of a result: a plan never widens, whatever its flag says."""
    result = PlanningResult(plan=None, success=success, may_widen=may_widen)

    assert result.calls_for_widening is expected
