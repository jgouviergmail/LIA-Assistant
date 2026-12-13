"""What the takeover routes answer (ADR-403)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.domains.agents.browser.takeover import TakeoverReason


class TakeoverTicketResponse(BaseModel):
    """One live-view connection to a page waiting for its person."""

    ticket: str = Field(description="Opens ONE live-view connection, within a minute.")
    site: str = Field(description="The site the page belongs to (never its address).")
    reason: TakeoverReason = Field(description="Why the person takes the wheel.")
    expires_at: str = Field(description="When the page stops waiting (ISO 8601, UTC).")


class SiteSessionResponse(BaseModel):
    """A sign-in the person kept for one site (its cookies never leave the server)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(description="The kept sign-in's identifier, to forget it.")
    site: str = Field(description="The site it signs in to.")
    created_at: datetime = Field(description="When it was first kept (UTC).")
    updated_at: datetime = Field(description="When it was last kept again (UTC).")
    last_used_at: datetime | None = Field(description="The last task that loaded it (UTC).")
    expires_at: datetime = Field(description="When it stops being loaded (UTC).")


class SiteSessionListResponse(BaseModel):
    """Every sign-in the account kept."""

    items: list[SiteSessionResponse] = Field(description="The kept sign-ins, newest first.")
    total: int = Field(description="How many there are (all of them: the list is whole).")
