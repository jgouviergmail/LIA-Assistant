"""Validator prompt contract — the trailing instruction must not contradict
the structured-output tool.

The human message used to end with "Respond in {user_language}." — a free-text
instruction in last position that frontally contradicted the system prompt's
"never answer in free text". On deepseek-v4-flash (thinking off) this froze the
model into an EMPTY answer (no tool call, no text): 3/3 crashes reproduced,
3/3 tool calls once the line was replaced (A/B, 2026-07-17). The language
constraint now targets the TOOL PAYLOAD's free-text fields only.
"""

from __future__ import annotations

import httpx
import pytest

from src.domains.agents.orchestration.plan_schemas import (
    ExecutionPlan,
    ExecutionStep,
    StepType,
)
from src.domains.agents.orchestration.semantic_validator import (
    PlanSemanticValidator,
    SemanticValidationResult,
)
from src.infrastructure.llm.structured_output import (
    StructuredOutputCallError,
    StructuredOutputDeclinedError,
    StructuredOutputError,
    StructuredOutputRefusedError,
    StructuredOutputTruncatedError,
)

pytestmark = pytest.mark.unit


def _plan() -> ExecutionPlan:
    # Parameters are complete on purpose: validate() runs a deterministic
    # required-fields check BEFORE the LLM and an incomplete create_event plan
    # short-circuits into a clarification (never reaching _validate_with_llm).
    return ExecutionPlan(
        plan_id="p",
        user_id="u",
        session_id="s",
        steps=[
            ExecutionStep(
                step_id="step_1",
                step_type=StepType.TOOL,
                agent_name="event_agent",
                tool_name="create_event_tool",
                parameters={
                    "summary": "Rendez-vous",
                    "start_datetime": "2026-07-17T17:03:00",
                    "end_datetime": "2026-07-17T18:03:00",
                    "timezone": "Europe/Paris",
                },
            )
        ],
    )


def test_human_message_language_constraint_targets_tool_payload_only() -> None:
    messages = PlanSemanticValidator()._build_validation_prompt(
        _plan(), "create the appointment tomorrow at 9am", "fr"
    )
    human = str(messages[1].content)
    # The contradictory free-text instruction is gone…
    assert "Respond in" not in human
    # …replaced by the A/B-proven tool-only mandate + payload-language rule,
    # the language told by its NAME, never its code (ADR-323).
    assert "ONLY by calling the structured validation tool" in human
    assert "never as a text answer" in human
    assert "(issues, questions) in French." in human
    assert "- User Language: French\n" in human


def test_system_prompt_keeps_tool_only_mandate() -> None:
    messages = PlanSemanticValidator()._build_validation_prompt(_plan(), "req", "en")
    system = str(messages[0].content)
    assert "never answer in free text" in system


def _ok_result() -> SemanticValidationResult:
    return SemanticValidationResult(
        is_valid=False,
        issues=[],
        confidence=0.9,
        requires_clarification=False,
        clarification_questions=[],
        validation_duration_seconds=0.1,
    )


async def test_structured_output_error_is_retried_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """First empty-answer failure retries; the second attempt's verdict is used."""
    validator = PlanSemanticValidator()
    calls: list[int] = []

    async def flaky(*args: object, **kwargs: object) -> SemanticValidationResult:
        calls.append(1)
        if len(calls) == 1:
            raise StructuredOutputError("no tool call", provider="deepseek", schema_name="S")
        return _ok_result()

    monkeypatch.setattr(validator, "_validate_with_llm", flaky)
    result = await validator.validate(_plan(), "create the appointment", user_language="fr")
    assert len(calls) == 2
    assert result.used_fallback is False
    assert result.is_valid is False  # the real verdict, not the fail-open pass


def _lost() -> StructuredOutputCallError:
    """A call that left and never answered: its generation may be running, and billed."""
    slow = httpx.ReadTimeout("slow")
    lost = StructuredOutputCallError(
        "no answer", provider="openai", schema_name="S", original_error=slow
    )
    lost.__cause__ = slow
    return lost


