"""A plan that fires in the past is planned again before it runs (ADR-346).

A reminder's tool refuses an instant that has passed. In the pipeline that refusal is a lost
answer, met after the person approved the reminder: the same fact is read on the plan first,
and the planner is sent back with the instant and the person's present.
"""

import time
from collections.abc import Iterator
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from src.core import date_contract
from src.core.context import request_tool_manifests_ctx
from src.core.time_utils import normalize_user_datetime
from src.domains.agents.calendar.catalogue_manifests import create_event_catalogue_manifest
from src.domains.agents.orchestration import plan_instant_check
from src.domains.agents.orchestration.plan_instant_check import (
    passed_instant_rejection,
    passed_instants,
)
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.orchestration.semantic_validator import (
    PlanSemanticValidator,
    validator_lines,
)
from src.domains.agents.orchestration.validation_models import SemanticIssueType
from src.domains.agents.reminders.catalogue_manifests import create_reminder_catalogue_manifest
from tests.helpers.runtime_context import installed_runtime_context

pytestmark = pytest.mark.unit

PARIS = "Europe/Paris"
AUCKLAND = "Pacific/Auckland"
# 25 December 2026, 17:20:42 in Paris; 26 December, 05:20:42 in Auckland.
NOW = datetime(2026, 12, 25, 16, 20, 42, tzinfo=UTC)
A_YEAR_OFF = "2025-12-26T09:00:00"
TOMORROW = "2026-12-26T09:00:00"


def _freeze(monkeypatch: pytest.MonkeyPatch, present: datetime) -> None:
    def now(zone: str) -> datetime:
        return present.astimezone(ZoneInfo(zone))

    for reader in (date_contract, plan_instant_check):
        monkeypatch.setattr(reader, "now_in_timezone", now, raising=False)


