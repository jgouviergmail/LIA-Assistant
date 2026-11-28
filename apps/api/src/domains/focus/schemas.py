"""Explicit request/response shapes for the private Focus surface."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import (
    FOCUS_DURATION_DEFAULT_SECONDS,
    FOCUS_DURATION_MAX_SECONDS,
    FOCUS_DURATION_MIN_SECONDS,
    FOCUS_HISTORY_PAGE_SIZE,
    FOCUS_INTENTION_MAX_CHARS,
    FOCUS_NEXT_STEP_MAX_CHARS,
)
from src.domains.focus.attempt_schemas import AttemptView, CoachAnswer
from src.domains.focus.policy import Phase


class PrivateContent(BaseModel):
    """Personal words; never included in a shared projection."""

    model_config = ConfigDict(extra="forbid")
    intention: str = Field(
        default="", max_length=FOCUS_INTENTION_MAX_CHARS, description="Own intention"
    )
    recap: str = Field(default="", max_length=FOCUS_NEXT_STEP_MAX_CHARS, description="Own recap")
    next_step: str = Field(
        default="", max_length=FOCUS_NEXT_STEP_MAX_CHARS, description="Own next step"
    )
    self_report: Literal["unset", "progress", "finished", "difficult"] = Field(
        default="unset", description="Optional personal assessment; never a ticket status"
    )


class GrantView(BaseModel):
    """Short-lived permission to create one named resource."""

    resource_id: UUID = Field(description="Server-chosen resource identity")
    grant: str = Field(description="Account-bound, expiring, single-use creation grant")
    expires_at: datetime = Field(description="Original grant deadline")


class SessionView(BaseModel):
    """Explicit private lineage, independent of a deleted or expired first entry."""

    id: UUID = Field(description="Stable session identity, never inferred from matching titles")
    title: str = Field(description="Original session title, copied only on explicit continuation")


class ResumeSource(BaseModel):
    """The owner record whose next step the person explicitly chose to prepare."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["interval", "outcome"] = Field(description="Source record kind")
    id: UUID = Field(description="Source owned by the authenticated account")
    revision: int = Field(gt=0, description="Observed source revision")


class CreateInterval(BaseModel):
    """Create a preparation; no clock starts until another explicit command."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(description="Stable id retained across uncertain responses")
    resume_from: ResumeSource | None = Field(
        default=None, description="Explicit continuation; absent means a new independent session"
    )
    resource_id: UUID = Field(description="Identity from the creation grant")
    grant: str = Field(max_length=2048, description="Signed creation grant")
    duration_seconds: int = Field(
        default=FOCUS_DURATION_DEFAULT_SECONDS,
        ge=FOCUS_DURATION_MIN_SECONDS,
        le=FOCUS_DURATION_MAX_SECONDS,
        description="Requested work duration",
    )
    ticket_id: UUID | None = Field(
        default=None, description="Optional currently visible native ticket"
    )
    content: PrivateContent = Field(
        default_factory=PrivateContent, description="Private personal words"
    )


class FocusCommand(BaseModel):
    """One immutable command against the last observed owner revision."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(description="Stable command identity")
    revision: int = Field(gt=0, description="Expected resource revision")
    action: Literal[
        "start", "pause", "resume", "finish", "stop", "discard", "edit", "save", "delete"
    ] = Field(description="Explicit personal act")
    content: PrivateContent | None = Field(
        default=None, description="Complete personal words for editing or keeping a recap"
    )
    coach_attempt_id: UUID | None = Field(
        default=None,
        description="Explicitly selected authorized proposal to keep with a saved copy",
    )
    duration_seconds: int | None = Field(
        default=None,
        ge=FOCUS_DURATION_MIN_SECONDS,
        le=FOCUS_DURATION_MAX_SECONDS,
        description="Replacement duration for a preparation only; never extends a running clock",
    )
    delete_saved: bool = Field(
        default=False, description="Explicitly erase the saved recap together with its interval"
    )

    @model_validator(mode="after")
    def require_consumed_fields(self) -> Self:
        """Never accept a parameter whose selected action would silently ignore it."""
        if self.duration_seconds is not None and self.action != "edit":
            raise ValueError("duration_requires_preparation_edit")
        if self.delete_saved and self.action != "delete":
            raise ValueError("saved_deletion_requires_delete")
        if self.coach_attempt_id is not None and self.action != "save":
            raise ValueError("proposal_requires_save")
        if self.content is not None and self.action not in {"edit", "save"}:
            raise ValueError("content_requires_edit_or_save")
        return self


class DurationView(BaseModel):
    """Measured work time, excluding pauses, beside the person's selected duration."""

    elapsed_seconds: float = Field(ge=0, description="Actual active seconds; never pause time")
    planned_seconds: int = Field(gt=0, description="Duration selected for this interval")


