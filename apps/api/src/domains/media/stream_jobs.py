"""Typed identities and verdicts of Stream's bounded public-read authority."""

from __future__ import annotations

from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from src.core.i18n_types import Language
from src.domains.media.countries import require_country

type JobStatus = Literal["queued", "running", "succeeded", "failed", "deferred"]
type AdmissionReason = Literal[
    "queue_full",
    "queue_expired",
    "owner_lost",
    "expired",
    "failed",
    "cooldown",
    "authority_unavailable",
]


class StreamJobKey(BaseModel):
    """A job's complete public identity; source is a generation or an opaque request digest."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: Literal["catalogue", "origins", "search", "platform"] = Field(
        description="Bounded background activity."
    )
    country: str = Field(description="Declared Media region.")
    language: Language = Field(description="Resolved source language.")
    source: str = Field(
        default="", max_length=128, description="Source generation or opaque digest."
    )

    @field_validator("country")
    @classmethod
    def _country(cls, value: str, info: ValidationInfo) -> str:
        return require_country(value).code

    @property
    def digest(self) -> str:
        """Name the job without placing title queries or arbitrary content in logs/keys."""
        return sha256(
            f"{self.kind}:{self.country}:{self.language}:{self.source}".encode()
        ).hexdigest()


class BuildState(BaseModel):
    """A retained terminal verdict prevents GET polling from restarting failed work."""

    model_config = ConfigDict(frozen=True, extra="ignore")
    status: JobStatus = Field(description="Queue, active or terminal job state.")
    attempt: str = Field(description="Unique attempt retained across all joins.")
    epoch: str = Field(description="Authority epoch, changed after any loss or restart.")
    reason: AdmissionReason | None = Field(default=None, description="Bounded refusal or failure.")
    updated: float = Field(description="Redis UTC Unix instant of the state transition.")


class StreamOwner(BaseModel):
    """All authority dimensions must match atomically for attempts and publication."""

    model_config = ConfigDict(frozen=True)
    job: StreamJobKey = Field(description="Complete work identity.")
    epoch: str = Field(description="Unique Redis authority epoch.")
    fence: int = Field(gt=0, description="Monotonic fence within this epoch.")
    token: str = Field(description="Unique holder token.")
    claim_key: str = Field(description="Renewable owner-token lease key.")
    deadline: float = Field(description="Redis UTC Unix hard job deadline, never renewed.")


class GrantedAttempt(BaseModel):
    """A grant whose lost acknowledgement never authorizes transport."""

    model_config = ConfigDict(frozen=True)
    token: str = Field(description="Unique permit token.")
    granted_at: float = Field(description="Redis UTC admission instant.")
    expires_at: float = Field(
        description="Latest time the admitted transport can occupy its place."
    )


class AdmissionReply(BaseModel):
    """One typed envelope for the Redis script, with no arbitrary payload escape hatch."""

    state: BuildState | None = Field(default=None, description="Retained build state.")
    owner: StreamOwner | None = Field(default=None, description="Newly acquired owner.")
    permit: GrantedAttempt | None = Field(default=None, description="Admitted HTTP attempt.")
    accepted: bool = Field(default=False, description="Conditional mutation took effect.")
    lost: bool = Field(default=False, description="The supplied owner no longer has authority.")
    retry_after: float = Field(default=0, ge=0, description="Bounded next-admission wait.")
