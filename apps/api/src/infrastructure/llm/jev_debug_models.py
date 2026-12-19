"""Bounded, typed native diagnostics; no credential or raw provider-error body."""

import json
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from src.core.debug_projection import project_observation
from src.infrastructure.llm.typesafe_client import (
    ChoiceAnswer,
    ChoiceQuestion,
    Criterion,
    InvalidResponseReason,
    NoulAnswer,
    NoulQuestion,
    ScoreAnswer,
    ScoreQuestion,
)

CONTEXT_CHARACTERS = 6000
RESPONSE_CANDIDATES = 10
TRACE_LIMIT = 30
TRACE_TTL_SECONDS = 3600
TRACE_BATCH_LIMIT = 24
TRACE_LABEL_CHARACTERS = 180


class ContextPreview(BaseModel):
    source_limited: bool = Field(
        default=False, description="Source projection was bounded before formatting."
    )
    text: str = Field(max_length=CONTEXT_CHARACTERS, description="Formatted request preview.")
    original_characters: int = Field(ge=0, description="Length before the display limit.")
    omitted_characters: int = Field(ge=0, description="Characters not retained.")


class CandidateProbability(BaseModel):
    key: str = Field(max_length=100, description="Opaque candidate key.")
    label: str = Field(max_length=240, description="Bounded candidate description.")
    probability: float = Field(ge=0, le=1, allow_inf_nan=False, description="Provider probability.")


class ChoicePreview(BaseModel):
    choice: str = Field(max_length=100, description="Provider's chosen key.")
    choice_label: str = Field(max_length=240, description="Meaning of the chosen key.")
    confidence: float = Field(
        ge=0, le=1, allow_inf_nan=False, description="Concentration, not accuracy."
    )
    probabilities: list[CandidateProbability] = Field(
        max_length=RESPONSE_CANDIDATES, description="Highest probabilities first."
    )
    omitted_candidates: int = Field(ge=0, description="Candidates outside this preview.")


JevAction = Literal[
    "pending", "selected", "preview", "observed", "fallback", "aborted", "cancelled"
]
JevResultOrigin = Literal["extraction_proposal", "classification"]