class IntervalView(BaseModel):
    """Owner-only state anchored to the server clock."""

    id: UUID = Field(description="Interval identity")
    session: SessionView = Field(description="Private session lineage and original title")
    created_at: datetime = Field(description="Preparation creation instant")
    saved: bool = Field(description="An independent personal recap already exists")
    revision: int = Field(description="Current revision")
    phase: Phase = Field(description="Timing state")
    reason: str | None = Field(description="Why the clock ended, never inferred task completion")
    duration_seconds: int = Field(description="Original selected duration")
    duration: DurationView | None = Field(description="Measured duration, absent on legacy records")
    started_at: datetime | None = Field(description="Explicit individual start")
    deadline_at: datetime | None = Field(
        description="Current running deadline; frozen while paused"
    )
    paused_at: datetime | None = Field(
        description="Pause instant; deadline minus pause is time left"
    )
    ended_at: datetime | None = Field(description="Settled work end")
    expires_at: datetime | None = Field(
        description="Private content expiry; absent when kept until its owner deletes it"
    )
    ticket_id: UUID | None = Field(description="Still-visible optional source reference")
    content: PrivateContent | None = Field(description="Unexpired owner content")


class OutcomeView(BaseModel):
    """A personal copy kept independently from its original interval."""

    id: UUID = Field(description="Saved copy identity")
    session: SessionView = Field(description="Private session lineage retained with this copy")
    interval_id: UUID | None = Field(description="Original interval if it still exists")
    revision: int = Field(description="Current copy revision")
    coach: CoachAnswer | None = Field(description="Explicitly saved independent proposal")
    created_at: datetime = Field(description="Explicit saving time")
    content: PrivateContent = Field(description="Personal saved words")
    duration: DurationView | None = Field(
        description="Independent kept duration; absent if unrecorded"
    )
    ticket_id: UUID | None = Field(description="Optional current native reference")


class FocusBounds(BaseModel):
    """The same bounds that reject a command, published to its producer."""

    duration_min: int = Field(description="Minimum seconds")
    duration_max: int = Field(description="Maximum seconds")
    duration_default: int = Field(description="Initial suggested duration in seconds")
    coach_input_chars: int = Field(description="Maximum total selected context codepoints")
    coach_wait_seconds: float = Field(
        description="HTTP budget for the offered native slot and finalization"
    )
    resume_seconds: int = Field(
        description="Retention frozen at preparation; 0 keeps a session until deleted"
    )
    intention_chars: int = Field(description="Maximum Unicode codepoints")
    note_chars: int = Field(description="Maximum recap or next-step codepoints")
    saved_max: int = Field(description="Maximum retained personal copies")
    poll_seconds: int = Field(description="Visible-only refresh interval")


class OwnerView(BaseModel):
    """Personal workspace; retained records are readable while creation is off."""

    server_now: datetime = Field(description="Database clock sampled after ownership locks")
    can_create: bool = Field(description="Current native creation authority")
    can_coach: bool = Field(description="Current native paid coaching authority")
    attempts: list[AttemptView] = Field(
        description="Unexpired proposals and unclosed execution receipts"
    )
    bounds: FocusBounds = Field(description="Published enforced limits")
    intervals: list[IntervalView] = Field(description="Unexpired personal intervals")
    current: IntervalView | None = Field(
        description="Unfinished interval, independent of history page"
    )
    history_total: int = Field(
        description="Exact count of visible history entries, with saved recaps deduplicated"
    )
    history_offset: int = Field(description="Current history offset")
    history_limit: int = Field(description="Enforced history page size")
    outcomes: list[OutcomeView] = Field(description="Explicitly saved personal copies")


class CommandResult(BaseModel):
    """Receipt facts and a fresh authorized view, not a stale replayed payload."""

    command_id: UUID = Field(description="Command acknowledged")
    resource_id: UUID = Field(description="Resource changed")
    result_id: UUID = Field(description="Resource or saved-copy identity")
    revision: int = Field(description="Revision produced by this command")
    replayed: bool = Field(description="The exact command had already committed")


class UpdateOutcome(BaseModel):
    """Revision-checked retained personal words; never another model invocation."""

    model_config = ConfigDict(extra="forbid")
    revision: int = Field(gt=0, description="Last observed copy revision")
    content: PrivateContent = Field(description="Complete personal replacement")


class EraseItem(BaseModel):
    """One history entry to delete, as the person saw it."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["interval", "outcome"] = Field(
        description="A session (deleted with its kept recap) or a kept recap alone"
    )
    id: UUID = Field(description="The session or the kept recap")
    revision: int | None = Field(
        default=None, gt=0, description="The session's observed revision; absent for a recap"
    )

    @model_validator(mode="after")
    def revision_matches_kind(self) -> Self:
        """A session is deleted at the revision the person saw; a recap carries none."""
        if (self.kind == "interval") != (self.revision is not None):
            raise ValueError("revision_matches_kind")
        return self


class BulkErase(BaseModel):
    """Delete the entries selected on one history page."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(description="Stable identity of the whole batch")
    items: list[EraseItem] = Field(
        min_length=1,
        max_length=FOCUS_HISTORY_PAGE_SIZE,
        description="The selected entries; a selection never spans more than one page",
    )
