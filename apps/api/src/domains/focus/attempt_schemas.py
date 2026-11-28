"""Explicit paid context and retained results, separate from execution and accounting availability."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import FOCUS_COACH_INPUT_MAX_CHARS, FOCUS_NEXT_STEP_MAX_CHARS

Purpose = Literal["prepare", "help", "recap"]


class CoachAnswer(BaseModel):
    """Strict bounded proposal: no action, task write or tool call can be expressed."""

    model_config = ConfigDict(extra="forbid", strict=True)
    suggestion: str = Field(
        min_length=1,
        max_length=FOCUS_NEXT_STEP_MAX_CHARS,
        description="Short useful proposal in the person's language",
    )
    next_step: str = Field(
        min_length=1,
        max_length=FOCUS_NEXT_STEP_MAX_CHARS,
        description="One optional concrete next step",
    )


class CoachRequest(BaseModel):
    """The click itself consents to this exact selected context and one paid attempt."""

    model_config = ConfigDict(extra="forbid")
    command_id: UUID = Field(
        description="Stable submission id, replayed without another model call"
    )
    revision: int = Field(gt=0, description="Last observed private interval revision")
    purpose: Purpose = Field(description="Preparation, active help or terminal recap")
    selected_text: str = Field(
        max_length=FOCUS_COACH_INPUT_MAX_CHARS,
        description="Only the private text explicitly selected for this call",
    )
    consent: bool = Field(description="Explicit paid invocation consent")
    wait_seconds: float | None = Field(
        default=None,
        gt=0,
        description="HTTP budget observed with the offer; a changed slot requires a fresh request",
    )
    ticket_id: UUID | None = Field(
        default=None, description="Optional explicitly selected currently visible ticket"
    )
    ticket_digest: str | None = Field(
        default=None,
        max_length=64,
        description="Fingerprint of the exact source preview accepted by the person",
    )


class SourcePreview(BaseModel):
    """Read-only native source preview; no provider is called."""

    ticket_id: UUID = Field(description="Current visible ticket")
    digest: str = Field(description="Exact selected source version")
    text: str = Field(description="Entire bounded context that a consented call would send")


class AttemptView(BaseModel):
    """Operational ownership remains discoverable after the payload has been erased."""

    id: UUID = Field(description="Execution and public attempt identity")
    interval_id: UUID = Field(description="Owner's interval identity, never a shared projection")
    purpose: Purpose | None = Field(description="Requested purpose, absent after payload erasure")
    run_id: str = Field(description="Native ledger run identity")
    phase: str = Field(description="Reserved, running or closed")
    outcome: str = Field(description="Explicit observed outcome, including unknown")
    revoked: bool = Field(description="Publication withdrawn")
    usage_state: str = Field(description="Available, pending or unavailable native usage")
    decision_available: bool = Field(description="Native decision row was read back")
    cost_eur: float | None = Field(
        description="Native accounted tariff cost, never an invoice guarantee"
    )
    answer: CoachAnswer | None = Field(description="Freshly authorized unexpired private proposal")
    expires_at: datetime | None = Field(
        description="Payload deadline; absent when kept until deleted, and after erasure"
    )
