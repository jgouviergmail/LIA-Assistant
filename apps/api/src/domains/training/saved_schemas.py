"""Explicitly selected outcomes, bounded independently of the transient transcript."""

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import (
    TRAINING_FEEDBACK_MAX_CHARS,
    TRAINING_FEEDBACK_MAX_ITEMS,
    TRAINING_GOAL_MAX_CHARS,
    TRAINING_MESSAGE_MAX_CHARS,
    TRAINING_NOTES_MAX_CHARS,
    TRAINING_SAVED_QUOTE_MAX_CHARS,
    TRAINING_TITLE_MAX_CHARS,
)
from src.core.training import TrainingModality
from src.domains.training.feedback import ObservationCriterion
from src.domains.training.schemas import RevisionCommand
from src.domains.training.usage_schemas import AttemptUsage


class SelectedObservation(BaseModel):
    """One owner-reviewed comment; an optional quote must remain an exact source fragment."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    index: int = Field(
        ge=0, lt=TRAINING_FEEDBACK_MAX_ITEMS, description="Observation in the selected coach record"
    )
    comment: str = Field(
        min_length=1,
        max_length=TRAINING_FEEDBACK_MAX_CHARS,
        description="Selected and optionally edited observation",
    )
    quote: str | None = Field(
        default=None,
        min_length=1,
        max_length=TRAINING_SAVED_QUOTE_MAX_CHARS,
        description="Explicit exact excerpt to retain, never automatic transcript copying",
    )


class RetainedObservation(BaseModel):
    """The selected wording is reviewed by the owner, not a new competence assessment."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    criterion: ObservationCriterion = Field(description="Original observable criterion")
    comment: str = Field(
        min_length=1,
        max_length=TRAINING_FEEDBACK_MAX_CHARS,
        description="Owner-reviewed observation",
    )
    quote: str | None = Field(
        default=None,
        min_length=1,
        max_length=TRAINING_SAVED_QUOTE_MAX_CHARS,
        description="Only the explicitly chosen source excerpt",
    )


class SavedWords(BaseModel):
    """Only fields the person chooses to keep; no source preparation or full dialogue."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    overall_assessment: str = Field(
        default="",
        max_length=TRAINING_FEEDBACK_MAX_CHARS,
        description="Only the explicitly selected and optionally edited overall assessment",
    )
    wording: str = Field(
        default="", max_length=TRAINING_MESSAGE_MAX_CHARS, description="Selected editable phrasing"
    )
    next_goal: str = Field(
        default="",
        max_length=TRAINING_GOAL_MAX_CHARS,
        description="Selected editable goal for a later exercise",
    )
    notes: str = Field(
        default="",
        max_length=TRAINING_NOTES_MAX_CHARS,
        description="Only personal notes explicitly chosen for retention",
    )


class UpdateSavedOutcome(RevisionCommand, SavedWords):
    """Replace a retained selection; indices refer to its current saved observations."""

    observations: list[SelectedObservation] = Field(
        default_factory=list,
        max_length=TRAINING_FEEDBACK_MAX_ITEMS,
        description="Only the individually selected observations",
    )

    @model_validator(mode="after")
    def require_selection(self) -> Self:
        """A save is explicit and nonempty; no whole-feedback default is inferred."""
        if not (
            self.observations
            or self.overall_assessment
            or self.wording
            or self.next_goal
            or self.notes
        ):
            raise ValueError("training_saved_selection_required")
        if len({item.index for item in self.observations}) != len(self.observations):
            raise ValueError("training_duplicate_observation")
        return self


class SaveOutcome(UpdateSavedOutcome):
    """Adopt from an available attempt; indices refer to the identified coach result."""

    saved_revision: int | None = Field(
        default=None, gt=0, description="Required to replace a previously retained selection"
    )
    feedback_execution_id: UUID | None = Field(
        default=None, description="Source coach result when observations are selected"
    )

    @model_validator(mode="after")
    def require_feedback(self) -> Self:
        """Only an identified coach result may supply original observations."""
        if self.observations and self.feedback_execution_id is None:
            raise ValueError("training_feedback_required")
        return self


class SavedContent(SavedWords):
    """Encrypted minimal independent copy, retained only until its owner deletes it."""

    title: str = Field(
        min_length=1, max_length=TRAINING_TITLE_MAX_CHARS, description="Exercise title snapshot"
    )
    observations: list[RetainedObservation] = Field(
        default_factory=list,
        max_length=TRAINING_FEEDBACK_MAX_ITEMS,
        description="Selected owner-reviewed observations",
    )


class SavedOutcomeView(BaseModel):
    """Owned saved selection and the original repetition's native usage."""

    id: UUID = Field(description="Saved selection identity")
    revision: int = Field(description="Current saved revision")
    exercise_id: UUID = Field(description="Stable exercise identity")
    origin_attempt_ref: UUID = Field(description="Immutable original repetition identity")
    origin_created_at: datetime = Field(description="Original repetition date")
    origin_modality: TrainingModality = Field(description="Original repetition modality")
    created_at: datetime = Field(description="Explicit first retention instant")
    updated_at: datetime = Field(description="Last explicit selection update")
    content: SavedContent = Field(description="Independently retained words only")
    usage: AttemptUsage = Field(description="Native usage of the original repetition")