@pytest.fixture(autouse=True)
def _their_turn(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """What the turn offers, and one frozen present for everyone who reads it."""
    _freeze(monkeypatch, NOW)
    offered = [create_reminder_catalogue_manifest, create_event_catalogue_manifest]
    token = request_tool_manifests_ctx.set(offered)
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def _step(number: int, tool: str, parameters: dict[str, object], **more: object) -> ExecutionStep:
    return ExecutionStep.model_validate(
        {
            "step_id": f"step_{number}",
            "step_type": StepType.TOOL,
            "agent_name": "reminder_agent",
            "tool_name": tool,
            "parameters": parameters,
            **more,
        }
    )


def _reminder(instant: object, number: int = 1, **more: object) -> ExecutionStep:
    said = {"content": "Reread it", "original_message": "Remind me tomorrow at 9 to reread it"}
    return _step(number, "create_reminder_tool", {**said, "trigger_datetime": instant}, **more)


def _plan(*steps: ExecutionStep) -> ExecutionPlan:
    return ExecutionPlan(
        plan_id="instants", user_id="u", steps=list(steps), execution_mode="sequential"
    )


def test_the_planner_is_told_the_instant_and_the_persons_present() -> None:
    with installed_runtime_context(timezone=PARIS, language="en"):
        refused = passed_instant_rejection(
            _plan(_reminder(A_YEAR_OFF)), validator_lines(), time.time()
        )

    assert refused is not None and not refused.is_valid
    assert not refused.requires_clarification
    issue = refused.issues[0]
    assert issue.issue_type == SemanticIssueType.WRONG_PARAMETERS
    assert (
        "step_1.trigger_datetime: 2025-12-26T09:00:00 has already passed: "
        "it is 2026-12-25T17:20:42 now (Europe/Paris)"
    ) in issue.description
    assert "its year is 2026 or later" in (issue.suggested_fix or "")


@pytest.mark.parametrize(("timezone", "year"), [(PARIS, 2026), (AUCKLAND, 2027)])
def test_the_year_said_is_the_persons_own(
    monkeypatch: pytest.MonkeyPatch, timezone: str, year: int
) -> None:
    """The last evening of the year in Paris is the first morning of the next in Auckland."""
    _freeze(monkeypatch, datetime(2026, 12, 31, 19, tzinfo=UTC))
    with installed_runtime_context(timezone=timezone, language="en"):
        refused = passed_instant_rejection(
            _plan(_reminder(A_YEAR_OFF)), validator_lines(), time.time()
        )

    assert refused is not None and f"its year is {year} or" in refused.issues[0].suggested_fix


def test_an_instant_ahead_passes() -> None:
    with installed_runtime_context(timezone=PARIS, language="en"):
        assert (
            passed_instant_rejection(_plan(_reminder(TOMORROW)), validator_lines(), time.time())
            is None
        )


@pytest.mark.parametrize(("timezone", "passed"), [(PARIS, 0), (AUCKLAND, 1)])
def test_passed_is_judged_on_the_persons_clock(timezone: str, passed: int) -> None:
    assert len(passed_instants(_plan(_reminder("2026-12-26T02:00:00")), timezone)) == passed


@pytest.mark.parametrize(
    ("written", "passed"),
    [
        # The hour written is the person's, whatever offset goes with it: 17:00 is behind.
        ("2026-12-25T17:00:00-05:00", 1),
        ("2026-12-25T18:00:00+09:00", 0),
        # A day alone is its first instant.
        ("2026-12-25", 1),
        ("2026-12-26", 0),
        # The calendar's edges are read, never a crash.
        ("0001-01-01T00:00:00", 1),
        ("9999-12-31T23:59:59", 0),
    ],
)
def test_an_instant_is_read_as_its_tool_reads_it(written: str, passed: int) -> None:
    read = datetime.fromisoformat(normalize_user_datetime(written, PARIS) or "")

    assert (read <= NOW) is bool(passed)
    assert len(passed_instants(_plan(_reminder(written)), PARIS)) == passed


@pytest.mark.parametrize(
    "written",
    ["$steps.step_1.events[0].start", "$item.start.dateTime", "tomorrow at 9", "", None, 9],
)
def test_what_execution_alone_can_judge_is_left_to_it(written: object) -> None:
    assert passed_instants(_plan(_reminder(written)), PARIS) == ()


def test_only_an_instant_that_fires_must_be_ahead() -> None:
    """Yesterday's appointment can be written down: its start declares another meaning."""
    noted = {"summary": "Lunch", "start_datetime": A_YEAR_OFF, "end_datetime": A_YEAR_OFF}

    assert passed_instants(_plan(_step(1, "create_event_tool", noted)), PARIS) == ()


def test_every_step_of_the_plan_is_named_and_a_loop_once() -> None:
    plan = _plan(
        _reminder(A_YEAR_OFF, 1, for_each="$steps.step_9.documents", for_each_max=10),
        _reminder(TOMORROW, 2),
        _reminder(A_YEAR_OFF, 3),
    )

    found = passed_instants(plan, PARIS)

    assert [finding.split(":")[0] for finding in found] == [
        "step_1.trigger_datetime",
        "step_3.trigger_datetime",
    ]


def test_a_tool_the_turn_does_not_offer_is_not_judged_and_stops_nothing() -> None:
    unknown = _step(1, "tool_of_nobody", {"when": A_YEAR_OFF})

    found = passed_instants(_plan(unknown, _reminder(A_YEAR_OFF, 2)), PARIS)

    assert [finding.split(":")[0] for finding in found] == ["step_2.trigger_datetime"]


async def test_the_semantic_validator_rejects_before_any_model_call() -> None:
    with installed_runtime_context(timezone=PARIS, language="en"):
        result = await PlanSemanticValidator().validate(
            _plan(_reminder(A_YEAR_OFF)), "remind me tomorrow at 9 to reread the 2025 minutes"
        )

    assert not result.is_valid
    assert result.issues[0].issue_type == SemanticIssueType.WRONG_PARAMETERS
    assert "has already passed" in result.issues[0].description


def test_the_rule_reads_a_meaning_a_tool_really_declares() -> None:
    declared = {
        parameter.name
        for parameter in create_reminder_catalogue_manifest.parameters
        if parameter.semantic_type == plan_instant_check.FIRES_AT
    }

    assert declared == {"trigger_datetime"}
