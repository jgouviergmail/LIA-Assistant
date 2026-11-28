"""Private native Live coordinates, without ordinary discussion or learning metadata."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import (
    TRAINING_LIVE_BATCH_ITEMS,
    TRAINING_MESSAGE_MAX_CHARS,
    TRAINING_POLL_SECONDS,
)
from src.core.conversation_execution import ExecutionPhase
from src.domains.live.schemas import LiveConnectionStartResponse, LiveVendorBill
from src.domains.training.evidence import (
    EvidenceExtent,
    EvidenceFinality,
    EvidencePlayback,
    EvidenceSpeaker,
    LiveEvidenceOrigin,
    validate_live_words,
)
from src.domains.training.live_usage_schemas import LiveUsageObservation, PersonalLiveUsage
from src.domains.training.schemas import RevisionCommand


class TrainingLiveStart(RevisionCommand):
    """One explicit connection; the command UUID is its stable native session identity."""

    audio_transport: Literal["websocket", "webrtc"] = Field(
        default="websocket", description="Requested native transport; unsupported pairs are refused"
    )


class TrainingLiveConnection(LiveConnectionStartResponse):
    """A private transport shares native audio and billing, never a conversation identity."""

    purpose: Literal["training"] = Field(
        default="training", description="Private rehearsal destination"
    )
    attempt_id: UUID = Field(description="Exact owned attempt")
    usd_eur_rate: float = Field(
        gt=0, description="Native conversion rate for indicative personal-provider display only"
    )
    opening_text: str | None = Field(
        default=None,
        description="Versioned interface signal for the first actor-led generation only; never personal evidence",
    )
    partner_voice_native: bool = Field(
        default=True,
        description=(
            "Whether the provider declares the voice this connection speaks with for the "
            "practised language. False: the words are in that language, the accent the "
            "voice's own — the provider names no voice of it. Always true outside a "
            "language session."
        ),
    )
    revision: int = Field(gt=0, description="Revision acknowledged by the opening")
    usage_report_seconds: int = Field(
        default=TRAINING_POLL_SECONDS,
        gt=0,
        description="Interval for free indicative usage observations",
    )
    generation: int = Field(
        gt=0, description="Fresh connection generation; never automatically resumed"
    )


class TrainingLiveStatus(BaseModel):
    """Read-only recovery after a lost response; no credential can be recovered or reminted."""

    model_config = ConfigDict(extra="forbid")
    session_id: UUID = Field(description="Stable native session identity")
    attempt_id: UUID = Field(description="Private attempt identity, even if its words were erased")
    generation: int = Field(gt=0, description="Immutable connection generation")
    phase: ExecutionPhase = Field(
        description="Native worker ownership, never inferred from Redis age"
    )
    revoked: bool = Field(description="New provider effects and evidence are withdrawn")
    closed_at: datetime | None = Field(description="Explicit joined close, if known")
    vendor_bill: LiveVendorBill | None = Field(
        default=None,
        description="Personal provider bill retained for this repetition, excluded from platform usage",
    )
    personal_usage: PersonalLiveUsage | None = Field(
        default=None, description="Last persisted personal-key indicative usage"
    )


class LiveSegmentReport(BaseModel):
    """One terminal browser observation, never raw microphone data."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    segment_id: UUID = Field(description="Stable identity retained through acknowledgment retries")
    sequence: int = Field(
        gt=0, strict=True, description="Contiguous connection-local report position"
    )
    speaker: EvidenceSpeaker = Field(description="Observed side of the exchange")
    text: str = Field(
        max_length=TRAINING_MESSAGE_MAX_CHARS, description="Exact caption; empty only when missing"
    )
    status: EvidenceExtent = Field(description="Observed transcript extent")
    finality: EvidenceFinality = Field(description="Signal actually observed by the transport")
    playback: EvidencePlayback = Field(
        description="Observed actor playback; unknown for personal input"
    )

    @model_validator(mode="after")
    def _coherent_words(self) -> Self:
        """A request cannot invent missing words or assert playback of microphone input."""
        validate_live_words(self.text, self.speaker, self.status, self.playback)
        return self

    def origin(self, session: UUID, generation: int) -> LiveEvidenceOrigin:
        """The server, never a frame, assigns the current admitted destination."""
        return LiveEvidenceOrigin(
            session_id=session,
            generation=generation,
            segment_id=self.segment_id,
            sequence=self.sequence,
            status=self.status,
            finality=self.finality,
            playback=self.playback,
        )


class TrainingLiveEvidence(RevisionCommand):
    """A bounded free acknowledgment; retries contain the identical envelope."""

    generation: int = Field(gt=0, strict=True, description="Exact native connection generation")
    segments: list[LiveSegmentReport] = Field(
        min_length=1,
        max_length=TRAINING_LIVE_BATCH_ITEMS,
        description="Contiguous terminal observations in original order",
    )


class TrainingLiveClose(BaseModel):
    """Free local stop, fenced by connection identity rather than a possibly stale content revision."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(
        description="Stable close identity, retained through response uncertainty"
    )
    generation: int = Field(
        gt=0, strict=True, description="Exact connection generation being joined"
    )
    action: Literal["pause", "stop"] = Field(
        description="Explicit practice disposition after local stop"
    )
    transport_joined: Literal[True] = Field(
        description="The browser has closed and joined its transport and microphone"
    )
    usage: LiveUsageObservation | None = Field(
        default=None, description="Final cumulative personal-key observation"
    )
    provider_conversation_id: str | None = Field(
        default=None,
        max_length=128,
        pattern=r"^[A-Za-z0-9_\-]+$",
        description="Provider conversation whose bill must match this isolated rehearsal agent",
    )
