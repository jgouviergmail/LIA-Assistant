"""What the settings screen reads and sends about the person's grants (ADR-418)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import ACT_AUTHORIZATION_TARGET_MAX_LENGTH
from src.domains.agents.authority.acts import Act, TargetKind


class ActAuthorizationResponse(BaseModel):
    """One grant that holds, as the screen lists it."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(..., description="The grant, as revocation names it")
    act: Act = Field(..., description="The act the person stopped being asked about")
    target_kind: TargetKind = Field(..., description="What the target is")
    target: str = Field(..., description="The normalised target it covers")
    granted_from: str = Field(..., description="card or settings: where it was granted")
    created_at: datetime = Field(..., description="When it was granted")


class ActVocabularyEntry(BaseModel):
    """One act the person may stop being asked about, with the targets it takes."""

    act: Act = Field(..., description="The act")
    target_kinds: list[TargetKind] = Field(..., description="The target kinds it takes")


class ActAuthorizationListResponse(BaseModel):
    """The screen: the operator's switch, the acts it offers, and every grant that holds."""

    enabled: bool = Field(..., description="Whether grants answer cards on this instance")
    acts: list[ActVocabularyEntry] = Field(..., description="Every act a grant may name")
    grants: list[ActAuthorizationResponse] = Field(..., description="Every grant that holds")
    total: int = Field(..., ge=0, description="The exact count of grants that hold")


class ActAuthorizationGrantRequest(BaseModel):
    """A grant the person types: an act, the kind of target, the target."""

    model_config = ConfigDict(extra="forbid")

    act: Act = Field(..., description="The act to stop being asked about")
    target_kind: TargetKind = Field(..., description="What the target is")
    target: str = Field(
        default="",
        max_length=ACT_AUTHORIZATION_TARGET_MAX_LENGTH,
        description="The address or number as typed; ignored for the own space",
    )
