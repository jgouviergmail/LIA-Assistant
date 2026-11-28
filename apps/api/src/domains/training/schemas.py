"""Bounded private rehearsal requests and content-free command acknowledgments."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import (
    TRAINING_CONTEXT_MAX_CHARS,
    TRAINING_DOCUMENTS_MAX_CHARS,
    TRAINING_DOCUMENTS_MAX_COUNT,
    TRAINING_EVIDENCE_MAX_ITEMS,
    TRAINING_GOAL_MAX_CHARS,
    TRAINING_HISTORY_PAGE_SIZE,
    TRAINING_NOTES_MAX_CHARS,
    TRAINING_TITLE_MAX_CHARS,
    TRAINING_TURNS_PER_ATTEMPT,
)
from src.core.i18n_types import Language
from src.core.training import TrainingModality
from src.domains.training.document_schemas import TrainingDocument
from src.domains.training.evidence import Evidence
from src.domains.training.feedback import FeedbackRecord
from src.domains.training.language_outputs import CardView, DrillSet, SituationCard
from src.domains.training.language_schemas import (
    CaptionWords,
    DebriefRecord,
    DrillAnswer,
    DrillWords,
    HelpRecord,
    HelpRequest,
    ImmersionProfile,
    InlineNote,
)
from src.domains.training.policy import Action, Phase
from src.domains.training.research_schemas import ResearchInput, ResearchRecord
from src.domains.training.types import TrainingFeature
from src.domains.training.usage_schemas import AttemptUsage


class Preparation(BaseModel):
    """Words explicitly supplied by the person; no implicit profile or ticket."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(
        min_length=1, max_length=TRAINING_TITLE_MAX_CHARS, description="Exercise title"
    )
    goal: str = Field(
        min_length=1, max_length=TRAINING_GOAL_MAX_CHARS, description="Personal rehearsal goal"
    )
    context: str = Field(
        default="", max_length=TRAINING_CONTEXT_MAX_CHARS, description="Voluntary fictional context"
    )
    resistance: Literal["benevolent", "gentle", "balanced", "firm", "hostile"] = Field(
        default="balanced", description="Requested actor resistance"
    )
    scenario: Literal["boundary", "help", "feedback", "disagreement", "custom"] = Field(
        default="boundary",
        description="Curated starting point or freely described situation",
    )
    situation: str = Field(
        default="",
        max_length=TRAINING_CONTEXT_MAX_CHARS,
        description="Explicit role and situation when the custom starting point is chosen",
    )

    immersion: ImmersionProfile | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Language Quarter practice profile; absent in Theatre",
    )
    opener: Literal["person", "actor"] = Field(
        default="person", description="Who opens a fresh rehearsal after explicit start"
    )
    documents: list[TrainingDocument] = Field(
        default_factory=list,
        max_length=TRAINING_DOCUMENTS_MAX_COUNT,
        description="Explicit document previews for this situation, under the private lifetime",
    )
    research_before: bool = Field(
        default=False, description="Explicitly allow public research before starting"
    )
    research_during: bool = Field(
        default=False, description="Explicitly allow public research during the exchange"
    )
    exchange_language: Language | None = Field(
        default=None,
        description=(
            "Language the simulated counterpart speaks; absent follows the person's own. "
            "The coach's review never follows it"
        ),
    )

    @model_validator(mode="after")
    def require_custom_situation(self) -> Self:
        """A custom role needs the person's words, never an invented default."""
        if self.immersion is not None and (
            self.documents
            or self.research_before
            or self.research_during
            or self.exchange_language
            or self.situation
            or self.context
            or self.scenario != "boundary"
            or self.resistance != "balanced"
        ):
            raise ValueError("training_feature_conflict")
        if self.scenario == "custom" and not self.situation:
            raise ValueError("training_custom_situation_required")
        if sum(len(document.text) for document in self.documents) > TRAINING_DOCUMENTS_MAX_CHARS:
            raise ValueError("training_documents_too_long")
        return self


class GrantView(BaseModel):
    """Short-lived creation identity, never a bearer permission to read content."""

    resource_id: UUID = Field(description="Server-issued attempt identity")
    grant: str = Field(description="Account and resource bound creation proof")
    expires_at: datetime = Field(description="Fixed grant deadline")


class SourceSelection(BaseModel):
    """A ticket is selected at the exact preview the person read."""

    model_config = ConfigDict(extra="forbid")
    ticket_id: UUID = Field(description="Native currently visible Workboard ticket")
    digest: str = Field(
        min_length=64, max_length=64, description="Keyed fingerprint of the approved preview"
    )


class SourcePreview(SourceSelection):
    """The complete bounded text that will enter rehearsal if explicitly selected."""

    text: str = Field(
        max_length=TRAINING_CONTEXT_MAX_CHARS,
        description="Exact title and description; no hidden ticket context",
    )