class JevCallTrace(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID = Field(description="One native attempt; decision updates keep this identity.")
    run_id: str = Field(
        max_length=255, description="Actual accounting run, including background runs."
    )
    caller: str = Field(max_length=100, description="Registered calling configuration slot.")
    usage: str = Field(max_length=100, description="Registered JEV usage.")
    started_at: datetime = Field(description="UTC call start.")
    requested_model: str = Field(max_length=100, description="Model sent to TypeSafe.")
    reported_model: str | None = Field(default=None, max_length=100, description="Model returned.")
    duration_ms: float = Field(
        default=0, ge=0, allow_inf_nan=False, description="Native path duration."
    )
    question_count: int | None = Field(
        default=None, ge=0, description="Exact submitted question count, before preview limits."
    )
    context: ContextPreview = Field(description="Bounded state and question actually submitted.")
    observed_result: ContextPreview | None = Field(
        default=None, description="Bounded result reported by the consumer of the native decision."
    )
    observed_result_origin: JevResultOrigin | None = Field(
        default=None, description="Producer and validation stage of the reported result."
    )
    response: ChoicePreview | None = Field(default=None, description="Validated provider response.")
    responses: dict[str, ChoicePreview] = Field(
        default_factory=dict,
        max_length=TRACE_BATCH_LIMIT,
        description="Batch answers by their request key.",
    )
    omitted_responses: int = Field(
        default=0, ge=0, description="Batch answers outside this preview."
    )
    outcome: str = Field(
        default="pending", max_length=100, description="Safe result or failure code."
    )
    invalid_response_reason: InvalidResponseReason | None = Field(
        default=None, description="Closed validation code, never raw response or error text."
    )
    status_code: int | None = Field(default=None, description="HTTP error status when available.")
    action: JevAction = Field(
        default="pending", description="Actual consumer branch, separate from the answer."
    )
    action_target: str | None = Field(
        default=None, max_length=240, description="Selected template or fallback slot."
    )
    decision_labels: dict[
        Annotated[str, Field(max_length=100)],
        Annotated[str, Field(max_length=TRACE_LABEL_CHARACTERS)],
    ] = Field(
        default_factory=dict,
        max_length=TRACE_BATCH_LIMIT,
        description="Bounded source titles by question key.",
    )
    input_tokens: int | None = Field(default=None, ge=0, description="Reported usage if available.")
    output_tokens: int | None = Field(
        default=None, ge=0, description="Reported usage if available."
    )
    cost_eur: float | None = Field(
        default=None,
        ge=0,
        allow_inf_nan=False,
        description="Cost at configured tariff if usage is known.",
    )
    scope: str | None = Field(
        default=None,
        exclude=True,
        max_length=128,
        description="The discussion's JEV view the call was captured for: it routes the "
        "trace's updates, and is neither stored nor shown.",
    )


class JevTracePage(BaseModel):
    calls: list[JevCallTrace] = Field(
        description="This discussion's retained attempts, newest first."
    )
    limit: int = Field(default=TRACE_LIMIT, description="Maximum retained calls.")
    retention_seconds: int = Field(default=TRACE_TTL_SECONDS, description="Temporary retention.")


def context_preview(value: JsonValue) -> ContextPreview:
    if isinstance(value, str):
        return ContextPreview(
            text=value[:CONTEXT_CHARACTERS],
            original_characters=len(value),
            omitted_characters=max(0, len(value) - CONTEXT_CHARACTERS),
        )
    bounded, partial = project_observation({"value": value})
    text = json.dumps(bounded.get("value"), ensure_ascii=False, indent=2, allow_nan=False)
    return ContextPreview(
        source_limited=partial,
        text=text[:CONTEXT_CHARACTERS],
        original_characters=len(text),
        omitted_characters=max(0, len(text) - CONTEXT_CHARACTERS),
    )


def criterion_label(criterion: Criterion | None, fallback: str) -> str:
    """A bounded human label: a plain criterion, or a structured one's ``what``."""
    if isinstance(criterion, str):
        return criterion[:240]
    if isinstance(criterion, dict) and isinstance(criterion.get("what"), str):
        return str(criterion["what"])[:240]
    if criterion:
        bounded, _ = project_observation({"criterion": criterion})
        return json.dumps(bounded.get("criterion"), ensure_ascii=False)[:240]
    return fallback[:240]


def choice_preview(
    answer: ChoiceAnswer, question: ChoiceQuestion, *, limit: int = RESPONSE_CANDIDATES
) -> ChoicePreview:
    ordered = sorted(answer.probabilities.items(), key=lambda item: item[1], reverse=True)
    return ChoicePreview(
        choice=answer.choice,
        choice_label=criterion_label(question.criteria.get(answer.choice), answer.choice),
        confidence=answer.confidence,
        probabilities=[
            CandidateProbability(
                key=key,
                label=criterion_label(question.criteria.get(key), key),
                probability=probability,
            )
            for key, probability in ordered[:limit]
        ],
        omitted_candidates=max(0, len(ordered) - limit),
    )


def noul_preview(answer: NoulAnswer, question: NoulQuestion) -> ChoicePreview:
    """A Noul drawn as its two outcomes; the concentration of {p, 1-p} is |2p - 1|."""
    outcomes = sorted(
        (
            ("true", question.criteria.true, answer.noul),
            ("false", question.criteria.false, 1 - answer.noul),
        ),
        key=lambda item: item[2],
        reverse=True,
    )
    return ChoicePreview(
        choice=outcomes[0][0],
        choice_label=criterion_label(outcomes[0][1], outcomes[0][0]),
        confidence=abs(2 * answer.noul - 1),
        probabilities=[
            CandidateProbability(key=key, label=criterion_label(text, key), probability=value)
            for key, text, value in outcomes
        ],
        omitted_candidates=0,
    )


def score_preview(
    answer: ScoreAnswer, question: ScoreQuestion, *, limit: int = RESPONSE_CANDIDATES
) -> ChoicePreview:
    """A Score drawn as its levels: the one holding the most probability first."""
    ordered = sorted(answer.probabilities.items(), key=lambda item: (-item[1], int(item[0])))
    return ChoicePreview(
        choice=str(answer.level),
        choice_label=criterion_label(question.criteria[answer.level], str(answer.level)),
        confidence=answer.confidence,
        probabilities=[
            CandidateProbability(
                key=key,
                label=criterion_label(question.criteria[int(key)], key),
                probability=probability,
            )
            for key, probability in ordered[:limit]
        ],
        omitted_candidates=max(0, len(ordered) - limit),
    )


def decision_preview(
    answer: ChoiceAnswer | NoulAnswer | ScoreAnswer,
    question: ChoiceQuestion | NoulQuestion | ScoreQuestion,
    *,
    limit: int = RESPONSE_CANDIDATES,
) -> ChoicePreview | None:
    """The panel's one shape for every primitive; a mismatched pair draws nothing."""
    if isinstance(answer, ChoiceAnswer) and isinstance(question, ChoiceQuestion):
        return choice_preview(answer, question, limit=limit)
    if isinstance(answer, NoulAnswer) and isinstance(question, NoulQuestion):
        return noul_preview(answer, question)
    if isinstance(answer, ScoreAnswer) and isinstance(question, ScoreQuestion):
        return score_preview(answer, question, limit=limit)
    return None
