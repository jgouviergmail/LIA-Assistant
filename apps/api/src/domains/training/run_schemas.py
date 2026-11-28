"""Explicit model-work requests and content-free execution status."""

from decimal import Decimal
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from src.core.constants import TRAINING_MESSAGE_MAX_CHARS
from src.domains.training.errors import TrainingFailure
from src.domains.training.evidence import ActorReply as ActorReply
from src.domains.training.execution_models import ExecutionOutcome, UsageState
from src.domains.training.language_schemas import HelpRequest
from src.domains.training.schemas import RevisionCommand


class RunRequest(RevisionCommand):
    """One immutable actor or coach request; command replay never dispatches again."""

    purpose: Literal[
        "actor", "prepare", "help", "feedback", "research_before", "research_during"
    ] = Field(description="Selected model role or independently enabled research step")
    opening: bool = Field(
        default=False, description="Explicitly request the chosen actor's first turn"
    )
    wait_seconds: float | None = Field(
        default=None, gt=0, description="HTTP callers echo the published full slot wait budget"
    )
    text: str | None = Field(
        default=None,
        min_length=1,
        max_length=TRAINING_MESSAGE_MAX_CHARS,
        description="Person's exact written turn; absent for a coach request",
    )
    help: HelpRequest | None = Field(
        default=None, description="Language: what the person asks the coach, for « help »"
    )

    @model_validator(mode="after")
    def check_purpose_input(self) -> Self:
        """The actor receives one nonempty turn; feedback adds no fictional evidence."""
        if self.opening and (self.purpose != "actor" or self.text is not None):
            raise ValueError("training_opening_has_no_person_turn")
        if (
            self.purpose == "actor"
            and not self.opening
            and (self.text is None or not self.text.strip())
        ):
            raise ValueError("training_actor_input_required")
        if (
            self.purpose in {"prepare", "help", "feedback", "research_before"}
            and self.text is not None
        ):
            raise ValueError("training_feedback_has_no_turn")
        if (self.purpose == "help") != (self.help is not None):
            raise ValueError("training_help_request_mismatch")
        return self


class RunView(BaseModel):
    """Execution and bill remain readable independently of transient fiction."""

    id: UUID = Field(description="Execution identity")
    failure_code: TrainingFailure | None = Field(
        description="Bounded translated refusal reason, never raw provider text"
    )
    attempt_id: UUID = Field(description="Original attempt, possibly erased")
    phase: str = Field(description="Reserved, running or closed")
    outcome: ExecutionOutcome | None = Field(
        description="Explicit execution result, absent until closed"
    )
    revoked: bool = Field(
        description="Permission withdrawn, not proof that a provider did not bill"
    )
    usage_state: UsageState = Field(description="Known, pending, unavailable or never sent")
    cost_eur: Decimal | None = Field(
        description="Native accounted total when known; absence is never zero"
    )
    decision_available: bool = Field(description="Decision register row confirmed present")