class AttemptContent(BaseModel):
    """Encrypted explicit inputs, separate from operational authority."""

    model_config = ConfigDict(extra="forbid")
    policy_version: str = Field(
        default="v1", description="Frozen scenario, actor and rubric prompt version"
    )
    preparation: Preparation = Field(description="Owner-supplied words")
    research_input: ResearchInput | None = Field(
        default=None, description="Pending detached research intent, never conversational evidence"
    )
    help: list[HelpRecord] = Field(
        default_factory=list,
        max_length=TRAINING_TURNS_PER_ATTEMPT,
        description="Optional private coach hints outside the dialogue",
    )
    research: list[ResearchRecord] = Field(
        default_factory=list,
        max_length=TRAINING_TURNS_PER_ATTEMPT,
        description="Explicitly requested attributed public research",
    )
    opening_claimed: bool = Field(
        default=False, description="An actor opening was admitted once, regardless of its outcome"
    )
    notes: str = Field(
        default="",
        max_length=TRAINING_NOTES_MAX_CHARS,
        description="Personal review notes, never sent to the actor or coach",
    )
    source: SourcePreview | None = Field(
        default=None, description="Explicitly approved source snapshot"
    )
    evidence: list[Evidence] = Field(
        default_factory=list,
        max_length=TRAINING_EVIDENCE_MAX_ITEMS,
        description="Acknowledged fictional words in their original order",
    )
    feedback: list[FeedbackRecord] = Field(
        default_factory=list,
        max_length=TRAINING_TURNS_PER_ATTEMPT,
        description="Separate coach results explicitly requested by the person",
    )
    inherited_evidence_count: int = Field(
        default=0,
        ge=0,
        le=TRAINING_EVIDENCE_MAX_ITEMS,
        description="Leading evidence explicitly inherited from the parent checkpoint",
    )
    card: SituationCard | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Language: the situation card, with the partner's private brief",
    )
    drill: DrillSet | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Language: a generated exercise set",
    )
    drill_answers: list[DrillAnswer] = Field(
        default_factory=list,
        exclude_if=lambda value: not value,
        description="Language: the learner's answers to the exercise set",
    )
    inline_notes: list[InlineNote] = Field(
        default_factory=list,
        exclude_if=lambda value: not value,
        description="Language: private notes on learner turns, never dialogue",
    )
    debriefs: list[DebriefRecord] = Field(
        default_factory=list,
        exclude_if=lambda value: not value,
        description="Language: validated debriefs",
    )
    help_request: HelpRequest | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Language: the help asked for and not yet answered",
    )
    drill_basis: dict[str, int] = Field(
        default_factory=dict,
        exclude_if=lambda value: not value,
        description="Language: recent correction categories an exercise set is aimed at",
    )


class SavedGoalSelection(BaseModel):
    """An explicit retained goal to continue, without inheriting the old scene."""

    model_config = ConfigDict(extra="forbid")
    id: UUID = Field(description="Owned saved outcome identity")
    revision: int = Field(gt=0, description="Saved revision the person reviewed")


class CreateAttempt(BaseModel):
    """Prepare an exercise without starting an actor or buying a model turn."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(description="Stable command retained on response uncertainty")
    resource_id: UUID = Field(description="Identity from the creation grant")
    grant: str = Field(max_length=2048, description="Signed creation scope")
    preparation: Preparation = Field(description="Editable explicitly supplied words")
    modality: TrainingModality = Field(
        default="written",
        description=(
            "Practice modality, editable until the start; changing it afterwards creates a "
            "linked attempt"
        ),
    )
    source: SourceSelection | None = Field(
        default=None, description="One explicitly previewed native ticket"
    )
    checkpoint_id: UUID | None = Field(
        default=None, description="Explicit owned checkpoint; fixes lineage and original deadline"
    )
    saved_goal: SavedGoalSelection | None = Field(
        default=None,
        description="Explicit continuation from a retained goal, independently of its old scene",
    )

    @model_validator(mode="after")
    def one_continuation(self) -> Self:
        """A fresh saved goal and a replayed checkpoint have different retention contracts."""
        if self.saved_goal is not None and self.checkpoint_id is not None:
            raise ValueError("training_continuation_conflict")
        return self

    @model_validator(mode="after")
    def written_exercises(self) -> Self:
        """An exercise set has no partner to speak with: it is answered in writing."""
        immersion = self.preparation.immersion
        if self.modality == "live" and immersion is not None and immersion.activity == "drill":
            raise ValueError("language_drill_written_only")
        return self


class RevisionCommand(BaseModel):
    """One immutable command against the last observed private revision."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(description="Stable idempotency identity")
    revision: int = Field(gt=0, description="Expected resource revision")


