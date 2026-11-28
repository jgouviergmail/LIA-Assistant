"""Separate coach proposals grounded in exact acknowledged personal evidence."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import (
    TRAINING_FEEDBACK_MAX_CHARS,
    TRAINING_FEEDBACK_MAX_ITEMS,
    TRAINING_GOAL_MAX_CHARS,
    TRAINING_MESSAGE_MAX_CHARS,
)
from src.domains.training.errors import InvocationRefused
from src.domains.training.evidence import Evidence
from src.domains.training.tolerant import items_within, prose_within
from src.domains.training.types import TrainingSlot

ObservationCriterion = Literal[
    "clarity",
    "boundary",
    "acknowledgement",
    "next_step",
    "request",
    "clarification",
    "confirmation",
]


class Observation(BaseModel):
    """An observation must cite an exact fragment of the person's acknowledged words."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    evidence_id: UUID = Field(description="Identity of the cited personal segment")
    quote: str = Field(
        min_length=1, max_length=TRAINING_MESSAGE_MAX_CHARS, description="Exact quotation"
    )
    criterion: ObservationCriterion = Field(description="Observable rehearsal criterion")
    comment: Annotated[str, prose_within("comment", TRAINING_FEEDBACK_MAX_CHARS)] = Field(
        min_length=1,
        max_length=TRAINING_FEEDBACK_MAX_CHARS,
        description="Observation about these words",
    )


StepVerdict = Literal["met", "partial", "unresolved", "no_evidence"]
ObjectiveStatus = Literal["achieved", "partial", "insufficient"]


class LanguageSubgoals(BaseModel):
    """The three acts a first-release language review judged; read back, never produced."""

    model_config = ConfigDict(extra="forbid")
    request: StepVerdict = Field(description="Whether the learner communicated the request")
    clarification: StepVerdict = Field(description="Whether the learner clarified the terms")
    confirmation: StepVerdict = Field(
        description="Whether the learner confirmed a suitable outcome"
    )


class Feedback(BaseModel):
    """Proposals remain distinct from quotations and never promise another person's reaction."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    subgoals: LanguageSubgoals | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="First-release language review only, read back; v2 writes a debrief",
    )
    objective_status: ObjectiveStatus | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="First-release language review only, read back; v2 writes a debrief",
    )
    overall_assessment: str = Field(
        default="",
        max_length=TRAINING_FEEDBACK_MAX_CHARS,
        description="Overall assessment of the observed exchange; absent in older stored reviews",
    )
    observations: list[Observation] = Field(
        max_length=TRAINING_FEEDBACK_MAX_ITEMS,
        description="Evidence-backed observations",
    )
    alternative: str = Field(
        min_length=1,
        max_length=TRAINING_MESSAGE_MAX_CHARS,
        description="Suggested wording, never a claimed quotation",
    )
    next_goal: str = Field(
        min_length=1, max_length=TRAINING_GOAL_MAX_CHARS, description="One editable practice goal"
    )

    @model_validator(mode="after")
    def _require_observations(self) -> Self:
        """Only a Language rubric can explicitly report no supporting words."""
        if not self.observations and self.subgoals is None:
            raise ValueError("training_feedback_unsupported")
        return self


class _ReviewWords(BaseModel):
    """New model responses always carry the overview and one actionable alternative."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    overall_assessment: Annotated[
        str, prose_within("overall_assessment", TRAINING_FEEDBACK_MAX_CHARS)
    ] = Field(
        min_length=1,
        max_length=TRAINING_FEEDBACK_MAX_CHARS,
        description="Assessment grounded in the observed conversation",
    )
    alternative: str = Field(
        min_length=1, max_length=TRAINING_MESSAGE_MAX_CHARS, description="One suggested formulation"
    )
    next_goal: Annotated[str, prose_within("next_goal", TRAINING_GOAL_MAX_CHARS)] = Field(
        min_length=1, max_length=TRAINING_GOAL_MAX_CHARS, description="One specific practice goal"
    )


class TheatreObservation(Observation):
    """Only the Theatre rubric may be generated for a rehearsal."""

    criterion: Literal["clarity", "boundary", "acknowledgement", "next_step"] = Field(
        description="Observable rehearsal criterion"
    )


class GeneratedFeedback(_ReviewWords):
    """Provider-facing Theatre contract; legacy archived feedback is decoded separately.

    An observation outside its bounds leaves the review, which keeps the others (``tolerant``).
    """

    observations: Annotated[
        list[TheatreObservation],
        items_within(TheatreObservation, "observations", TRAINING_FEEDBACK_MAX_ITEMS),
    ] = Field(
        min_length=1,
        max_length=TRAINING_FEEDBACK_MAX_ITEMS,
        description="Evidence-backed observations",
    )


class FeedbackRecord(BaseModel):
    """One acknowledged coach result tied to the execution that produced it."""

    execution_id: UUID = Field(description="Native accounted execution")
    created_at: datetime = Field(description="Server publication instant")
    evidence_ids: list[UUID] = Field(
        description="Exact acknowledged evidence offered to this review"
    )
    evidence_revision: int = Field(gt=0, description="Attempt revision reviewed before publication")
    policy_version: str = Field(description="Frozen scenario and rubric prompt version")
    slot: TrainingSlot = Field(
        description="Native configuration slot; provider and model are in its execution's usage records"
    )
    feedback: Feedback = Field(description="Locally validated separate coach proposal")
    omitted_turns: int = Field(
        default=0,
        ge=0,
        exclude_if=lambda value: not value,
        description="Earliest turns the coach did not read, what its window could not hold",
    )


def cited_observations(answer: Feedback, evidence: list[Evidence]) -> list[Observation]:
    """Resolve quotations against the exact words of eligible learner segments."""
    words = {piece.id: piece.text for piece in evidence if piece.can_quote}
    return [
        item
        for item in answer.observations
        if item.evidence_id in words and item.quote in words[item.evidence_id]
    ]


def validate_feedback(answer: Feedback, evidence: list[Evidence]) -> Feedback:
    """Remove unsupported Theatre citations locally; refuse an empty result without a rescue call."""
    valid = cited_observations(answer, evidence)
    if not valid:
        raise InvocationRefused("training_feedback_unsupported")
    return Feedback(
        overall_assessment=answer.overall_assessment,
        observations=valid,
        alternative=answer.alternative,
        next_goal=answer.next_goal,
    )
