"""Timing-only peer projections and explicit admission commands."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateRhythm(BaseModel):
    """Create an invitation-only lobby from an existing personal preparation."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(description="Immutable command identity")
    resource_id: UUID = Field(description="Rhythm grant identity")
    grant: str = Field(max_length=2048, description="Single-use rhythm grant")
    interval_id: UUID = Field(description="Own preparation; nothing starts automatically")
    interval_revision: int = Field(gt=0, description="Last observed private revision")
    future_admissions: bool = Field(
        description="Explicit consent to current and future admitted peers"
    )


class RhythmCommand(BaseModel):
    """One explicit rhythm change; participant start is separate from admission."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(description="Stable command identity")
    revision: int = Field(gt=0, description="Expected rhythm revision")
    action: Literal["invite", "admit", "participate", "leave"] = Field(
        description="Explicit timing act"
    )
    peer_id: UUID | None = Field(default=None, description="Invitee for organizer-only invitation")
    interval_id: UUID | None = Field(default=None, description="Own preparation for admission")
    interval_revision: int | None = Field(
        default=None, gt=0, description="Last observed personal revision"
    )
    future_admissions: bool = Field(
        default=False, description="Explicit current and future admission consent"
    )


class ParticipantView(BaseModel):
    """Names and timing presence only, never another person's private interval id."""

    id: UUID = Field(description="Admitted peer identity")
    name: str = Field(description="Current native display name")
    organizer: bool = Field(description="May invite until leaving")


class SharedView(BaseModel):
    """A short-lived SQL-authorized projection; no certainty of online presence is inferred."""

    id: UUID = Field(description="Rhythm identity")
    revision: int = Field(description="Current rhythm revision")
    state: str = Field(description="Lobby or running timing")
    membership: Literal["invited", "joined"] = Field(description="The reader's own consent state")
    duration_seconds: int = Field(description="Original shared duration")
    deadline_at: datetime | None = Field(
        description="Frozen common end; late arrivals get remaining time"
    )
    valid_until: datetime = Field(
        description="Discard participant names after this instant without a fresh read"
    )
    admission_closed: bool = Field(description="Whether future invitations are unavailable")
    participants: list[ParticipantView] = Field(
        description="Currently admitted peers; pending invitees are omitted"
    )


class SharedWorkspace(BaseModel):
    """Bounded set of the reader's pending invitations and current rhythm."""

    server_now: datetime = Field(description="Database clock")
    rhythms: list[SharedView] = Field(description="Authorized invitations and participation")