class ConfirmCaption(RevisionCommand, CaptionWords):
    """One explicit restatement after the private audio connection has settled."""


class SubmitDrill(RevisionCommand, DrillWords):
    """The answers to a started exercise set, graded at once and free."""


class UpdatePreparation(RevisionCommand):
    """Replace the editable preparation; retention remains unchanged."""

    preparation: Preparation = Field(description="Complete replacement of editable fields")
    source: SourceSelection | None = Field(
        default=None, description="Selected preview; absent removes prior source context"
    )
    modality: TrainingModality | None = Field(
        default=None,
        description="A new practice modality before the start; absent keeps the current one",
    )


class ControlCommand(RevisionCommand):
    """An explicit free control, separate from actor and coach requests."""

    action: Action = Field(description="Start, pause, resume, stop or close this attempt")


class UpdateNotes(RevisionCommand):
    """Replace personal review notes explicitly without any model call."""

    notes: str = Field(
        max_length=TRAINING_NOTES_MAX_CHARS,
        description="Personal notes within the original content deadline",
    )


class CommandResult(BaseModel):
    """A receipt contains no cached words that could outlive their authority."""

    command_id: UUID = Field(description="Acknowledged command")
    resource_id: UUID = Field(description="Affected attempt identity")
    revision: int = Field(description="Revision recorded by this command")
    replayed: bool = Field(description="An already committed command was read back")
    execution_id: UUID | None = Field(
        default=None, description="Content-free producer identity, if admitted"
    )
    checkpoint_id: UUID | None = Field(
        default=None, description="Immutable acknowledged checkpoint identity, if created"
    )


class AttemptView(BaseModel):
    """An owned current payload read under its original deadline."""

    id: UUID = Field(description="Attempt identity")
    usage: AttemptUsage = Field(description="Native consumption of this repetition alone")
    opening_claimed: bool = Field(description="An actor opening has already been admitted")
    feature: TrainingFeature = Field(description="Server-owned installed training consumer")
    modality: TrainingModality = Field(description="Practice modality chosen for this attempt")
    live_generation: int = Field(
        description="Last native connection generation; no automatic restart"
    )
    exercise_id: UUID = Field(description="Stable exercise identity, never derived from its title")
    parent_attempt_id: UUID | None = Field(
        default=None,
        description="Informational parent; deletion never removes dependency authority",
    )
    inherited_evidence_count: int = Field(
        default=0, description="Leading inherited segments; later segments were produced here"
    )
    revision: int = Field(description="Current revision")
    policy_version: str = Field(description="Scenario and rubric version fixed at preparation")
    phase: Phase = Field(description="Current rehearsal phase")
    created_at: datetime = Field(description="Original creation instant")
    expires_at: datetime | None = Field(
        description="Fixed content deadline; absent when kept until its owner deletes it"
    )
    started_at: datetime | None = Field(
        description="Explicit start instant, absent for preparation"
    )
    card: CardView | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Language: the situation card, without the partner's private brief",
    )
    drill: DrillSet | None = Field(
        default=None, exclude_if=lambda value: value is None, description="Language: exercise set"
    )
    drill_answers: list[DrillAnswer] = Field(
        default_factory=list, description="Language: answers to the exercise set"
    )
    inline_notes: list[InlineNote] = Field(
        default_factory=list, description="Language: private notes on learner turns"
    )
    debriefs: list[DebriefRecord] = Field(
        default_factory=list, description="Language: validated debriefs"
    )
    preparation: Preparation = Field(description="Current private preparation")
    help: list[HelpRecord] = Field(
        default_factory=list,
        max_length=TRAINING_TURNS_PER_ATTEMPT,
        description="Optional private coach hints outside the dialogue",
    )
    research: list[ResearchRecord] = Field(
        default_factory=list, description="Attributed research results for this repetition"
    )
    notes: str = Field(default="", description="Owner-written review notes")
    source: SourcePreview | None = Field(
        default=None, description="Only the explicitly approved current source snapshot"
    )
    evidence: list[Evidence] = Field(
        default_factory=list,
        description="Acknowledged written evidence, never hidden reasoning",
    )
    feedback: list[FeedbackRecord] = Field(
        default_factory=list, description="Separate evidenced coach results"
    )


class EraseItem(BaseModel):
    """One history entry to delete, at the revision the person saw."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["attempt", "saved"] = Field(
        description="A rehearsal (its saved selection stays) or a saved selection alone"
    )
    id: UUID = Field(description="The rehearsal or the saved selection")
    revision: int = Field(gt=0, description="Its observed revision")


class BulkErase(BaseModel):
    """Delete the entries selected on one history page."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(description="Stable identity of the whole batch")
    items: list[EraseItem] = Field(
        min_length=1,
        max_length=TRAINING_HISTORY_PAGE_SIZE,
        description="The selected entries; a selection never spans more than one page",
    )
