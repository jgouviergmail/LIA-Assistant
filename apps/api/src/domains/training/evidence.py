"""Bounded acknowledged words, with provenance separate from simulated speech."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import TRAINING_ACTOR_REPLY_MAX_CHARS, TRAINING_MESSAGE_MAX_CHARS
from src.domains.training.tolerant import prose_within

EvidenceExtent = Literal["complete", "partial", "interrupted", "missing"]
EvidenceFinality = Literal["provider_turn_complete", "client_quiet", "connection_end"]
EvidencePlayback = Literal["played", "not_played", "unknown"]
EvidenceSpeaker = Literal["person", "actor"]


def validate_live_words(
    text: str, speaker: EvidenceSpeaker, status: EvidenceExtent, playback: EvidencePlayback
) -> None:
    """Validate one observed caption before persistence, without filling missing words."""
    if (not text) != (status == "missing"):
        raise ValueError("training_evidence_text_mismatch")
    if speaker == "person" and playback != "unknown":
        raise ValueError("training_evidence_playback_mismatch")


class LiveEvidenceOrigin(BaseModel):
    """What the native browser observed, not proof of a person's vocal performance."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    session_id: UUID = Field(description="Native connection that reported these words")
    generation: int = Field(
        gt=0, strict=True, description="Immutable admitted connection generation"
    )
    segment_id: UUID = Field(description="Stable browser segment identity")
    sequence: int = Field(
        gt=0, strict=True, description="Contiguous connection-local report position"
    )
    status: EvidenceExtent = Field(description="Extent of the observed transcript")
    finality: EvidenceFinality = Field(
        description="Actual observed terminal signal; quiet is never provider finality"
    )
    playback: EvidencePlayback = Field(
        description="Actor playback as observed by the browser; unknown for the person's input"
    )


class Evidence(BaseModel):
    """An immutable acknowledged segment; no raw recording or inferred vocal performance."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    id: UUID = Field(description="Server-issued immutable segment identity")
    sequence: int = Field(ge=1, description="Monotonic acknowledged position in this attempt")
    speaker: EvidenceSpeaker = Field(description="Actual writer role")
    provenance: Literal["typed", "generated", "transcribed", "authored"] = Field(
        description=(
            "How these words were obtained; « authored » is a character's written greeting, "
            "free, never generated"
        )
    )
    text: str = Field(
        max_length=TRAINING_MESSAGE_MAX_CHARS,
        description="Exact words; empty only for a declared missing transcript",
    )
    created_at: datetime = Field(description="Server acknowledgment instant")
    confirmed_from: UUID | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Original private caption explicitly restated by its learner",
    )
    live: LiveEvidenceOrigin | None = Field(
        default=None, description="Native voice provenance; absent for writing"
    )
    omitted_turns: int = Field(
        default=0,
        ge=0,
        exclude_if=lambda value: not value,
        description=(
            "Generated words only: how many of the earliest turns the model wrote them without, "
            "what its window could not hold"
        ),
    )

    @model_validator(mode="after")
    def _coherent_origin(self) -> Self:
        """No caption absence becomes a written quote or an assertion that audio was heard."""
        if (self.provenance == "transcribed") != (self.live is not None):
            raise ValueError("training_evidence_origin_mismatch")
        if self.live is not None:
            validate_live_words(self.text, self.speaker, self.live.status, self.live.playback)
        elif not self.text:
            raise ValueError("training_evidence_text_mismatch")
        return self

    @property
    def can_quote(self) -> bool:
        """A complete textual report may be quoted; it never supports prosody judgments."""
        return self.speaker == "person" and (self.live is None or self.live.status == "complete")


class ActorReply(BaseModel):
    """One actor reply, never a coach judgment, action request or hidden thought."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: Annotated[str, prose_within("text", TRAINING_ACTOR_REPLY_MAX_CHARS)] = Field(
        min_length=1, max_length=TRAINING_ACTOR_REPLY_MAX_CHARS, description="Simulated reply"
    )
