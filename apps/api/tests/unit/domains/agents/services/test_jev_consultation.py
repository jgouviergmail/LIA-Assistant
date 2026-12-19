"""A native choice selects only an authorized fixed read plan; it invents no parameters."""

import importlib
from collections.abc import Iterator
from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.core.time_utils import now_utc
from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.services.planner.planning_result import PlanningResult
from src.domains.agents.services.smart_catalogue_service import FilteredCatalogue
from src.domains.llm_config import jev_statistics_sink as sink_module
from src.domains.llm_config.jev_fallback_agreement import UnappliedAnswer
from src.domains.llm_config.jev_gates import gate_defaults
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_statistics_sink import JevStatisticsSink
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import ChoiceAnswer, NoulAnswer

pytestmark = pytest.mark.unit

PATH = JevUsage.CONSULTATION_PATH


@pytest.fixture
def sink() -> Iterator[JevStatisticsSink]:
    fresh = JevStatisticsSink()
    with patch.object(sink_module, "_SINK", fresh):
        yield fresh


def planned(*tools: str | None, success: bool = True) -> PlanningResult:
    """What the planner answered: one step per tool named, in order."""
    plan = SimpleNamespace(steps=[SimpleNamespace(tool_name=tool) for tool in tools])
    return PlanningResult(plan=plan, success=success)  # type: ignore[arg-type]


def intelligence() -> QueryIntelligence:
    return QueryIntelligence(
        original_query="Mes emails non lus",
        english_query="My unread emails",
        immediate_intent="search",
        immediate_confidence=0.99,
        user_goal=UserGoal.FIND_INFORMATION,
        goal_reasoning="Read",
        domains=["email"],
        primary_domain="email",
        confidence=0.99,
    )


def attempt(key: str, confidence: float = 0.999, steering: float | None = 0.02) -> DecisionAttempt:
    """The provider's two answers: the listing chosen, and whether the request steers it.

    ``steering=None`` is an answer that came back without its second key.
    """
    answer = ChoiceAnswer(
        type="choice",
        choice=key,
        confidence=confidence,
        probabilities={key: 0.999, "other": 0.001},
    )
    return DecisionAttempt(
        outcome="success",
        answer=answer,
        answers={"selection": answer},
        nouls={} if steering is None else {"steering": NoulAnswer(type="noul", noul=steering)},
    )


async def invoke(module, qi, verdict, **kwargs):
    """The plan the native path serves, and the request it sent."""
    result, _, native = await invoke_with_unapplied(module, qi, verdict, **kwargs)
    return result, native


async def invoke_with_unapplied(module, qi, verdict, *, allowed=True, policy=None):
    catalogue = FilteredCatalogue(
        [{"name": "get_emails_tool"}] if allowed else [], int(allowed), 100, ["email"], ["search"]
    )
    manifests = [
        SimpleNamespace(
            name="get_emails_tool",
            agent="email_agent",
            mutation_policy=policy,
            execution_modes={"pipeline"},
            permissions=SimpleNamespace(hitl_required=False),
            tool_category="search",
        )
    ]
    with (
        patch.object(
            module,
            "runtime_context_if_running",
            return_value=LiaRuntimeContext(user_id=uuid4(), thread_id="t", conversation_id="t"),
        ),
        patch.object(module, "get_request_tool_manifests", return_value=manifests),
        patch.object(module, "choose_many_with_jev", AsyncMock(return_value=verdict)) as native,
    ):
        result, unapplied = await module.try_consultation_plan(
            qi, {}, catalogue, journal_context="Full journal context"
        )
    return result, unapplied, native


async def test_known_unread_plan_keeps_parameters_and_entire_query_context() -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    result, native = await invoke(module, intelligence(), attempt("email_unread"))
    assert result is not None and result.plan is not None
    assert [(step.tool_name, step.parameters) for step in result.plan.steps] == [
        ("get_emails_tool", {"query": "is:unread"})
    ]
    assert not result.plan.metadata.get("skip_semantic_validation")
    sent = native.call_args.kwargs["state"]
    assert sent["intelligence"]["english_query"] == "My unread emails"
    assert sent["intelligence"]["original_query"] == "Mes emails non lus"
    assert sent["journal_context"] == "Full journal context"
    assert result.tokens_saved == 0  # no fabricated savings


@pytest.mark.parametrize(
    "change",
    [
        {"is_mutation_intent": True},
        {"domains": ["email", "contact"]},
        {"has_temporal_reference": True},
        {"for_each_detected": True},
        {"has_cardinality_risk": True},
        {"detected_skill_name": "special"},
        {"turn_type": "REFERENCE_ACTION"},
        {"english_query": ""},
    ],
)
async def test_complex_queries_remain_with_existing_planner(change) -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    result, native = await invoke(
        module, replace(intelligence(), **change), attempt("email_unread")
    )
    assert result is None
    native.assert_not_awaited()