@pytest.mark.parametrize(
    "failure",
    [
        StructuredOutputTruncatedError("cut", provider="openai", schema_name="S"),
        StructuredOutputDeclinedError("declined", provider="openai", schema_name="S"),
        StructuredOutputRefusedError(
            status_code=400,
            provider="openai",
            schema_name="S",
            original_error=RuntimeError("bad request"),
        ),
        _lost(),
    ],
    ids=lambda failure: type(failure).__name__,
)
async def test_what_a_second_reading_cannot_heal_falls_open_at_once(
    monkeypatch: pytest.MonkeyPatch, failure: StructuredOutputError
) -> None:
    """ADR-275: the same plan through the same prompt is cut at the same place.

    The retry exists for a residual EMPTY-answer rate, which a second attempt
    squares; it cannot complete an answer the output budget cut, nor turn a refusal
    into a verdict, and a call lost once sent may still be running (ADR-221). It
    would only be paid twice before the same fail-open below.
    """
    validator = PlanSemanticValidator()
    calls: list[int] = []

    async def failing(*args: object, **kwargs: object) -> SemanticValidationResult:
        calls.append(1)
        raise failure

    monkeypatch.setattr(validator, "_validate_with_llm", failing)
    result = await validator.validate(_plan(), "create the appointment", user_language="fr")
    assert len(calls) == 1
    assert result.used_fallback is True
    assert result.is_valid is True  # the documented fail-open, reached at once
    assert result.fallback_reason == f"validation_error:{type(failure).__name__}"


async def test_double_structured_output_error_falls_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    validator = PlanSemanticValidator()

    async def always_failing(*args: object, **kwargs: object) -> SemanticValidationResult:
        raise StructuredOutputError("no tool call", provider="deepseek", schema_name="S")

    monkeypatch.setattr(validator, "_validate_with_llm", always_failing)
    result = await validator.validate(_plan(), "create the appointment", user_language="fr")
    assert result.used_fallback is True
    assert result.is_valid is True  # documented fail-open
    assert result.fallback_reason == "validation_error:StructuredOutputError"


def test_original_request_is_authoritative_when_pivot_differs() -> None:
    """Runtime defect 2026-07-30 (peers program): the validator anchored on the
    English pivot and flagged FRENCH content args ('tout va bien'), folded
    names ('Jerome G' vs 'Jérôme G') and a phantom reply id. The original
    user message must be shown as the AUTHORITY for content/names/language."""
    messages = PlanSemanticValidator()._build_validation_prompt(
        _plan(),
        "Send a reply to Jérôme G saying that everything is fine",
        "fr",
        original_request="réponds à jerome g que tout va bien",
    )
    human = str(messages[1].content)
    assert "réponds à jerome g que tout va bien" in human
    assert "English translation" in human  # the pivot is labeled as such
    assert "AUTHORITATIVE" in human  # the original wins for content
    # The content-language rule travels with the block.
    assert "never flag a content parameter" in human


def test_no_original_block_when_absent_or_identical() -> None:
    validator = PlanSemanticValidator()
    for original in (None, "create the appointment tomorrow at 9am"):
        messages = validator._build_validation_prompt(
            _plan(), "create the appointment tomorrow at 9am", "fr", original_request=original
        )
        human = str(messages[1].content)
        assert "AUTHORITATIVE" not in human
        assert human.count("## User Request") == 1


def test_system_prompt_covers_stateless_replies_and_peer_relays() -> None:
    """The validator must never invent parameters (reply/thread ids) a tool
    does not declare, and must know peer relays are draft-confirmed."""
    messages = PlanSemanticValidator()._build_validation_prompt(_plan(), "req", "en")
    # Whitespace-normalized: the prompt file wraps at ~80 columns.
    system = " ".join(str(messages[0].content).split())
    assert "does not declare" in system  # never invent required parameters
    assert "relaying a message to a connected user" in system  # draft list