@pytest.mark.parametrize(
    "verdict",
    [
        attempt("other"),
        attempt("invented"),
        attempt("email_unread", 0.9),
        DecisionAttempt(outcome="timeout"),
        DecisionAttempt(outcome="disabled"),
    ],
)
async def test_uncertain_or_unavailable_decision_does_not_produce_a_plan(verdict) -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    result, _ = await invoke(module, intelligence(), verdict)
    assert result is None


@pytest.mark.parametrize(
    ("verdict", "kept"),
    [
        # Refused by the confidence, or by the second key alone: the planner decides.
        (attempt("email_unread", 0.9), 0.9),
        (attempt("email_unread", steering=0.56), 0.999),
        # Served: nothing else decided. An abstention, an invented key and a failure name
        # no listing to compare.
        (attempt("email_unread"), None),
        (attempt("other"), None),
        (attempt("invented"), None),
        (DecisionAttempt(outcome="timeout"), None),
    ],
)
async def test_a_listing_the_gates_did_not_serve_is_kept_for_the_planner(verdict, kept) -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    _, unapplied, _ = await invoke_with_unapplied(module, intelligence(), verdict)
    assert unapplied == (
        None if kept is None else UnappliedAnswer(PATH, "path", kept, "get_emails_tool")
    )


@pytest.mark.parametrize(
    ("plan", "agreed"),
    [
        (planned("get_emails_tool"), True),
        (planned("search_emails_tool"), False),
        # Several steps, or none: the fixed listing alone would not have answered.
        (planned("get_emails_tool", "get_contacts_tool"), False),
        (planned(), False),
        # No plan at all: the planner decided nothing.
        (planned("get_emails_tool", success=False), None),
        (PlanningResult(plan=None, success=True), None),
    ],
)
def test_the_planner_tool_is_filed_beside_the_listing_it_was_handed(
    sink: JevStatisticsSink, plan: PlanningResult, agreed: bool | None
) -> None:
    """The TOOL, called alone: a parameter the planner adds is not compared."""
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    module.compare_with_plan(UnappliedAnswer(PATH, "path", 0.9, "get_emails_tool"), plan)
    key = (now_utc().date(), PATH.value, "path", 90, agreed)
    assert sink.take().fallback == ({} if agreed is None else {key: 1})


@pytest.mark.parametrize("allowed,policy", [(False, None), (True, "confirm"), (True, "sandboxed")])
async def test_filtered_or_acting_tool_cannot_reenter_through_native_path(allowed, policy) -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    result, native = await invoke(
        module, intelligence(), attempt("email_unread"), allowed=allowed, policy=policy
    )
    assert result is None
    native.assert_not_awaited()


async def test_low_confidence_fallback_analysis_does_not_take_a_shortcut() -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    result, native = await invoke(
        module, replace(intelligence(), confidence=0.5), attempt("email_unread")
    )
    assert result is None
    native.assert_not_awaited()


@pytest.mark.parametrize("panic", [False, True])
async def test_the_service_compares_the_plan_it_returns_with_the_listing_not_served(
    sink: JevStatisticsSink, panic: bool
) -> None:
    """Whichever plan leaves the service — the first, or the one panic mode found."""
    from src.domains.agents.services.smart_planner_service import SmartPlannerService

    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    service = SmartPlannerService()
    service.catalogue_service = MagicMock()
    service.catalogue_service.filter_for_intelligence.return_value = FilteredCatalogue(
        [{"name": "get_emails_tool"}], 1, 100, ["email"], ["search"]
    )
    first = PlanningResult(plan=None, success=False) if panic else planned("get_emails_tool")
    service.strategies = [
        SimpleNamespace(
            requires_catalogue=True,
            can_handle=AsyncMock(return_value=True),
            plan=AsyncMock(return_value=first),
        )
    ]
    service._plan_with_catalogue = AsyncMock(  # type: ignore[method-assign]
        return_value=planned("search_emails_tool")
    )
    unapplied = UnappliedAnswer(PATH, "path", 0.9, "get_emails_tool")
    with patch.object(module, "try_consultation_plan", AsyncMock(return_value=(None, unapplied))):
        await service.plan(intelligence(), {})
    assert sink.take().fallback == {(now_utc().date(), PATH.value, "path", 90, not panic): 1}


@pytest.mark.parametrize("replan", [False, True])
async def test_service_integrates_after_exclusions_and_never_on_replan(replan) -> None:
    from src.domains.agents.services.smart_planner_service import SmartPlannerService

    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    service = SmartPlannerService()
    service.catalogue_service = MagicMock()
    filtered = FilteredCatalogue(
        [{"name": "get_emails_tool"}, {"name": "forbidden_tool"}], 2, 100, ["email"], ["search"]
    )
    service.catalogue_service.filter_for_intelligence.return_value = filtered
    fallback = SimpleNamespace(
        requires_catalogue=True,
        can_handle=AsyncMock(return_value=True),
        plan=AsyncMock(return_value=PlanningResult(plan=None, success=True)),
    )
    service.strategies = [fallback]
    expected = PlanningResult(plan=None, success=True)
    with patch.object(
        module, "try_consultation_plan", AsyncMock(return_value=(expected, None))
    ) as native:
        result = await service.plan(
            intelligence(),
            {},
            validation_feedback="Fix the original plan" if replan else None,
            exclude_tools={"forbidden_tool"},
        )
    if replan:
        native.assert_not_awaited()
        fallback.plan.assert_awaited_once()
    else:
        assert result is expected
        assert native.call_args.args[2].get_tool_names() == ["get_emails_tool"]
        fallback.plan.assert_not_awaited()


def test_every_fixed_path_matches_the_actual_executable_tool_contract() -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    sources = {
        "email": "emails_tools",
        "contact": "google_contacts_tools",
        "file": "drive_tools",
        "task": "tasks_tools",
        "reminder": "reminder_tools",
    }
    for path in module.READ_PATHS.values():
        tool = getattr(
            importlib.import_module("src.domains.agents.tools." + sources[path.domain]), path.tool
        )
        schema = tool.tool_call_schema
        schema.model_validate(dict(path.parameters))
    question = module.consultation_question(module.READ_PATHS)
    assert set(question.criteria) == set(module.READ_PATHS) | {"other"}


async def test_the_question_reads_the_request_alone_never_the_analyzer_interpretation() -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    qi = replace(
        intelligence(),
        english_enriched_query="My unread emails in the inbox",
        goal_reasoning="The user wants every message from a sender",
    )
    _, native = await invoke(module, qi, attempt("email_unread"))
    sent = native.call_args.kwargs["state"]["intelligence"]
    assert (
        set(sent)
        == set(module.REQUEST_FIELDS)
        == {
            "original_query",
            "english_query",
            "english_enriched_query",
        }
    )
    assert sent["english_enriched_query"] == "My unread emails in the inbox"
    assert "goal_reasoning" not in sent and "domain_scores" not in sent


@pytest.mark.parametrize(("offset", "selected"), [(0.0, True), (-0.001, False)])
async def test_one_threshold_serves_both_selectors(offset: float, selected: bool) -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    confidence = float(gate_defaults(JevUsage.CONSULTATION_PATH)["path"]) + offset
    result, _ = await invoke(module, intelligence(), attempt("email_unread", confidence))
    assert (result is not None) is selected


async def test_other_is_offered_first_and_candidates_are_structured() -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    _, native = await invoke(module, intelligence(), attempt("email_unread"))
    question = native.call_args.kwargs["questions"]["selection"]
    keys = list(question.criteria)
    assert keys[0] == "other" and "email_unread" in keys
    assert question.criteria["email_unread"] == {
        "what": "Show unread emails. The only filter is unread status."
    }
    assert isinstance(question.instructions, dict) and question.instructions["rules"]


async def test_both_keys_travel_in_one_request() -> None:
    from src.domains.agents.services.planner.consultation_paths import steering_question

    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    _, native = await invoke(module, intelligence(), attempt("email_unread"))
    questions = native.call_args.kwargs["questions"]
    assert list(questions) == ["selection", "steering"]
    assert questions["steering"] == steering_question()
    # One request, one charge: the second key is never a second call.
    assert native.await_count == 1


@pytest.mark.parametrize(
    ("steering", "served"),
    [
        (0.02, True),
        (0.30, True),  # the margin itself concludes
        (0.31, False),  # undecided: the planner keeps the turn
        (0.56, False),  # the lowest score measured on a steering request (2026-12-15)
        (0.99, False),
        (None, False),  # an answer without its second key concludes nothing
    ],
)
async def test_a_request_that_dictates_the_answer_keeps_the_planner(
    steering: float | None, served: bool
) -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    verdict = attempt("email_unread", steering=steering)
    with patch.object(module, "count_jev_outcome") as counted:
        result, _ = await invoke(module, intelligence(), verdict)
    assert (result is not None) is served
    # No third word: a path the second key refuses is « uncertain », like a low confidence.
    counted.assert_called_once_with(
        JevUsage.CONSULTATION_PATH, "selected" if served else "uncertain"
    )


@pytest.mark.parametrize(
    ("margin", "steering", "served"),
    [("0.45", 0.40, True), ("0.10", 0.20, False)],
)
async def test_the_margin_the_operation_froze_decides(
    margin: str, steering: float, served: bool
) -> None:
    module = importlib.import_module("src.domains.agents.services.planner.jev_consultation")
    verdict = replace(
        attempt("email_unread", steering=steering), thresholds={"steering": Decimal(margin)}
    )
    result, _ = await invoke(module, intelligence(), verdict)
    assert (result is not None) is served
